```
title: Temporal
summary: Work with calendar values, system clocks, and blocking waits.
```

MICROS_PER_SECOND: const :: i64 = 1000000
MICROS_PER_MINUTE: const :: i64 = 60000000
MICROS_PER_HOUR: const :: i64 = 3600000000
MICROS_PER_DAY: const :: i64 = 86400000000
EPOCH_DAY: const :: i64 = 719162
MIN_UNIX_US: const :: i64 = -62135596800000000
MAX_UNIX_US: const :: i64 = 253402300799999999
CLOCK_OVERFLOW: const :: i64 = -9223372036854775807
MAX_F64: const :: f64 = 1.7976931348623157e308

extern arx_temporal_now_us() -> private :: i64
extern arx_temporal_monotonic_ns() -> private :: i64
extern arx_temporal_sleep_us(duration_us: i64) -> private :: i32


fn read_digits(text: str, start: i64, width: i64) -> private :: i64:
  value: i64 = 0
  for index in range(start, start + width):
    digit: i64 = ord(text[index]) - 48
    if digit < 0 or digit > 9:
      raise ValueError("temporal fields require ASCII digits")
    value = value * 10 + digit
  return value


fn leap_year(year: i64) -> private :: bool:
  return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


fn month_length(year: i64, month: i64) -> private :: i64:
  if month == 2:
    if leap_year(year):
      return 29
    return 28
  if month == 4 or month == 6 or month == 9 or month == 11:
    return 30
  return 31


fn days_before_year(year: i64) -> private :: i64:
  years: i64 = year - 1
  return years * 365 + years / 4 - years / 100 + years / 400


fn parse_date_days(text: str) -> private :: i64:
  if text[4] != "-" or text[7] != "-":
    raise ValueError("expected YYYY-MM-DD")
  year: i64 = read_digits(text, 0, 4)
  month: i64 = read_digits(text, 5, 2)
  day: i64 = read_digits(text, 8, 2)
  if year == 0 or month < 1 or month > 12:
    raise ValueError("calendar year or month out of range")
  if day < 1 or day > month_length(year, month):
    raise ValueError("calendar day out of range")
  days: i64 = days_before_year(year) + day - 1 - EPOCH_DAY
  for prior_month in range(1, month):
    days += month_length(year, prior_month)
  return days


fn parse_time_us(text: str, start: i64, stop: i64) -> private :: i64:
  size: i64 = stop - start
  if size < 8 or size == 9 or size > 15:
    raise ValueError("expected HH:MM:SS with up to six fractional digits")
  if text[start + 2] != ":" or text[start + 5] != ":":
    raise ValueError("expected HH:MM:SS")
  hour: i64 = read_digits(text, start, 2)
  minute: i64 = read_digits(text, start + 3, 2)
  second: i64 = read_digits(text, start + 6, 2)
  if hour > 23 or minute > 59 or second > 59:
    raise ValueError("time of day out of range")
  fraction: i64 = 0
  if size > 8:
    if text[start + 8] != ".":
      raise ValueError("expected a decimal point before fractional seconds")
    fraction = read_digits(text, start + 9, size - 9)
    for unused in range(size, 15):
      fraction *= 10
  return (
    hour * MICROS_PER_HOUR + minute * MICROS_PER_MINUTE +
    second * MICROS_PER_SECOND + fraction
  )


fn parse_datetime_us(text: str, stop: i64) -> private :: i64:
  if stop < 19 or stop > 26 or text[10] != "T":
    raise ValueError("expected a date and time separated by T")
  return parse_date_days(text) * MICROS_PER_DAY + parse_time_us(text, 11, stop)


fn decimal(value: i64, width: i64) -> private :: str:
  digit: str = chr(48 + value % 10)
  if width == 1:
    return digit
  return decimal(value / 10, width - 1) + digit


fn format_date_days(days: i64) -> private :: str:
  # Each 400-year Gregorian cycle has 146097 days. Estimate the year from
  # the remaining days and correct for leap days with the forward formula.
  ordinal: i64 = days + EPOCH_DAY
  cycle: i64 = ordinal / 146097
  year: i64 = cycle * 400 + (ordinal % 146097) / 365 + 1
  while days_before_year(year) > ordinal:
    year -= 1
  day: i64 = ordinal - days_before_year(year) + 1
  month: i64 = 1
  size: i64 = month_length(year, month)
  while day > size:
    day -= size
    month += 1
    size = month_length(year, month)
  return decimal(year, 4) + "-" + decimal(month, 2) + "-" + decimal(day, 2)


fn format_time_us(value: i64) -> private :: str:
  hours: i64 = value / MICROS_PER_HOUR
  minutes: i64 = (value % MICROS_PER_HOUR) / MICROS_PER_MINUTE
  seconds: i64 = (value % MICROS_PER_MINUTE) / MICROS_PER_SECOND
  fraction: i64 = value % MICROS_PER_SECOND
  text: str = (
    decimal(hours, 2) + ":" + decimal(minutes, 2) + ":" + decimal(seconds, 2)
  )
  if fraction != 0:
    return text + "." + decimal(fraction, 6)
  return text


fn unix_day(value: i64) -> private :: i64:
  days: i64 = value / MICROS_PER_DAY
  if value % MICROS_PER_DAY < 0:
    return days - 1
  return days


fn format_datetime_us(value: i64) -> private :: str:
  days: i64 = unix_day(value)
  time_us: i64 = value - days * MICROS_PER_DAY
  return format_date_days(days) + "T" + format_time_us(time_us)


fn parse_date(text: str) -> date:
  ```
  title: Parse an ISO calendar date.
  summary: Accepts YYYY-MM-DD in years 0001 through 9999.
    Invalid text or a nonexistent date raises ValueError.
  ```
  if len(text) != 10:
    raise ValueError("expected YYYY-MM-DD")
  return cast(cast(parse_date_days(text), i32), date)


fn parse_time(text: str) -> time:
  ```
  title: Parse a time of day.
  summary: Accepts HH:MM:SS and an optional fraction of one to six digits.
    Invalid text raises ValueError.
  ```
  return cast(parse_time_us(text, 0, len(text)), time)


fn parse_datetime(text: str) -> datetime:
  ```
  title: Parse a calendar date and time without a timezone.
  summary: Accepts YYYY-MM-DD followed by T and a time of day.
    Invalid text raises ValueError.
  ```
  return cast(parse_datetime_us(text, len(text)), datetime)


fn from_unix_us(value: i64) -> timestamp:
  ```
  title: Construct a timestamp from signed Unix microseconds.
  summary: Values outside UTC years 0001 through 9999 raise OverflowError.
  ```
  if value < MIN_UNIX_US or value > MAX_UNIX_US:
    raise OverflowError("timestamp is outside calendar range")
  return cast(value, timestamp)


fn to_unix_us(value: timestamp) -> i64:
  ```
  title: Return the signed Unix microseconds of a timestamp.
  ```
  return cast(value, i64)


fn parse_timestamp(text: str) -> timestamp:
  ```
  title: Parse a UTC instant from a timestamp with an explicit offset.
  summary: Accepts a date and time followed by Z or a numeric offset.
    An unknown offset or invalid text raises ValueError. A normalized UTC
    value outside years 0001 through 9999 raises OverflowError.
  ```
  size: i64 = len(text)
  if size < 20 or size > 32:
    raise ValueError("timestamp requires Z or a numeric UTC offset")
  zone: i64 = size - 1
  offset: i64 = 0
  if text[zone] != "Z":
    zone = size - 6
    sign: str = text[zone]
    if (sign != "+" and sign != "-") or text[zone + 3] != ":":
      raise ValueError("timestamp requires Z or a numeric UTC offset")
    hours: i64 = read_digits(text, zone + 1, 2)
    minutes: i64 = read_digits(text, zone + 4, 2)
    if hours > 23 or minutes > 59:
      raise ValueError("UTC offset out of range")
    offset = hours * MICROS_PER_HOUR + minutes * MICROS_PER_MINUTE
    if sign == "-":
      if offset == 0:
        raise ValueError("unknown UTC offset is unsupported")
      offset = -offset
  return from_unix_us(parse_datetime_us(text, zone) - offset)


fn format_date(value: date) -> str:
  ```
  title: Format a calendar date as YYYY-MM-DD.
  ```
  return format_date_days(cast(cast(value, i32), i64))


fn format_time(value: time) -> str:
  ```
  title: Format a time of day with six fractional digits when nonzero.
  ```
  return format_time_us(cast(value, i64))


fn format_datetime(value: datetime) -> str:
  ```
  title: Format a calendar date and time without a timezone.
  ```
  return format_datetime_us(cast(value, i64))


fn format_timestamp(value: timestamp) -> str:
  ```
  title: Format a UTC timestamp with a trailing Z.
  ```
  return format_datetime_us(to_unix_us(value)) + "Z"


fn read_clock(value: i64, clock: str) -> private :: i64:
  # The native ABI reserves the two smallest i64 values for clock failures.
  if value == CLOCK_OVERFLOW:
    raise OverflowError(clock + " reading is out of range")
  if value < CLOCK_OVERFLOW:
    raise OSError("could not read " + clock)
  return value


fn now() -> timestamp:
  ```
  title: Read the current system time as a UTC timestamp.
  summary: The reading has microsecond precision and may move backward when
    the wall clock changes. A platform failure raises OSError. An instant
    outside UTC years 0001 through 9999 raises OverflowError.
  ```
  return from_unix_us(read_clock(arx_temporal_now_us(), "wall clock"))


fn today_utc() -> date:
  ```
  title: Return the current UTC calendar date.
  summary: Uses the system clock and propagates failures from now().
  ```
  return cast(cast(unix_day(to_unix_us(now())), i32), date)


fn monotonic_ns() -> i64:
  ```
  title: Read the monotonic clock in nanoseconds from an unspecified origin.
  summary: Subtract two readings to measure elapsed time. Clock resolution
    depends on the platform. A platform failure raises OSError and an
    out-of-range reading raises OverflowError.
  ```
  return read_clock(arx_temporal_monotonic_ns(), "monotonic clock")


fn sleep(seconds: f64) -> none:
  ```
  title: Block the calling thread for a duration in seconds.
  summary: Zero returns immediately. Positive durations round up to a whole
    microsecond before waiting. Platform scheduling can extend the wait.
    Nonfinite or negative durations raise ValueError. A duration outside
    the platform range raises OverflowError. A failed wait raises OSError.
  parameters:
    seconds: Finite nonnegative duration in seconds.
  ```
  if not (seconds >= 0.0 and seconds <= MAX_F64):
    raise ValueError("sleep duration must be finite and nonnegative")
  if seconds == 0.0:
    return none
  scaled: f64 = seconds * cast(MICROS_PER_SECOND, f64)
  duration_us: i64 = cast(scaled, i64)
  if cast(duration_us, f64) < scaled:
    duration_us += 1
  status: i32 = arx_temporal_sleep_us(duration_us)
  if status == 2:
    raise OverflowError("sleep duration is outside the platform range")
  if status != 0:
    raise OSError("could not complete sleep")
