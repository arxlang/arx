```
title: Find the maximum recorded PM2.5 concentration in each year
```

import load_readings from readings


fn main() -> i32:
  readings: auto = load_readings()
  table: auto = dataframe(readings, schema={"year": i64 | none, "month": i64 | none, "day": i64 | none, "hour": i64 | none, "pm25": i64 | none})
  pm25: auto = table.pm25
  start: i64 = 0
  for year in range(2010, 2015):
    hours: i64 = 8760
    if year == 2012:
      hours = 8784
    stop: i64 = start + hours
    peak: auto = series_max(pm25[start:stop])
    assert not is_null(peak)
    print(fill_null(peak, cast(0, i64)))
    start = stop
  assert start == table.nrows()
  return 0
