```
title: Load hourly Beijing PM2.5 readings
```

import read_csv from stdlib.csv


fn load_readings() -> dataframe[...]:
  return read_csv(
    "beijing-pm25.csv",
    header=false,
    skiprows=1,
    names=[
      "id", "year", "month", "day", "hour", "pm25", "dew_point",
      "temperature", "pressure", "wind_direction", "wind_speed",
      "snow_hours", "rain_hours",
    ],
    columns=["year", "month", "day", "hour", "pm25"],
    null_values=["NA"],
    block_size=4194304
  )
