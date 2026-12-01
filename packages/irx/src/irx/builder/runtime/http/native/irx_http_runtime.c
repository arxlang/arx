#include "irx_http_runtime.h"

#include <curl/curl.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#define IRX_HTTP_MAX_HEADERS (64u * 1024u)

struct irx_http_client {
  CURLM* multi;
  irx_http_response* active;
};

struct irx_http_response {
  irx_http_client* client;
  CURL* easy;
  unsigned char* chunk;
  size_t chunk_size;
  size_t chunk_offset;
  size_t header_size;
  int32_t status;
  long http_status;
  bool attached;
  bool done;
  bool paused;
};

static size_t receive_header(char* data, size_t size, size_t count,
                             void* context) {
  irx_http_response* response = context;
  if (size != 1 || count > IRX_HTTP_MAX_HEADERS - response->header_size) {
    response->status = IRX_HTTP_HEADER_LIMIT;
    return 0;
  }
  response->header_size += count;
  if ((count == 2 && data[0] == '\r' && data[1] == '\n') ||
      (count == 1 && data[0] == '\n')) {
    long code = 0;
    if (curl_easy_getinfo(response->easy, CURLINFO_RESPONSE_CODE, &code) ==
            CURLE_OK &&
        code >= 200) {
      response->http_status = code;
    }
  }
  return count;
}

static size_t receive_body(char* data, size_t size, size_t count,
                           void* context) {
  irx_http_response* response = context;
  if (count == 0) return 0;
  if (size != 1 || count > CURL_MAX_WRITE_SIZE) {
    response->status = IRX_HTTP_BACKEND;
    return 0;
  }
  if (response->chunk) {
    /* curl redelivers this entire fragment on resume. */
    response->paused = true;
    return CURL_WRITEFUNC_PAUSE;
  }
  response->chunk = malloc(count);
  if (!response->chunk) {
    response->status = IRX_HTTP_ALLOCATION;
    return 0;
  }
  memcpy(response->chunk, data, count);
  response->chunk_size = count;
  response->chunk_offset = 0;
  return count;
}

static int32_t transfer_status(CURLcode code) {
  switch (code) {
    case CURLE_OK:
      return IRX_HTTP_OK;
    case CURLE_URL_MALFORMAT:
    case CURLE_UNSUPPORTED_PROTOCOL:
    case CURLE_LOGIN_DENIED:
      return IRX_HTTP_INVALID_ARGUMENT;
    case CURLE_OUT_OF_MEMORY:
      return IRX_HTTP_ALLOCATION;
    case CURLE_OPERATION_TIMEDOUT:
      return IRX_HTTP_TIMEOUT;
    case CURLE_PEER_FAILED_VERIFICATION:
    case CURLE_SSL_CONNECT_ERROR:
    case CURLE_SSL_CACERT_BADFILE:
      return IRX_HTTP_TLS;
    default:
      return IRX_HTTP_TRANSPORT;
  }
}

static void advance(irx_http_response* response, bool until_headers) {
  if (response->paused) {
    response->paused = false;
    if (curl_easy_pause(response->easy, CURLPAUSE_CONT) != CURLE_OK &&
        response->status == IRX_HTTP_OK) {
      response->status = IRX_HTTP_BACKEND;
    }
  }
  while (!response->done && response->status == IRX_HTTP_OK) {
    if (response->chunk || (until_headers && response->http_status)) return;
    int running = 0;
    CURLM* multi = response->client->multi;
    if (curl_multi_perform(multi, &running) != CURLM_OK) {
      response->status = IRX_HTTP_BACKEND;
      return;
    }
    int remaining = 0;
    CURLMsg* message = curl_multi_info_read(multi, &remaining);
    if (message && message->msg == CURLMSG_DONE) {
      response->done = true;
      if (response->status == IRX_HTTP_OK) {
        response->status = transfer_status(message->data.result);
      }
      return;
    }
    if (response->chunk || (until_headers && response->http_status) ||
        response->status != IRX_HTTP_OK) return;
    if (!running ||
        curl_multi_poll(multi, NULL, 0, 1000, NULL) != CURLM_OK) {
      response->status = IRX_HTTP_BACKEND;
      return;
    }
  }
}

static void detach(irx_http_response* response) {
  irx_http_client* client = response->client;
  if (!client) return;
  if (response->attached) {
    curl_multi_remove_handle(client->multi, response->easy);
  }
  if (response->easy) curl_easy_cleanup(response->easy);
  client->active = NULL;
  response->client = NULL;
}

void irx_http_release(irx_http_response* response) {
  if (!response) return;
  detach(response);
  free(response->chunk);
  free(response);
}

void irx_http_client_release(irx_http_client* client) {
  if (!client) return;
  if (client->active) {
    irx_http_response* response = client->active;
    detach(response);
    free(response->chunk);
    response->chunk = NULL;
    response->status = IRX_HTTP_CLOSED;
  }
  if (client->multi) curl_multi_cleanup(client->multi);
  free(client);
  curl_global_cleanup();
}

int32_t irx_http_client_create(irx_http_client** out) {
  if (!out) return IRX_HTTP_INVALID_ARGUMENT;
  *out = NULL;
  if (curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) {
    return IRX_HTTP_BACKEND;
  }
  irx_http_client* client = calloc(1, sizeof(*client));
  if (!client) {
    curl_global_cleanup();
    return IRX_HTTP_ALLOCATION;
  }
  /* Without asynchronous DNS, NOSIGNAL prevents timing out a DNS lookup. */
  unsigned int features =
      (unsigned int)curl_version_info(CURLVERSION_NOW)->features;
  if (!(features & CURL_VERSION_ASYNCHDNS) || !(features & CURL_VERSION_SSL)) {
    irx_http_client_release(client);
    return IRX_HTTP_BACKEND;
  }
  client->multi = curl_multi_init();
  if (!client->multi) {
    irx_http_client_release(client);
    return IRX_HTTP_ALLOCATION;
  }
  *out = client;
  return IRX_HTTP_OK;
}

static int32_t attach(irx_http_response* response, const char* url,
                      const char* ca_file, int32_t connect_timeout_ms,
                      int32_t timeout_ms) {
  CURL* easy = response->easy;
  if (curl_easy_setopt(easy, CURLOPT_URL, url) != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_PROTOCOLS_STR, "https") != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_DISALLOW_USERNAME_IN_URL, 1L) !=
          CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_PROXY, "") != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_SSL_VERIFYPEER, 1L) != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_SSL_VERIFYHOST, 2L) != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_HTTP_VERSION, CURL_HTTP_VERSION_1_1) !=
          CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_NOSIGNAL, 1L) != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_CONNECTTIMEOUT_MS,
                       (long)connect_timeout_ms) != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_TIMEOUT_MS, (long)timeout_ms) !=
          CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_HEADERFUNCTION, receive_header) !=
          CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_HEADERDATA, response) != CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_WRITEFUNCTION, receive_body) !=
          CURLE_OK ||
      curl_easy_setopt(easy, CURLOPT_WRITEDATA, response) != CURLE_OK) {
    return IRX_HTTP_BACKEND;
  }
  if (ca_file && curl_easy_setopt(easy, CURLOPT_CAINFO, ca_file) != CURLE_OK) {
    return IRX_HTTP_BACKEND;
  }
  if (curl_multi_add_handle(response->client->multi, easy) != CURLM_OK) {
    return IRX_HTTP_BACKEND;
  }
  response->attached = true;
  return IRX_HTTP_OK;
}

int32_t irx_http_get(irx_http_client* client, const char* url,
                     const char* ca_file,
                     int32_t connect_timeout_ms, int32_t timeout_ms,
                     irx_http_response** out, int32_t* out_http_status) {
  if (out) *out = NULL;
  if (out_http_status) *out_http_status = 0;
  if (!client || !out || !out_http_status || !url || !*url ||
      connect_timeout_ms <= 0 || timeout_ms < connect_timeout_ms) {
    return IRX_HTTP_INVALID_ARGUMENT;
  }
  if (client->active) return IRX_HTTP_BUSY;
  irx_http_response* response = calloc(1, sizeof(*response));
  if (!response) return IRX_HTTP_ALLOCATION;
  response->client = client;
  client->active = response;
  response->easy = curl_easy_init();
  if (!response->easy) {
    irx_http_release(response);
    return IRX_HTTP_ALLOCATION;
  }
  int32_t status = attach(response, url, ca_file, connect_timeout_ms,
                          timeout_ms);
  if (status != IRX_HTTP_OK) {
    irx_http_release(response);
    return status;
  }
  advance(response, true);
  if (!response->http_status || response->status == IRX_HTTP_HEADER_LIMIT) {
    status = response->status ? response->status : IRX_HTTP_TRANSPORT;
    irx_http_release(response);
    return status;
  }
  *out = response;
  *out_http_status = (int32_t)response->http_status;
  return IRX_HTTP_OK;
}

int32_t irx_http_read(irx_http_response* response, int64_t size,
                      unsigned char** out_data, int64_t* out_size) {
  if (out_data) *out_data = NULL;
  if (out_size) *out_size = 0;
  if (!response || !out_data || !out_size || size <= 0) {
    return IRX_HTTP_INVALID_ARGUMENT;
  }
  if (!response->chunk && response->status == IRX_HTTP_OK && !response->done) {
    advance(response, false);
  }
  if (!response->chunk) return response->status;
  size_t available = response->chunk_size - response->chunk_offset;
  size_t count = (uint64_t)size < available ? (size_t)size : available;
  if (count == response->chunk_size) {
    *out_data = response->chunk;
    response->chunk = NULL;
  } else {
    *out_data = malloc(count);
    if (!*out_data) return IRX_HTTP_ALLOCATION;
    memcpy(*out_data, response->chunk + response->chunk_offset, count);
    if (count == available) {
      free(response->chunk);
      response->chunk = NULL;
    }
  }
  response->chunk_offset += count;
  *out_size = (int64_t)count;
  return IRX_HTTP_OK;
}
