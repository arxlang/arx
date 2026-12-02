```
title: Compiled system clock and blocking sleep tests
```

import temporal from stdlib


fn test_utc_clock() -> none:
  before: timestamp = temporal.now()
  today: str = temporal.format_date(temporal.today_utc())
  after: timestamp = temporal.now()
  assert temporal.to_unix_us(before) > 0
  first_day: str = temporal.format_timestamp(before)[0:10]
  last_day: str = temporal.format_timestamp(after)[0:10]
  assert today == first_day or today == last_day


fn test_monotonic_clock_and_sleep() -> none:
  start: i64 = temporal.monotonic_ns()
  temporal.sleep(0.0)
  temporal.sleep(-0.0)
  assert temporal.monotonic_ns() >= start

  start = temporal.monotonic_ns()
  temporal.sleep(0.0000001)
  assert temporal.monotonic_ns() - start >= 1000

  start = temporal.monotonic_ns()
  temporal.sleep(0.025)
  assert temporal.monotonic_ns() - start >= 25000000


fn test_invalid_sleep_durations() -> none:
  zero: f64 = 0.0
  infinite: f64 = 1.0 / zero
  undefined: f64 = zero / zero
  for seconds in [-0.1, infinite, -infinite, undefined]:
    try:
      temporal.sleep(seconds)
      assert false, "invalid sleep duration accepted"
    except ValueError:
      continue
  try:
    temporal.sleep(1e20)
    assert false, "sleep duration overflow accepted"
  except OverflowError:
    return none
