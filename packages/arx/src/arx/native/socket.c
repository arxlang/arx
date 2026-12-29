/* Blocking TCP for stdlib.socket. Sockets stay nonblocking internally so a
 * single deadline covers partial progress and interrupted system calls. */
#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#elif !defined(_WIN32_WINNT)
#define _WIN32_WINNT 0x0600
#endif

#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
typedef SOCKET socket_fd;
typedef int socket_length;
#define BAD_SOCKET INVALID_SOCKET
#else
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
typedef int socket_fd;
typedef socklen_t socket_length;
#define BAD_SOCKET (-1)
#endif

enum socket_status {
  SOCKET_OK = 0,
  SOCKET_INVALID = 1,
  SOCKET_CLOSED = 2,
  SOCKET_TIMEOUT = 3,
  SOCKET_RESOLVE = 4,
  SOCKET_OS_ERROR = 5,
  SOCKET_MEMORY = 6
};

typedef struct arx_socket {
  socket_fd fd;
  int32_t timeout_ms;
  int64_t read_deadline_ms;
  bool active;
  bool write_shutdown;
} arx_socket;

arx_socket* arx_socket_new(void) {
  arx_socket* state = calloc(1, sizeof(*state));
  if (state) state->fd = BAD_SOCKET;
  return state;
}

static int32_t start_network(arx_socket* state) {
  if (!state) return SOCKET_MEMORY;
  if (state->active) return SOCKET_INVALID;
#ifdef _WIN32
  WSADATA info;
  if (WSAStartup(MAKEWORD(2, 2), &info) != 0) return SOCKET_OS_ERROR;
  if (info.wVersion != MAKEWORD(2, 2)) {
    WSACleanup();
    return SOCKET_OS_ERROR;
  }
#endif
  state->active = true;
  return SOCKET_OK;
}

static int close_fd(socket_fd fd) {
#ifdef _WIN32
  return closesocket(fd);
#else
  return close(fd);
#endif
}

int32_t arx_socket_close(arx_socket* state) {
  if (!state || !state->active) return SOCKET_OK;
  socket_fd fd = state->fd;
  state->fd = BAD_SOCKET;
  state->active = false;
  state->read_deadline_ms = 0;
  /* Do not retry close on EINTR. The number may already have been reused. */
  int result = fd == BAD_SOCKET ? 0 : close_fd(fd);
#ifdef _WIN32
  if (WSACleanup() != 0) result = -1;
#endif
  return result == 0 ? SOCKET_OK : SOCKET_OS_ERROR;
}

void arx_socket_release(arx_socket* state) {
  (void)arx_socket_close(state);
  free(state);
}

int32_t arx_socket_require_open(arx_socket* state) {
  if (!state) return SOCKET_MEMORY;
  return state->fd == BAD_SOCKET ? SOCKET_CLOSED : SOCKET_OK;
}

static int last_error(void) {
#ifdef _WIN32
  return WSAGetLastError();
#else
  return errno;
#endif
}

static bool interrupted(int error) {
#ifdef _WIN32
  return error == WSAEINTR;
#else
  return error == EINTR;
#endif
}

static bool would_block(int error) {
#ifdef _WIN32
  return error == WSAEWOULDBLOCK;
#else
  return error == EAGAIN || error == EWOULDBLOCK;
#endif
}

static bool connect_pending(int error) {
#ifdef _WIN32
  return would_block(error) || error == WSAEINPROGRESS ||
         error == WSAEALREADY;
#else
  return error == EINPROGRESS || error == EALREADY || interrupted(error);
#endif
}

static bool prepare_fd(socket_fd fd) {
#ifdef _WIN32
  u_long enabled = 1;
  return SetHandleInformation((HANDLE)fd, HANDLE_FLAG_INHERIT, 0) != 0 &&
         ioctlsocket(fd, FIONBIO, &enabled) == 0;
#else
  int flags = fcntl(fd, F_GETFL);
  if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0 ||
      fcntl(fd, F_SETFD, FD_CLOEXEC) < 0) return false;
#ifdef SO_NOSIGPIPE
  int enabled = 1;
  if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &enabled, sizeof(enabled))) {
    return false;
  }
#endif
  return true;
#endif
}

static int64_t monotonic_ms(void) {
#ifdef _WIN32
  return (int64_t)GetTickCount64();
#else
  struct timespec now;
  if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) return -1;
  return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
#endif
}

static int64_t deadline_after(int32_t timeout_ms) {
  int64_t now = monotonic_ms();
  return now < 0 ? -1 : now + timeout_ms;
}

static int32_t wait_ready(socket_fd fd, bool write, int64_t deadline) {
  for (;;) {
    int64_t now = monotonic_ms();
    if (now < 0 || deadline < 0) return SOCKET_OS_ERROR;
    if (now >= deadline) return SOCKET_TIMEOUT;
    int64_t remaining_ms = deadline - now;
    int remaining = remaining_ms > INT_MAX ? INT_MAX : (int)remaining_ms;
#ifdef _WIN32
    fd_set ready, failed;
    FD_ZERO(&ready);
    FD_ZERO(&failed);
    FD_SET(fd, &ready);
    FD_SET(fd, &failed);
    struct timeval wait = {remaining / 1000, (remaining % 1000) * 1000};
    int result = select(0, write ? NULL : &ready, write ? &ready : NULL,
                        &failed, &wait);
#else
    struct pollfd event = {fd, write ? POLLOUT : POLLIN, 0};
    int result = poll(&event, 1, remaining);
#endif
    if (result > 0) return SOCKET_OK;
    /* The wait and monotonic clock can use different timer resolutions. */
    if (result == 0) continue;
    if (!interrupted(last_error())) return SOCKET_OS_ERROR;
  }
}

static int32_t connect_fd(socket_fd fd, const struct addrinfo* address,
                           int64_t deadline) {
  if (connect(fd, address->ai_addr, (socket_length)address->ai_addrlen) == 0) {
    return SOCKET_OK;
  }
  if (!connect_pending(last_error())) return SOCKET_OS_ERROR;
  int32_t status = wait_ready(fd, true, deadline);
  if (status != SOCKET_OK) return status;
  int error = 0;
  socket_length size = sizeof(error);
  if (getsockopt(fd, SOL_SOCKET, SO_ERROR, (char*)&error, &size) ||
      error != 0) return SOCKET_OS_ERROR;
  return SOCKET_OK;
}

static bool bind_listener(socket_fd fd, const struct addrinfo* address,
                          int32_t backlog) {
  const int enabled = 1;
#ifdef _WIN32
  const int option = SO_EXCLUSIVEADDRUSE;
#else
  const int option = SO_REUSEADDR;
#endif
  return setsockopt(fd, SOL_SOCKET, option, (const char*)&enabled,
                    (socket_length)sizeof(enabled)) == 0 &&
         bind(fd, address->ai_addr, (socket_length)address->ai_addrlen) == 0 &&
         listen(fd, backlog) == 0;
}

/* The Arx wrappers validate endpoint options before calling this adapter. */
static int32_t open_endpoint(arx_socket* state, const char* host, int32_t port,
                             bool listening, int32_t backlog,
                             int32_t connect_timeout_ms, int32_t io_timeout_ms) {
  const int32_t min_port = listening ? 0 : 1;
  if (!host || host[0] == '\0' || port < min_port || port > 65535 ||
      connect_timeout_ms <= 0 || io_timeout_ms <= 0 ||
      (listening && backlog <= 0)) {
    return SOCKET_INVALID;
  }
  int32_t status = start_network(state);
  if (status != SOCKET_OK) return status;
  char service[12];
  (void)snprintf(service, sizeof(service), "%d", (int)port);
  struct addrinfo hints = {0};
  hints.ai_family = AF_UNSPEC;
  hints.ai_socktype = SOCK_STREAM;
  hints.ai_protocol = IPPROTO_TCP;
  hints.ai_flags = AI_NUMERICSERV;
  struct addrinfo* addresses = NULL;
  if (getaddrinfo(host, service, &hints, &addresses) != 0) {
    (void)arx_socket_close(state);
    return SOCKET_RESOLVE;
  }
  int64_t deadline = deadline_after(connect_timeout_ms);
  status = SOCKET_OS_ERROR;
  for (const struct addrinfo* address = addresses; address;
       address = address->ai_next) {
    if (!listening) {
      int64_t now = monotonic_ms();
      if (now < 0 || deadline < 0) break;
      if (now >= deadline) {
        status = SOCKET_TIMEOUT;
        break;
      }
    }
    socket_fd fd = socket(address->ai_family, address->ai_socktype,
                          address->ai_protocol);
    if (fd == BAD_SOCKET) continue;
    if (prepare_fd(fd)) {
      if (listening) {
        if (bind_listener(fd, address, backlog)) status = SOCKET_OK;
      } else {
        status = connect_fd(fd, address, deadline);
      }
    }
    if (status == SOCKET_OK) {
      state->fd = fd;
      state->timeout_ms = io_timeout_ms;
      state->write_shutdown = false;
      break;
    }
    (void)close_fd(fd);
    if (status == SOCKET_TIMEOUT) break;
  }
  freeaddrinfo(addresses);
  if (status != SOCKET_OK) (void)arx_socket_close(state);
  return status;
}

int32_t arx_socket_connect(arx_socket* state, const char* host, int32_t port,
                           int32_t connect_timeout_ms, int32_t io_timeout_ms) {
  return open_endpoint(state, host, port, false, 0, connect_timeout_ms,
                       io_timeout_ms);
}

int32_t arx_socket_listen(arx_socket* state, const char* host, int32_t port,
                          int32_t backlog, int32_t timeout_ms) {
  return open_endpoint(state, host, port, true, backlog, timeout_ms, timeout_ms);
}

int32_t arx_socket_local_port(arx_socket* state) {
  int32_t status = arx_socket_require_open(state);
  if (status != SOCKET_OK) return -status;
  struct sockaddr_storage address;
  socket_length length = sizeof(address);
  if (getsockname(state->fd, (struct sockaddr*)&address, &length)) {
    return -SOCKET_OS_ERROR;
  }
  if (address.ss_family == AF_INET) {
    return ntohs(((struct sockaddr_in*)&address)->sin_port);
  }
  if (address.ss_family == AF_INET6) {
    return ntohs(((struct sockaddr_in6*)&address)->sin6_port);
  }
  return -SOCKET_OS_ERROR;
}

int32_t arx_socket_accept(arx_socket* listener, arx_socket* stream) {
  int32_t status = arx_socket_require_open(listener);
  if (status != SOCKET_OK) return status;
  status = start_network(stream);
  if (status != SOCKET_OK) return status;
  const int64_t deadline = deadline_after(listener->timeout_ms);
  for (;;) {
    status = wait_ready(listener->fd, false, deadline);
    if (status != SOCKET_OK) break;
    socket_fd fd = accept(listener->fd, NULL, NULL);
    if (fd != BAD_SOCKET) {
      if (prepare_fd(fd)) {
        stream->fd = fd;
        stream->timeout_ms = listener->timeout_ms;
        stream->write_shutdown = false;
        return SOCKET_OK;
      }
      (void)close_fd(fd);
      status = SOCKET_OS_ERROR;
      break;
    }
    int error = last_error();
    if (!would_block(error) && !interrupted(error)) {
      status = SOCKET_OS_ERROR;
      break;
    }
  }
  (void)arx_socket_close(stream);
  return status;
}

int32_t arx_socket_set_read_deadline(arx_socket* state, int32_t timeout_ms) {
  int32_t status = arx_socket_require_open(state);
  if (status != SOCKET_OK) return status;
  if (timeout_ms < 0) return SOCKET_INVALID;
  const int64_t deadline = timeout_ms == 0 ? 0 : deadline_after(timeout_ms);
  if (deadline < 0) return SOCKET_OS_ERROR;
  state->read_deadline_ms = deadline;
  return SOCKET_OK;
}

static const char* read_error(int32_t status) {
  switch (status) {
    case SOCKET_CLOSED: return "socket is closed";
    case SOCKET_TIMEOUT: return "socket read timed out";
    case SOCKET_MEMORY: return "could not allocate socket read buffer";
    case SOCKET_INVALID: return "socket read size must be positive";
    default: return "socket read failed";
  }
}

/* The shared trusted buffer ABI supplies a writable 256-byte error slot. */
int32_t arx_socket_read(arx_socket* state, int64_t max_size,
                        unsigned char** out, int64_t* count, char* error) {
  if (out) *out = NULL;
  if (count) *count = 0;
  if (!out || !count || !error) return SOCKET_INVALID;
  int32_t status = arx_socket_require_open(state);
  if (status == SOCKET_OK && (max_size <= 0 || max_size > INT_MAX))
    status = SOCKET_INVALID;
  if (status != SOCKET_OK) {
    (void)snprintf(error, 256, "%s", read_error(status));
    return status;
  }
  const int capacity = (int)max_size;
  int64_t deadline = deadline_after(state->timeout_ms);
  if (state->read_deadline_ms > 0 && state->read_deadline_ms < deadline)
    deadline = state->read_deadline_ms;
  unsigned char* data = NULL;
  while ((status = wait_ready(state->fd, false, deadline)) == SOCKET_OK) {
    if (!data) data = malloc((size_t)capacity);
    if (!data) {
      status = SOCKET_MEMORY;
      break;
    }
#ifdef _WIN32
      int received = recv(state->fd, (char*)data, capacity, 0);
#else
      ssize_t received = recv(state->fd, data, (size_t)capacity, 0);
#endif
    if (received >= 0) {
      if (received) {
        *out = data;
        *count = received;
      } else {
        free(data);
      }
      return SOCKET_OK;
    }
    int code = last_error();
    if (!would_block(code) && !interrupted(code)) {
      status = SOCKET_OS_ERROR;
      break;
    }
  }
  free(data);
  (void)snprintf(error, 256, "%s", read_error(status));
  return status;
}

int32_t arx_socket_send_all(arx_socket* state, const unsigned char* data,
                            int64_t size) {
  if (size < 0 || (size != 0 && !data)) return SOCKET_INVALID;
  int32_t status = arx_socket_require_open(state);
  if (status != SOCKET_OK) return status;
  if (state->write_shutdown) return SOCKET_CLOSED;
  const int64_t deadline = deadline_after(state->timeout_ms);
  int64_t offset = 0;
  while (offset < size) {
    status = wait_ready(state->fd, true, deadline);
    if (status != SOCKET_OK) return status;
    const int chunk = size - offset > INT_MAX ? INT_MAX : (int)(size - offset);
#ifdef _WIN32
    int sent = send(state->fd, (const char*)(data + offset), chunk, 0);
#else
#ifdef MSG_NOSIGNAL
    const int flags = MSG_NOSIGNAL;
#else
    const int flags = 0;
#endif
    ssize_t sent = send(state->fd, data + offset, (size_t)chunk, flags);
#endif
    if (sent > 0) {
      offset += sent;
      continue;
    }
    int error = last_error();
    if (sent == 0 || (!would_block(error) && !interrupted(error))) {
      return SOCKET_OS_ERROR;
    }
  }
  return SOCKET_OK;
}

int32_t arx_socket_shutdown_write(arx_socket* state) {
  int32_t status = arx_socket_require_open(state);
  if (status != SOCKET_OK || state->write_shutdown) return status;
#ifdef _WIN32
  const int how = SD_SEND;
#else
  const int how = SHUT_WR;
#endif
  if (shutdown(state->fd, how) != 0) return SOCKET_OS_ERROR;
  state->write_shutdown = true;
  return SOCKET_OK;
}
