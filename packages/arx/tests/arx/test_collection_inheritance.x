```
title: Exercise inherited native collection storage and annotation signatures
```

import copy from stdlib.memory

class History(list):
  count: i32 = 0

  fn record(self, value: element) -> none:
    self.append(value)
    self.count += 1

  fn __copy__(self) -> History[element]:
    result: History[element] = History()
    for value in self:
      result.record(value)
    return result

class Tags(set):
  version: i32 = 1

fn conflict(items: &&list[i32], alias: History[i32]) -> none:
  items.append(2)
  alias.append(3)

class Fallible(list):
  fn __init__(self, item: element) -> none:
    self.append(item)
    raise RuntimeError("initialization stopped")

fn test_native_collection_subclasses() -> none:
  values: History[i32] = History()
  values.record(7)
  assert len(values) == 1
  assert values[0] == 7
  alias: History[i32] = values
  alias.record(8)
  values[1] = 6
  values[1] += 2
  assert values.count == 2
  independent: History[i32] = copy(values)
  values.record(9)
  assert len(independent) == 2
  assert independent[1] == 8
  caught: bool = false
  try:
    conflict(&&values, alias)
  except RuntimeError:
    caught = true
  assert caught
  alias.append(4)
  assert len(values) == 5
  tags: Tags[str] = Tags()
  tags.add("saved")
  for key in tags:
    assert key == "saved"
  assert "saved" in tags
  assert tags == {"saved"}
  tags |= {"other"}
  merged: set[str] = tags | {"third"}
  assert merged.contains("third")
  keys: set[str] = tags.copy()
  tags.clear()
  assert tags.is_empty()
  assert keys.contains("saved")
  caught = false
  try:
    failed: Fallible[str] = Fallible("owned")
  except RuntimeError:
    caught = true
  assert caught
