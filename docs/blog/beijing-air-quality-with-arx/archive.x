```
title: Archive five years of Beijing air-quality readings
```

import write_parquet from stdlib.parquet

import load_readings from readings


fn main() -> i32:
  readings: auto = load_readings()
  write_parquet(readings, "beijing-pm25.parquet", compression="zstd")
  print(readings.nrows())
  return 0
