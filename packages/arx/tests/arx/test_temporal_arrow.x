```
title: Typed Arrow RecordBatch temporal values
```

import (Schema, BatchBuilder, RecordBatch) from stdlib.arrow
import temporal from stdlib


fn test_exact_arrow_temporal_values() -> none:
  schema: Schema = Schema()
  schema.add("day", "date32[day]")
  schema.add("day_ms", "date64[ms]")
  schema.add("time_s", "time32[s]")
  schema.add("time_ms", "time32[ms]")
  schema.add("time_us", "time64[us]")
  schema.add("time_ns", "time64[ns]")
  schema.add("local", "timestamp[s]")
  schema.add("utc", "timestamp[ms, tz=UTC]")
  schema.add("offset", "timestamp[us, tz=America/Sao_Paulo]")
  schema.add("precise", "timestamp[ns, tz=UTC]")
  builder: BatchBuilder = BatchBuilder(schema)
  day: date = temporal.parse_date("1969-12-31")
  clock: time = temporal.parse_time("01:00:01")
  local: datetime = temporal.parse_datetime("1969-12-31T23:59:59")
  instant: timestamp = temporal.parse_timestamp("1970-01-01T00:59:59+01:00")

  builder.append_date_value(0, day)
  builder.append_date_value(1, day)
  for col in range(2, 6):
    builder.append_time_value(cast(col, i32), clock)
  builder.append_datetime_value(6, local)
  for col in range(7, 10):
    builder.append_timestamp_value(cast(col, i32), instant)
  batch: RecordBatch = builder.finish()

  assert batch.get_date_value(0, 0) == day
  assert batch.get_date_value(1, 0) == day
  assert batch.get_date(0, 0) == -1
  assert batch.get_date(1, 0) == -86400000
  for col in range(2, 6):
    assert batch.get_time_value(cast(col, i32), 0) == clock
  assert batch.get_time(2, 0) == 3601
  assert batch.get_time(3, 0) == 3601000
  assert batch.get_time(4, 0) == 3601000000
  assert batch.get_time(5, 0) == 3601000000000
  assert batch.get_datetime_value(6, 0) == local
  assert batch.get_timestamp(6, 0) == -1
  for col in range(7, 10):
    assert batch.get_timestamp_value(cast(col, i32), 0) == instant
  assert batch.get_timestamp(7, 0) == -1000
  assert batch.get_timestamp(8, 0) == -1000000
  assert batch.get_timestamp(9, 0) == -1000000000
  assert batch.schema().equals(schema)


fn test_failed_temporal_appends_preserve_builder() -> none:
  schema: Schema = Schema()
  schema.add("clock", "time32[ms]")
  schema.add("local", "timestamp[s]")
  schema.add("instant", "timestamp[ns, tz=UTC]")
  builder: BatchBuilder = BatchBuilder(schema)
  try:
    builder.append_time_value(0, time("00:00:00.000001"))
    assert false, "lossy time append accepted"
  except ValueError:
    builder.append_time_value(0, time("00:00:00.001"))
  try:
    builder.append_timestamp_value(1, timestamp("1970-01-01T00:00:00Z"))
    assert false, "instant appended to a timezone-free field"
  except TypeError:
    builder.append_datetime_value(1, datetime("1969-12-31T23:59:59"))
  try:
    builder.append_datetime_value(2, datetime("1970-01-01T00:00:00"))
    assert false, "datetime appended to a timezone-aware field"
  except TypeError:
    assert schema.type_name(2) == "timestamp[ns, tz=UTC]"
  try:
    builder.append_timestamp_value(2, timestamp("9999-12-31T00:00:00Z"))
    assert false, "nanosecond overflow accepted"
  except OverflowError:
    builder.append_timestamp_value(2, temporal.from_unix_us(-1))
  batch: RecordBatch = builder.finish()
  assert batch.nrows() == 1
  assert batch.get_time(0, 0) == 1
  assert batch.get_timestamp(1, 0) == -1
  assert batch.get_timestamp(2, 0) == -1000


fn test_typed_temporal_reads_reject_invalid_storage() -> none:
  schema: Schema = Schema()
  schema.add("partial_day", "date64[ms]")
  schema.add("submicro_time", "time64[ns]")
  schema.add("next_day", "time64[us]")
  schema.add("submicro_stamp", "timestamp[ns, tz=UTC]")
  schema.add("overflow", "timestamp[s]")
  schema.add("null_day", "date32[day]", true)
  schema.add("outside_calendar", "date32[day]")
  builder: BatchBuilder = BatchBuilder(schema)
  builder.append_date(0, -1)
  builder.append_time(1, 1001)
  builder.append_time(2, 86400000000)
  builder.append_timestamp(3, -1)
  builder.append_timestamp(4, 9223372036854775807)
  builder.append_null(5)
  builder.append_date(6, 2932897)
  batch: RecordBatch = builder.finish()

  try:
    batch.get_date_value(0, 0)
    assert false, "partial date64 day accepted"
  except ValueError:
    assert batch.get_date(0, 0) == -1
  for col in [1, 2]:
    try:
      batch.get_time_value(cast(col, i32), 0)
      assert false, "invalid time storage accepted"
    except ValueError:
      continue
  try:
    batch.get_timestamp_value(3, 0)
    assert false, "sub-microsecond timestamp accepted"
  except ValueError:
    assert batch.get_timestamp(3, 0) == -1
  try:
    batch.get_datetime_value(4, 0)
    assert false, "epoch scaling overflow accepted"
  except OverflowError:
    assert batch.get_timestamp(4, 0) == 9223372036854775807
  try:
    batch.get_date_value(5, 0)
    assert false, "null date accepted"
  except ValueError:
    assert batch.is_null(5, 0)
  try:
    batch.get_date_value(6, 0)
    assert false, "out-of-range calendar date accepted"
  except OverflowError:
    assert batch.get_date(6, 0) == 2932897
  try:
    batch.get_datetime_value(3, 0)
    assert false, "timezone-aware field read as datetime"
  except TypeError:
    assert batch.schema().type_name(3) == "timestamp[ns, tz=UTC]"
  try:
    batch.get_timestamp_value(4, 0)
    assert false, "timezone-free field read as timestamp"
  except TypeError:
    assert batch.schema().type_name(4) == "timestamp[s]"
  try:
    batch.get_time_value(0, 0)
    assert false, "date field read as time"
  except TypeError:
    assert batch.get_date(0, 0) == -1
  try:
    batch.get_date_value(0, 1)
    assert false, "out-of-bounds row accepted"
  except IndexError:
    assert batch.nrows() == 1
