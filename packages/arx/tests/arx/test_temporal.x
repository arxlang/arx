```
title: Compiled temporal scalar tests
summary: Exercise runtime text and nominal temporal values.
```

import temporal from stdlib


fn date_from_text(text: str) -> date:
  return temporal.parse_date(text)


fn test_dates_and_times() -> none:
  day: date = date_from_text("1969-12-31")
  assert day == date("1969-12-31")
  day = date_from_text("2000-02-29")
  assert date("1970-01-01") < day <= date("2000-02-29")
  assert temporal.format_date(day) == "2000-02-29"
  assert temporal.format_date(date_from_text("0001-01-01")) == "0001-01-01"
  assert temporal.format_date(date_from_text("9999-12-31")) == "9999-12-31"
  midnight: time = temporal.parse_time("00:00:00")
  near_midnight: time = temporal.parse_time("23:59:59.9")
  assert midnight == time("00:00")
  assert near_midnight > midnight
  assert near_midnight == time("23:59:59.900000")
  assert temporal.format_time(near_midnight) == "23:59:59.900000"


fn test_datetime_and_timestamp() -> none:
  local: datetime = temporal.parse_datetime("1969-12-31T23:59:59.999999")
  assert local == datetime("1969-12-31T23:59:59.999999")
  assert temporal.format_datetime(local) == "1969-12-31T23:59:59.999999"
  stamp: timestamp = temporal.parse_timestamp(
    "1970-01-01T00:59:59.999999+01:00"
  )
  epoch: timestamp = temporal.from_unix_us(0)
  assert stamp < epoch
  assert stamp != epoch
  assert stamp == timestamp("1970-01-01T00:59:59.999999+01:00")
  assert temporal.to_unix_us(stamp) == -1
  assert temporal.format_timestamp(stamp) == "1969-12-31T23:59:59.999999Z"
  assert epoch == timestamp("1970-01-01T00:00:00")
  stamp = temporal.parse_timestamp("2024-12-31T23:00:00-02:00")
  assert temporal.format_timestamp(stamp) == "2025-01-01T01:00:00Z"
  assert temporal.format_timestamp(
    temporal.from_unix_us(-62135596800000000)
  ) == "0001-01-01T00:00:00Z"
  assert temporal.format_timestamp(
    temporal.from_unix_us(253402300799999999)
  ) == "9999-12-31T23:59:59.999999Z"


fn test_invalid_dates_and_times() -> none:
  for text in ["1900-02-29", "0000-01-01", "２０２４-01-01", "2024-04-31"]:
    try:
      temporal.parse_date(text)
      assert false, "invalid date accepted"
    except ValueError:
      continue
  for text in ["23:59:60", "24:00:00", "00:00:00.", "00:00:00.0000001"]:
    try:
      temporal.parse_time(text)
      assert false, "invalid time accepted"
    except ValueError:
      continue
  try:
    temporal.parse_datetime("2000-01-01T00:00:00Z")
    assert false, "datetime accepted an offset"
  except ValueError:
    return none


fn test_invalid_timestamps() -> none:
  for text in [
    "2024-01-01T00:00:00",
    "2024-01-01T00:00:00-00:00",
    "2024-01-01T00:00:00+24:00",
    "2024-01-01T00:00:00-00:60",
    "2024-01-01T00:00:00.1234567Z"
  ]:
    try:
      temporal.parse_timestamp(text)
      assert false, "invalid timestamp accepted"
    except ValueError:
      continue
  overflowed: bool = false
  try:
    temporal.parse_timestamp("0001-01-01T00:00:00+00:01")
  except OverflowError:
    overflowed = true
  assert overflowed, "UTC normalization overflow accepted"
  try:
    temporal.from_unix_us(253402300800000000)
    assert false, "Unix microseconds outside calendar range accepted"
  except OverflowError:
    return none
