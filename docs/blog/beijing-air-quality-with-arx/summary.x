```
title: Summarize the recorded PM2.5 concentrations
```

import load_readings from readings


fn main() -> i32:
  readings: auto = load_readings()
  table: auto = dataframe(readings, schema={"year": i64 | none, "month": i64 | none, "day": i64 | none, "hour": i64 | none, "pm25": i64 | none})
  pm25: auto = table.pm25
  count: i64 = series_count(pm25)
  assert count > 0
  print(count)
  print(table.nrows() - count)
  print(fill_null(series_mean(pm25), cast(0.0, f64)))
  print(fill_null(series_max(pm25), cast(0, i64)))
  return 0
