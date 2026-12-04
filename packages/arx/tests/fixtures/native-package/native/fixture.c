/* Generic package-boundary fixture, not a renderer or an encoder. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "jpeg_payload.h"

#ifdef __cplusplus
extern "C" {
#endif

static int64_t current_token;
static int active;
static int released;

int64_t fixture_create(int32_t size) {
  if (size <= 0 || active || current_token == INT64_MAX)
    return 0;
  active = 1;
  return ++current_token;
}

int32_t fixture_note(int64_t token, double value, const char *label) {
  if (!active || token != current_token)
    return 1;
  if (!isfinite(value) || !label || !strlen(label))
    return 2;
  return 0;
}

int32_t fixture_write(int64_t token, const char *path, int32_t kind) {
  static const unsigned char binary[] = {0, 255, 128, 10, 13};
  if (!active || token != current_token)
    return 1;
  if (!path || (kind != 0 && kind != 1))
    return 2;
  FILE *output = fopen(path, "wb");
  if (!output)
    return 3;
  const unsigned char *data = kind == 0 ? jpeg_payload : binary;
  size_t size = kind == 0 ? sizeof(jpeg_payload) : sizeof(binary);
  int failed = fwrite(data, 1, size, output) != size;
  if (fclose(output))
    failed = 1;
  return failed ? 4 : 0;
}

int32_t fixture_release(int64_t token) {
  if (!active || token != current_token)
    return 1;
  active = 0;
  ++released;
  return 0;
}

/* Single-threaded fixture. Stale generations cannot address reused slots. */
static struct { int64_t token; int32_t value; } samples[8];
static int64_t next_sample;
static int32_t live_samples, dropped_samples;

int32_t sample_create(int32_t initial, int64_t *out) {
  for (unsigned i = 0; i < 8; ++i) {
    if (samples[i].token) continue;
    if (next_sample == INT64_MAX) return 3;
    samples[i].token = ++next_sample;
    samples[i].value = initial;
    if (initial < 0) {
      samples[i].token = 0;
      return 7;
    }
    if (initial == 0) { /* Deliberately faulty adapter for the token guard. */
      samples[i].token = 0;
      return 0;
    }
    *out = samples[i].token;
    ++live_samples;
    return 0;
  }
  return 2;
}

static int sample_index(int64_t token) {
  for (unsigned i = 0; token > 0 && i < 8; ++i)
    if (samples[i].token == token) return (int)i;
  return -1;
}

int32_t sample_read(int64_t token, int32_t *out) {
  int i = sample_index(token);
  if (i < 0) return 1;
  if (samples[i].value == 99) return 12;
  *out = samples[i].value;
  return 0;
}

int32_t sample_set(int64_t token, int32_t value) {
  int i = sample_index(token);
  if (i < 0) return 1;
  if (value < 0) return 9;
  samples[i].value = value;
  return 0;
}

int32_t sample_adjust(int64_t token, int8_t delta, uint16_t offset,
                      int32_t *out) {
  int i = sample_index(token);
  if (i < 0) return 1;
  int64_t adjusted = (int64_t)samples[i].value + delta + offset;
  if (adjusted < INT32_MIN || adjusted > INT32_MAX) return 2;
  *out = (int32_t)adjusted;
  return 0;
}

void sample_release(int64_t token) {
  int i = sample_index(token);
  if (i < 0) return;
  samples[i].token = 0;
  --live_samples;
  ++dropped_samples;
}
int32_t sample_alive(void) { return live_samples; }
int32_t sample_drops(void) { return dropped_samples; }

int32_t fixture_alive(void) { return active; }
int32_t fixture_releases(void) { return released; }

#ifdef __cplusplus
}
#endif
