```
title: Count the hourly records in the Beijing CSV
```

import load_readings from readings


fn main() -> i32:
  readings: auto = load_readings()
  print(readings.nrows())
  return 0
