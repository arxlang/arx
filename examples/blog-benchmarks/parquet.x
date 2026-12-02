```
title: Project and sum a column from a Parquet file
```

import read_parquet from stdlib.parquet


fn main() -> i32:
  checksum: f64 = 0.0
  for scan in range(8):
    loaded: auto = read_parquet("samples.parquet", columns=["value"])
    frame: dataframe[value: f64 | none] = cast(
      loaded,
      dataframe[value: f64 | none]
    )
    checksum += fill_null(series_sum(frame.value), cast(0.0, f64))
  print(cast(checksum * 8.0, i64))
  return 0
