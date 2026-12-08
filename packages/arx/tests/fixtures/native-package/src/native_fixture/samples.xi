```
title: Package-owned scalar adapter interfaces
```

import Element from native_fixture.contracts

@{Element}
class Samples:
  fn __init__(self, initial: ELEMENT) -> none
  fn read(self) -> ELEMENT
  fn set_value(self, value: ELEMENT) -> none
  fn adjust(self, delta: i8, offset: u16) -> i32

class Meter:
  fn __init__(self, initial: i32) -> none
  fn read(self) -> i32
