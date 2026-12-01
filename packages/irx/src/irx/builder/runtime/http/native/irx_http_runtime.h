#ifndef IRX_HTTP_RUNTIME_H
#define IRX_HTTP_RUNTIME_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct irx_http_client irx_http_client;
typedef struct irx_http_response irx_http_response;

typedef enum irx_http_status {
  IRX_HTTP_OK = 0,
  IRX_HTTP_INVALID_ARGUMENT = 1,
  IRX_HTTP_ALLOCATION = 2,
  IRX_HTTP_TIMEOUT = 3,
  IRX_HTTP_TLS = 4,
  IRX_HTTP_TRANSPORT = 5,
  IRX_HTTP_HEADER_LIMIT = 6,
  IRX_HTTP_BACKEND = 7,
  IRX_HTTP_BUSY = 8,
  IRX_HTTP_CLOSED = 9
} irx_http_status;

/* Requires libcurl 7.85+ with TLS and asynchronous name resolution.
 * Serialize calls unless the libcurl build supports thread-safe global
 * initialization, and never share a client or response concurrently.
 * The caller owns the client. Each client allows one outstanding response
 * and retains the connection pool between sequential requests. */
int32_t irx_http_client_create(irx_http_client** out);

/* Consume the client. If there is an outstanding response, abort it.
 * The caller must still release the response. NULL is accepted. */
void irx_http_client_release(irx_http_client* client);

/* Synchronous HTTPS GET. A positive connection timeout must fit within the
 * total transfer timeout. A NULL ca_file uses the backend's default trust.
 * Inputs are borrowed during the call. On success the caller owns *out and
 * receives the final HTTP status, including 3xx, 4xx, or 5xx. The returned
 * handle has a single owner.
 * Redirects are left to the caller. Ambient proxy settings are disabled. */
int32_t irx_http_get(irx_http_client* client, const char* url,
                     const char* ca_file,
                     int32_t connect_timeout_ms, int32_t timeout_ms,
                     irx_http_response** out, int32_t* out_http_status);

/* Read at most size bytes, where size is positive. NULL/0 on success is EOF.
 * Each nonempty result independently owns malloc storage. The caller frees
 * it with free(). A transport failure can follow successful partial reads.
 * All output slots above and below are initialized before any failure. */
int32_t irx_http_read(irx_http_response* response, int64_t size,
                      unsigned char** out_data, int64_t* out_size);

/* Consume the response and abort any unread transfer. NULL is accepted. */
void irx_http_release(irx_http_response* response);

#ifdef __cplusplus
}
#endif

#endif
