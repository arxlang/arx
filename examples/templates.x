```
title: Template example
summary: Uses a shared class parameter contract and specializes a function.
```

import List as Element from stdlib.typing


@{Element}
class Box:
  value: element


@<T: i32 | f64>
fn add(lhs: T, rhs: T) -> T:
  ```
  title: add
  summary: Adds two values that share the same template-bound type.
  ```
  return lhs + rhs

fn main() -> i32:
  ```
  title: main
  summary: Calls inferred and explicit template specializations.
  ```
  box: auto = Box<i32>()
  box.value = 1
  print(add(box.value, 2))
  print(add<f64>(1.5, 2.5))
  return 0
