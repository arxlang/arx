```
title: Native runtime sets
summary: Exercise set algebra, mutation, iteration, and ownership.
```

fn insert(values: &&set[i64], key: i64) -> none:
  ```
  title: Add a runtime key through an exclusive set borrow.
  ```
  values.add(key)

fn has(values: &set[i64], key: i64) -> bool:
  ```
  title: Test membership through a shared borrow.
  ```
  return key in values

fn allocated() -> set[i64]:
  ```
  title: Return an independently owned set.
  ```
  return {
    1, 2, 3, 1,
  }

fn test_set_algebra() -> none:
  ```
  title: Compare all set operations with known unordered results.
  ```
  left: set[i64] = allocated()
  right: set[i64] = set([2, 3, 4, 4])
  assert left == {3, 2, 1}
  assert left != right
  assert left.union(right) == {1, 2, 3, 4}
  assert left | right == {1, 2, 3, 4}
  assert left.intersection(right) == {2, 3}
  assert left & right == {2, 3}
  assert left.difference(right) == {1}
  assert left - right == {1}
  assert left.symmetric_difference(right) == {1, 4}
  assert left ^ right == {1, 4}
  assert left.issuperset({1})
  assert {1}.issubset({1, 2})
  assert left.isdisjoint({5})
  assert not left.isdisjoint(right)
  assert left <= left and left >= left
  assert left >= {1} and left > {1}
  assert {1} <= left and {} < left
  assert {1} < allocated()
  assert {1} < set<i64>({1, 2})
  assert {1} > set()
  assert {1} < {1, 2} < left <= {1, 2, 3, 4}
  assert 1 in {1, 2} < left
  assert {1} < {1, 3} <= {1, 2, 3}
  assert 1 in left < {1, 2, 3, 4}
  assert 5 not in left and not 4 in left
  assert len(left) == 3 and has(&left, 2)

fn test_set_updates() -> none:
  ```
  title: Update locally owned sets, including self operations.
  ```
  values: set[i64]
  empty: set[i64] = set()
  assert values.is_empty() and values == empty
  insert(&&values, 10)
  values |= {2, 4}
  values &= {10, 4, 6}
  values ^= {4, 7}
  values -= {7}
  assert values == {10}
  values.update({5})
  values.intersection_update({5, 10, 20})
  values.symmetric_difference_update({10, 20})
  values.difference_update({5})
  assert values == {20}
  values.update(values)
  values.intersection_update(values)
  assert values.pop() == 20 and values.is_empty()
  values |= {8}
  values ^= values
  assert len(values) == 0
  values |= {9}
  values.clear()
  values.add(11)
  assert values == {11}

fn test_set_iteration_and_strings() -> none:
  ```
  title: Preserve distinct string owners across iteration, copies, and removal.
  ```
  word: str = "ab" + "cd"
  words: set[str] = {word, "abcd", "other"}
  word = "changed"
  saved: set[str] = words.copy()
  exact_copy: set[str] = set(words)
  assert words == saved and words == exact_copy
  assert "abcd" in words
  total: i64 = 0
  for text in words:
    total += len(text)
  assert total == 9
  words.remove("other")
  words.discard("missing")
  popped: str = words.pop()
  words.clear()
  assert popped == "abcd"
  assert saved == {"other", "abcd"}

fn test_set_errors_and_growth() -> none:
  ```
  title: Grow the hash index, remove keys, and catch missing-key errors.
  ```
  values: set[i64] = set<i64>()
  for index in range(250):
    values.add(cast(index, i64) * 64)
  assert len(values) == 250
  for index in range(1, 250, 2):
    values.remove(cast(index, i64) * 64)
  assert len(values) == 125
  for index in range(250):
    assert (cast(index, i64) * 64 in values) == (index % 2 == 0)
  missing: bool = false
  try:
    values.remove(-1)
  except KeyError:
    missing = true
  assert missing and len(values) == 125
  values.clear()
  try:
    values.pop()
    assert false
  except LookupError:
    assert values.is_empty()
  flags: set[bool] = set([true, false, true])
  assert len(flags) == 2 and true in flags and false in flags
  flags.remove(true)
  assert flags.pop() == false and flags.is_empty()
