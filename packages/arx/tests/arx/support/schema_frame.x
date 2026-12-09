```
title: Owned records and a two-column frame
```

import MySeries from tests.arx.support.owned_collections

@<[**FIELDS]>
class Record:
  ```
  title: One owned field per schema label
  ```
  **@{FIELDS}

@<A, B>
class MyDF:
  ```
  title: Own two series with instance-specific column labels
  ```
  left: private :: MySeries[@{A}]
  right: private :: MySeries[@{B}]
  left_name: private :: str
  right_name: private :: str

  fn __init__(
    self, left_name: str, left: MySeries[@{A}], right_name: str, right: MySeries[@{B}]
  ) -> none:
    if left_name == right_name:
      raise ValueError("duplicate column")
    if left.size() != right.size():
      raise ValueError("column lengths differ")
    self.left = left.snapshot()
    self.right = right.snapshot()
    self.left_name = left_name
    self.right_name = right_name

  fn nrows(self) -> i64:
    return self.left.size()

  fn first(self, name: str) -> MySeries[@{A}]:
    if name != self.left_name:
      raise ValueError("unknown first column")
    return self.left.snapshot()

  fn second(self, name: str) -> MySeries[@{B}]:
    if name != self.right_name:
      raise ValueError("unknown second column")
    return self.right.snapshot()

  fn append(self, first: @{A}, second: @{B}) -> none:
    left: MySeries[@{A}] = self.left.appended(first)
    right: MySeries[@{B}] = self.right.appended(second)
    self.left = left
    self.right = right

  fn __slice__(
    self, start: i64 = 0, stop: i64 = self.left.size(), step: i64 = 1
  ) -> MyDF[@{A}, @{B}]:
    left: MySeries[@{A}] = self.left[start:stop:step]
    right: MySeries[@{B}] = self.right[start:stop:step]
    return MyDF<@{A}, @{B}>(self.left_name, left, self.right_name, right)


@<A, B>
fn project_reversed(frame: MyDF[@{A}, @{B}], first: str, second: str) -> MyDF[@{B}, @{A}]:
  ```
  title: Project both columns in the requested reverse order
  ```
  return MyDF<@{B}, @{A}>(first, frame.second(first), second, frame.first(second))
