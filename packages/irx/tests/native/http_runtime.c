#include "irx_http_runtime.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static irx_http_response* get(irx_http_client* client, const char* base,
                              const char* path,
                              const char* ca_file, int32_t timeout_ms,
                              int32_t expected_status, int32_t expected_code) {
  char url[256];
  int count = snprintf(url, sizeof(url), "%s%s", base, path);
  assert(count > 0 && (size_t)count < sizeof(url));
  irx_http_response* response = NULL;
  int32_t http_status = -1;
  int32_t status =
      irx_http_get(client, url, ca_file, timeout_ms, timeout_ms, &response,
                   &http_status);
  if (status != expected_status || http_status != expected_code) {
    fprintf(stderr, "%s: HTTP status %d, runtime status %d\n", path,
            (int)http_status, (int)status);
    abort();
  }
  assert((response != NULL) == (status == IRX_HTTP_OK));
  return response;
}

static void check_read(irx_http_response* response, int32_t expected_status) {
  unsigned char* data = NULL;
  int64_t size = -1;
  assert(irx_http_read(response, 19, &data, &size) == expected_status);
  assert(data == NULL && size == 0);
}

static void read_connection_id(irx_http_client* client, const char* base,
                               const char* ca, unsigned char* connection_id) {
  irx_http_response* response =
      get(client, base, "/connection-id", ca, 2000, IRX_HTTP_OK, 200);
  size_t offset = 0;
  while (offset < 5) {
    unsigned char* data = NULL;
    int64_t size = 0;
    assert(irx_http_read(response, (int64_t)(5 - offset), &data, &size) ==
           IRX_HTTP_OK);
    assert(size > 0 && size <= (int64_t)(5 - offset));
    memcpy(connection_id + offset, data, (size_t)size);
    offset += (size_t)size;
    free(data);
  }
  check_read(response, IRX_HTTP_OK);
  irx_http_release(response);
}

int main(int argc, char** argv) {
  assert(argc == 5);
  const char* base = argv[1];
  const char* ca = argv[2];
  irx_http_client* client = NULL;
  assert(irx_http_client_create(&client) == IRX_HTTP_OK);

  check_read(NULL, IRX_HTTP_INVALID_ARGUMENT);
  get(client, "file://", "/unused", ca, 2000, IRX_HTTP_INVALID_ARGUMENT, 0);
  get(client, "http://127.0.0.1:1", "/", ca, 2000, IRX_HTTP_INVALID_ARGUMENT,
      0);
  get(client, argv[3], "/", ca, 2000, IRX_HTTP_INVALID_ARGUMENT, 0);
  get(client, argv[4], "/empty", ca, 2000, IRX_HTTP_TLS, 0);
  get(client, base, "/empty", NULL, 2000, IRX_HTTP_TLS, 0);

  irx_http_response* response =
      get(client, base, "/empty", ca, 2000, IRX_HTTP_OK, 204);
  get(client, base, "/empty", ca, 2000, IRX_HTTP_BUSY, 0);
  check_read(response, IRX_HTTP_OK);
  check_read(response, IRX_HTTP_OK);
  irx_http_release(response);

  response = get(client, base, "/redirect", ca, 2000, IRX_HTTP_OK, 302);
  check_read(response, IRX_HTTP_OK);
  irx_http_release(response);

  response = get(client, base, "/not-found", ca, 2000, IRX_HTTP_OK, 404);
  check_read(response, IRX_HTTP_OK);
  irx_http_release(response);

  unsigned char first_connection[5];
  unsigned char second_connection[5];
  read_connection_id(client, base, ca, first_connection);
  read_connection_id(client, base, ca, second_connection);
  assert(memcmp(first_connection, second_connection, 5) == 0);

  response = get(client, base, "/large", ca, 5000, IRX_HTTP_OK, 200);
  irx_http_client* second = NULL;
  assert(irx_http_client_create(&second) == IRX_HTTP_OK);
  irx_http_release(get(second, base, "/empty", ca, 2000, IRX_HTTP_OK, 204));
  irx_http_client_release(second);
  size_t total = 0;
  for (;;) {
    unsigned char* data = NULL;
    int64_t size = -1;
    assert(irx_http_read(response, 117, &data, &size) == IRX_HTTP_OK);
    assert(size >= 0 && size <= 117);
    if (!size) {
      assert(data == NULL);
      break;
    }
    for (int64_t index = 0; index < size; ++index, ++total) {
      assert(data[index] == (unsigned char)(total % 256));
    }
    free(data);
  }
  assert(total == 256 * 512);
  irx_http_release(response);

  response = get(client, base, "/early-close", ca, 5000, IRX_HTTP_OK, 200);
  irx_http_release(response);

  response = get(client, base, "/truncated", ca, 2000, IRX_HTTP_OK, 200);
  unsigned char* bytes = NULL;
  int64_t length = 0;
  assert(irx_http_read(response, 8, &bytes, &length) == IRX_HTTP_OK);
  assert(length == 1 && bytes[0] == 42);
  check_read(response, IRX_HTTP_TRANSPORT);
  irx_http_release(response);
  assert(bytes[0] == 42);
  free(bytes);

  response = get(client, base, "/slow", ca, 800, IRX_HTTP_OK, 200);
  check_read(response, IRX_HTTP_TIMEOUT);
  irx_http_release(response);
  get(client, base, "/oversized-headers", ca, 2000, IRX_HTTP_HEADER_LIMIT, 0);

  response = get(client, base, "/large", ca, 5000, IRX_HTTP_OK, 200);
  irx_http_client_release(client);
  check_read(response, IRX_HTTP_CLOSED);
  irx_http_release(response);

  irx_http_client_release(NULL);
  irx_http_release(NULL);
  return EXIT_SUCCESS;
}
