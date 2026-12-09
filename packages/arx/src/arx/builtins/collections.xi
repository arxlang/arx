```
title: Native collection interfaces
```

@<ELEMENT>
class list:
  fn append(self, value: @{ELEMENT}) -> i32

@<ELEMENT>
class set:
  fn clear(self) -> none
  fn pop(self) -> @{ELEMENT}
  fn copy(self) -> set[@{ELEMENT}]
  fn is_empty(self) -> bool
  fn add(self, value: @{ELEMENT}) -> none
  fn remove(self, value: @{ELEMENT}) -> none
  fn discard(self, value: @{ELEMENT}) -> none
  fn contains(self, value: @{ELEMENT}) -> bool
  fn update(self, other: &set[@{ELEMENT}]) -> none
  fn intersection_update(self, other: &set[@{ELEMENT}]) -> none
  fn difference_update(self, other: &set[@{ELEMENT}]) -> none
  fn symmetric_difference_update(self, other: &set[@{ELEMENT}]) -> none
  fn union(self, other: &set[@{ELEMENT}]) -> set[@{ELEMENT}]
  fn intersection(self, other: &set[@{ELEMENT}]) -> set[@{ELEMENT}]
  fn difference(self, other: &set[@{ELEMENT}]) -> set[@{ELEMENT}]
  fn symmetric_difference(self, other: &set[@{ELEMENT}]) -> set[@{ELEMENT}]
  fn issubset(self, other: &set[@{ELEMENT}]) -> bool
  fn issuperset(self, other: &set[@{ELEMENT}]) -> bool
  fn isdisjoint(self, other: &set[@{ELEMENT}]) -> bool

@<DTYPE, *DIMS: Value[i64]+ | ...>
class tensor:
  ...

class dataframe:
  fn nrows(self) -> i64
  fn ncols(self) -> i64
