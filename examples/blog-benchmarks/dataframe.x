```
title: Transform and reduce a nullable Series
```

import read_parquet from stdlib.parquet


fn main() -> i32:
  loaded: auto = read_parquet("samples.parquet", columns=["value"])
  frame: dataframe[value: f64 | none] = cast(
    loaded,
    dataframe[value: f64 | none]
  )
  values: auto = frame.value
  checksum: f64 = 0.0
  for offset in range(32):
    bias: f64 = cast(offset, f64)
    scaled: auto = values * cast(2.0, f64)
    calibrated: auto = scaled + bias
    checksum += fill_null(series_sum(calibrated), cast(0.0, f64))
  print(cast(checksum * 8.0, i64))
  return 0
