```
title: Package-owned scalar adapter interfaces
```

import List from stdlib.typing

@[List]
class Samples:
  fn __init__(self, initial: element) -> none
  fn read(self) -> element
  fn set_value(self, value: element) -> none
  fn adjust(self, delta: i8, offset: u16) -> i32

class Meter:
  fn __init__(self, initial: i32) -> none
  fn read(self) -> i32
