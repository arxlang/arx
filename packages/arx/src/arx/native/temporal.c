/* Platform clocks and blocking sleep for stdlib.temporal. */
#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#elif !defined(_WIN32_WINNT)
#define _WIN32_WINNT 0x0602
#endif

#include <stdint.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <errno.h>
#include <time.h>
#endif

#define MICROS_PER_SECOND INT64_C(1000000)
#define NANOS_PER_SECOND INT64_C(1000000000)

/* Clock calls return a scalar or one of two sentinels below the supported
 * Unix calendar range and outside the nonnegative monotonic domain. */
#define CLOCK_OS_ERROR INT64_MIN
#define CLOCK_OVERFLOW (INT64_MIN + 1)

enum sleep_status {
  SLEEP_OK = 0,
  SLEEP_OS_ERROR = 1,
  SLEEP_OVERFLOW = 2,
  SLEEP_INVALID = 3
};

/* The fraction is nonnegative and smaller than the number of units per
 * second. Exclude the reserved sentinels from successful readings. */
static int64_t combine_seconds(int64_t seconds, int64_t units,
                               int64_t fraction) {
  if (seconds < INT64_MIN / units ||
      seconds > (INT64_MAX - fraction) / units) {
    return CLOCK_OVERFLOW;
  }
  int64_t value = seconds * units + fraction;
  return value <= CLOCK_OVERFLOW ? CLOCK_OVERFLOW : value;
}

#ifdef _WIN32

int64_t arx_temporal_now_us(void) {
  FILETIME clock;
  GetSystemTimePreciseAsFileTime(&clock);
  uint64_t ticks = ((uint64_t)clock.dwHighDateTime << 32) |
                   clock.dwLowDateTime;
  const uint64_t unix_epoch = UINT64_C(116444736000000000);
  if (ticks >= unix_epoch) return (int64_t)((ticks - unix_epoch) / 10);
  /* Round toward the preceding microsecond when the clock predates 1970. */
  return -(int64_t)((unix_epoch - ticks + 9) / 10);
}

static int64_t counter_fraction_ns(uint64_t ticks, uint64_t frequency) {
  if (ticks <= UINT64_MAX / NANOS_PER_SECOND) {
    return (int64_t)(ticks * NANOS_PER_SECOND / frequency);
  }
  /* Scale one bit at a time for high frequencies. Both additions are
   * bounded by twice the signed frequency, which fits in uint64_t. */
  uint64_t quotient = 0;
  uint64_t remainder = 0;
  for (uint64_t bit = UINT64_C(1) << 29; bit != 0; bit >>= 1) {
    remainder *= 2;
    quotient = 2 * quotient + remainder / frequency;
    remainder %= frequency;
    if (NANOS_PER_SECOND & bit) {
      remainder += ticks;
      quotient += remainder / frequency;
      remainder %= frequency;
    }
  }
  return (int64_t)quotient;
}

int64_t arx_temporal_monotonic_ns(void) {
  LARGE_INTEGER frequency;
  LARGE_INTEGER counter;
  if (!QueryPerformanceFrequency(&frequency) || frequency.QuadPart <= 0 ||
      !QueryPerformanceCounter(&counter)) {
    return CLOCK_OS_ERROR;
  }
  if (counter.QuadPart < 0) return CLOCK_OVERFLOW;
  int64_t seconds = counter.QuadPart / frequency.QuadPart;
  int64_t fraction = counter_fraction_ns(
      (uint64_t)(counter.QuadPart % frequency.QuadPart),
      (uint64_t)frequency.QuadPart);
  return combine_seconds(seconds, NANOS_PER_SECOND, fraction);
}

int32_t arx_temporal_sleep_us(int64_t duration_us) {
  if (duration_us < 0) return SLEEP_INVALID;
  if (duration_us == 0) return SLEEP_OK;
  if (duration_us > INT64_MAX / 10) return SLEEP_OVERFLOW;

  int64_t start_ns = arx_temporal_monotonic_ns();
  if (start_ns < 0) {
    return start_ns == CLOCK_OVERFLOW ? SLEEP_OVERFLOW : SLEEP_OS_ERROR;
  }
  HANDLE timer = CreateWaitableTimerW(NULL, FALSE, NULL);
  if (timer == NULL) return SLEEP_OS_ERROR;

  int64_t remaining_us = duration_us;
  int32_t status = SLEEP_OS_ERROR;
  for (;;) {
    LARGE_INTEGER due_time;
    due_time.QuadPart = -remaining_us * 10;
    if (!SetWaitableTimer(timer, &due_time, 0, NULL, NULL, FALSE) ||
        WaitForSingleObject(timer, INFINITE) != WAIT_OBJECT_0) {
      break;
    }
    /* A relative timer can signal early at the system clock's granularity. */
    int64_t end_ns = arx_temporal_monotonic_ns();
    if (end_ns < start_ns) {
      if (end_ns == CLOCK_OVERFLOW) status = SLEEP_OVERFLOW;
      break;
    }
    int64_t elapsed_us = (end_ns - start_ns) / 1000;
    if (elapsed_us >= duration_us) {
      status = SLEEP_OK;
      break;
    }
    remaining_us = duration_us - elapsed_us;
  }
  if (!CloseHandle(timer)) return SLEEP_OS_ERROR;
  return status;
}

#else

int64_t arx_temporal_now_us(void) {
  struct timespec clock;
  if (clock_gettime(CLOCK_REALTIME, &clock) != 0) return CLOCK_OS_ERROR;
  return combine_seconds((int64_t)clock.tv_sec, MICROS_PER_SECOND,
                         clock.tv_nsec / 1000);
}

int64_t arx_temporal_monotonic_ns(void) {
  struct timespec clock;
  if (clock_gettime(CLOCK_MONOTONIC, &clock) != 0) return CLOCK_OS_ERROR;
  if (clock.tv_sec < 0) return CLOCK_OVERFLOW;
  return combine_seconds((int64_t)clock.tv_sec, NANOS_PER_SECOND,
                         clock.tv_nsec);
}

int32_t arx_temporal_sleep_us(int64_t duration_us) {
  if (duration_us < 0) return SLEEP_INVALID;
  if (duration_us == 0) return SLEEP_OK;

  int64_t seconds = duration_us / MICROS_PER_SECOND;
  struct timespec request;
  request.tv_sec = (time_t)seconds;
  if ((int64_t)request.tv_sec != seconds) return SLEEP_OVERFLOW;
  request.tv_nsec = (long)(duration_us % MICROS_PER_SECOND) * 1000;

  struct timespec remaining;
  while (nanosleep(&request, &remaining) != 0) {
    if (errno != EINTR) return SLEEP_OS_ERROR;
    request = remaining;
  }
  return SLEEP_OK;
}

#endif
