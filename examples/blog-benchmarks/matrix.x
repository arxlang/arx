```
title: Multiply dense matrices with typed lists
```


fn main() -> i32:
  size: i64 = 192
  seed: i64 = 0
  with open("seed.txt") as source:
    seed = int(source.read())

  left: list[f64] = []
  right: list[f64] = []
  for index in range(size * size):
    left.append(cast((index + seed) % 31, f64) - 15.0)
    right.append(cast((index * 3 + seed) % 29, f64) - 14.0)

  checksum: f64 = 0.0
  for row in range(size):
    left_start: i64 = row * size
    for column in range(size):
      right_start: i64 = column * size
      value: f64 = 0.0
      for inner in range(size):
        value += left[left_start + inner] * right[right_start + inner]
      checksum += value
  print(cast(checksum, i64))
  return 0
