```
title: Native collection interfaces
```

import (DataFrame, List, Set, Tensor) from stdlib.typing

@[List]
class list:
  fn append(self, value: element) -> i32

@[Set]
class set:
  fn clear(self) -> none
  fn pop(self) -> element
  fn copy(self) -> set[element]
  fn is_empty(self) -> bool
  fn add(self, value: element) -> none
  fn remove(self, value: element) -> none
  fn discard(self, value: element) -> none
  fn contains(self, value: element) -> bool
  fn update(self, other: &set[element]) -> none
  fn intersection_update(self, other: &set[element]) -> none
  fn difference_update(self, other: &set[element]) -> none
  fn symmetric_difference_update(self, other: &set[element]) -> none
  fn union(self, other: &set[element]) -> set[element]
  fn intersection(self, other: &set[element]) -> set[element]
  fn difference(self, other: &set[element]) -> set[element]
  fn symmetric_difference(self, other: &set[element]) -> set[element]
  fn issubset(self, other: &set[element]) -> bool
  fn issuperset(self, other: &set[element]) -> bool
  fn isdisjoint(self, other: &set[element]) -> bool

@[Tensor]
class tensor:
  ...

@[DataFrame]
class dataframe:
  fn nrows(self) -> i64
  fn ncols(self) -> i64
