```
title: Owned list expressions
summary: Exercise expression order, ownership, element copies, and length.
```

import (copy, copy as copy_list) from stdlib.memory
import stdlib.memory as memory

class Trace:
  ```
  title: Mutable evaluation order recorder
  ```
  value: public var :: i32 = 0

fn record(log: Trace, value: i32) -> i32:
  ```
  title: Record exactly one element evaluation
  ```
  log.value = log.value * 10 + value
  if value == 9:
    raise ValueError("failed element")
  return value

fn make(log: Trace) -> list[i32]:
  ```
  title: Return owned expression storage
  ```
  return [
    record(log, 1),
    record(log, 2) + 1,
    cast(4, i32),
  ]

fn count(values: &list[i32]) -> i64:
  ```
  title: Borrow a list through a call
  ```
  return len(values)

fn first_word(values: &list[str]) -> str:
  ```
  title: Return an independent copy of a list element
  ```
  return values[0]

fn first_iteration(values: &list[str]) -> str:
  ```
  title: Copy a string iteration value out of a borrowed list
  ```
  for word in values:
    return word
  return "empty"

fn test_owned_lists() -> none:
  ```
  title: Build, borrow, move, and replace owned lists
  ```
  log: Trace = Trace()
  values: list[i32] = make(log)
  assert log.value == 12
  assert values[1] == 3
  assert values[2] == 4
  more: list[i32] = [5, 6]
  assert count(&more) == 2
  values = [values[0] + 6]
  assert values[0] == 7
  values = []
  assert len(values) == 0
  wide: i64 = [1, 7693600637][1]
  assert wide == [7693600637, 1][0]
  narrow: i8 = [1, 2][0]
  assert narrow == 1

fn test_partial_construction() -> none:
  ```
  title: Stop at a failed element and preserve the assignment destination
  ```
  log: Trace = Trace()
  values: list[i32] = [7]
  caught: bool = false
  try:
    values = [record(log, 1), record(log, 9), record(log, 3)]
  except ValueError:
    caught = true
  assert caught
  assert log.value == 19
  assert values[0] == 7

fn test_owned_string_elements() -> none:
  ```
  title: Copy inserted and indexed strings across independent owner lifetimes
  ```
  source: str = "owned" + " word"
  values: list[str] = [source, "other"]
  source = "replacement" + "!"
  first: str = first_word(&values)
  values.append(first)
  values = []
  assert first == "owned word"
  words: list[str] = ["first", "second"]
  assert first_iteration(&words) == "first"
  values = ["stable"]
  retained: str = first_iteration(&values)
  values = []
  assert retained == "stable"

fn first_row(rows: &list[list[i32]]) -> list[i32]:
  ```
  title: Extract the first nonempty row from a borrowed list
  ```
  for row in rows:
    if len(row) == 0:
      continue
    return row
  return []

fn test_nested_list_values() -> none:
  ```
  title: Store and read independent nested list values
  ```
  seed: list[i32] = [4]
  rows: list[list[i32]] = [[], seed]
  seed.append(5)
  rows.append(seed)
  rows.append([])
  assert len(rows[0]) == 0
  assert len(rows[1]) == 1
  assert rows[2][1] == 5
  assert len(rows[3]) == 0
  selected: list[i32] = first_row(&rows)
  selected.append(8)
  assert rows[1][0] == 4 and len(rows[1]) == 1
  snapshot: list[list[i32]] = copy(rows)
  rows = []
  assert selected[1] == 8
  assert snapshot[2][1] == 5
  words: list[list[list[str]]] = [[["hello" + "!"]], []]
  saved: list[str] = words[0][0]
  words = []
  assert saved[0] == "hello!"
  narrow: i8 = [[3]][0][0]
  assert narrow == 3
  assert cast(2, i64) == len([[1], [2]])

fn test_nested_list_cleanup() -> none:
  ```
  title: Release partial construction and preserve existing owners on failure
  ```
  rows: list[list[i32]] = [[7]]
  log: Trace = Trace()
  caught: bool = false
  try:
    rows = [[record(log, 1)], [record(log, 9)], [record(log, 3)]]
  except ValueError:
    caught = true
  assert caught and log.value == 19
  assert rows[0][0] == 7
  caught = false
  try:
    rows.append(rows[0])
    unused: i32 = rows[1][1]
    assert unused == 0
  except IndexError:
    caught = true
  assert caught
  assert rows[1][0] == 7

fn store_through_borrow(rows: &&list[list[i32]], log: Trace) -> none:
  ```
  title: Update an original row through an exclusive list parameter
  ```
  rows[record(log, 2) - 2][record(log, 3) - 3] = record(log, 1)

fn grow_and_select(values: &&list[i32]) -> i32:
  ```
  title: Grow a source list while choosing a replacement position
  ```
  for index in range(8):
    values.append(index)
  return 0

fn test_indexed_list_stores() -> none:
  ```
  title: Update scalars, strings, and whole rows in owned lists
  ```
  flat: list[i8] = [1, 2]
  first: &&i8 = &&flat[0]
  flat[1] = 127
  assert first == 1 and flat[1] == 127

  rows: list[list[i32]] = [[8], [7]]
  log: Trace = Trace()
  store_through_borrow(&&rows, log)
  assert log.value == 123 and rows[0][0] == 1
  rows[0] = rows[1]
  rows[1][0] = 6
  assert rows[0][0] == 7

  source: list[i32] = [4]
  rows[grow_and_select(&&source)] = source
  assert len(source) == 9
  assert len(rows[0]) == 1 and rows[0][0] == 4

  words: list[list[str]] = [["original"], []]
  saved: str = words[0][0]
  words[0][0] = "re" + "placement"
  words[0][0] = words[0][0]
  assert saved == "original" and words[0][0] == "replacement"
  assert words[0][0][1] == "e"

  blocks: list[list[list[list[i32]]]] = [
    [[[1]]],
    [[[2, 3]], [[4], [5, 6, 7]]],
  ]
  column: i64 = 2
  blocks[1][1][1][column] = 40
  assert blocks[1][1][1][column] == 40
  assert blocks[1][0][0][1] == 3
  row: list[i32] = blocks[1][1][1]
  blocks[1][1][1] = [11]
  assert row[column] == 40 and blocks[1][1][1][0] == 11

fn add_through_borrow(values: &&list[list[list[i32]]], log: Trace) -> none:
  ```
  title: Add to an original element through an exclusive list parameter
  ```
  values[record(log, 1)][record(log, 0)][record(log, 2)] += record(log, 3)

fn test_indexed_list_add_assignment() -> none:
  ```
  title: Evaluate indices before the RHS and commit only on success
  ```
  values: list[list[list[i32]]] = [[[1]], [[4, 5, 7]]]
  log: Trace = Trace()
  add_through_borrow(&&values, log)
  assert log.value == 1023 and values[1][0][2] == 10

  try:
    values[record(log, 4)][record(log, 5)][0] += record(log, 6)
    assert false
  except IndexError:
    assert log.value == 10234
  try:
    values[1][0][2] += record(log, 9)
    assert false
  except ValueError:
    assert log.value == 102349
  assert values[1][0][2] == 10

  narrow: list[i8] = [127]
  try:
    narrow[0] += 1
    assert false
  except OverflowError:
    assert narrow[0] == 127

  floats: list[f64] = [1.25]
  floats[0] += floats[0]
  assert floats[0] == 2.5

fn traced_list(log: Trace, marker: i32, item: i32) -> list[i64]:
  ```
  title: Build a one-item list and record its evaluation
  ```
  log.value = log.value * 10 + marker
  return [item]

fn test_list_equality() -> none:
  ```
  title: Compare values, preserve scalar rules, and evaluate operands once
  ```
  left: list[i32] = [1, 2]
  right: list[i32] = [1, 2]
  assert left == right and not (left != right)
  assert left != [2, 1]
  assert left != [1]
  empty: list[i32] = []
  assert empty == [] and [] == empty
  assert left != empty

  wide_rows: list[list[i64]] = [[1, 2], []]
  assert [[1, 2], []] == wide_rows
  assert [1] == [[1], []][0]
  rows: list[list[list[str]]] = [[["hello"]], []]
  assert rows == [[["he" + "llo"]], []]
  assert rows != [[["world"]], []]
  flags: list[bool] = [true, false]
  assert flags == [true, false] and flags != [false, false]
  floats: list[f64] = [0.0, 1.25]
  assert floats == [-0.0, 1.25]
  invalid: f64 = 1.0
  invalid %= 0.0
  nan_values: list[f64] = [invalid]
  assert nan_values != nan_values and not (nan_values == nan_values)

  log: Trace = Trace()
  assert traced_list(log, 1, 4) == traced_list(log, 2, 4) != traced_list(log, 3, 5)
  assert log.value == 123
  assert not (traced_list(log, 4, 4) == traced_list(log, 5, 5) == traced_list(log, 6, 5))
  assert log.value == 12345
  log.value = 0
  assert [record(log, 1)] == traced_list(log, 2, 1) == [record(log, 1)]
  assert log.value == 121
  assert not ([record(log, 3)] == [record(log, 4)] == traced_list(log, 5, 4))
  assert log.value == 12134

fn test_indexed_list_store_failures() -> none:
  ```
  title: Keep the destination on failed evaluation or bounds checks
  ```
  rows: list[list[i32]] = [[7]]
  log: Trace = Trace()
  try:
    rows[record(log, 4)][record(log, 5)] = record(log, 1)
    assert false
  except IndexError:
    assert log.value == 14
  try:
    rows[0][record(log, 6)] = record(log, 2)
    assert false
  except IndexError:
    assert log.value == 1426
  try:
    rows[record(log, 3)][0] = record(log, 9)
    assert false
  except ValueError:
    assert log.value == 14269
  assert rows[0][0] == 7

  blocks: list[list[list[list[i32]]]] = [[[[8]]]]
  log.value = 0
  try:
    blocks[0][0][record(log, 2)][record(log, 3)] = record(log, 1)
    assert false
  except IndexError:
    assert log.value == 12
  assert blocks[0][0][0][0] == 8

  words: list[list[str]] = [["keep"]]
  try:
    words[1] = ["partial" + " row"]
    assert false
  except IndexError:
    assert words[0][0] == "keep"
  try:
    words[0][1] = "partial" + " value"
    assert false
  except IndexError:
    assert words[0][0] == "keep"

  try:
    words[0] = FallibleCopySource().words()
    assert false
  except ValueError:
    assert words[0][0] == "keep"

fn return_iterated_list() -> list[i32]:
  ```
  title: Return the iterated owner without losing its storage
  ```
  values: list[i32] = [7, 8]
  for value in values:
    return values
  return values

fn copy_words(words: &list[str]) -> list[str]:
  ```
  title: Return a new owner copied from a read-only list parameter
  ```
  return copy_list(words)

fn test_list_copy() -> none:
  ```
  title: Copy list storage and elements without consuming the source
  ```
  values: list[i32] = [10, 20]
  backup: list[i32] = []
  if true:
    first: auto = &values[0]
    backup = copy(values)
    assert first == 10
  if true:
    editor: auto = &&backup[0]
    editor = 11
  values.append(30)
  assert values[0] == 10
  assert backup[0] == 11
  assert len(backup) == 2
  backup = memory.copy(backup)
  assert backup[1] == 20

  empty: list[bool] = []
  flags: auto = copy(empty)
  flags.append(true)
  assert len(empty) == 0
  assert flags[0]

  log: Trace = Trace()
  assert copy(make(log))[1] == 3
  assert copy(["literal"])[0] == "literal"
  assert log.value == 12
  source: list[str] = ["", "copied" + " text"]
  words: auto = copy_words(&source)
  source = []
  assert words[0] == ""
  assert words[1] == "copied text"

class FallibleCopySource:
  ```
  title: Leave a fallible temporary in a copy operand
  ```

  fn words(self) -> list[str]:
    return ["new"]

  fn __del__(self) -> none:
    raise ValueError("copy operand cleanup")

fn test_list_copy_cleanup() -> none:
  ```
  title: Drop an unpublished copy if cleaning up its operand raises
  ```
  destination: list[str] = ["old"]
  try:
    destination = copy(FallibleCopySource().words())
    assert false
  except ValueError:
    assert destination[0] == "old"

fn test_iteration_owner_boundaries() -> none:
  ```
  title: Preserve append bounds and replace only independent or released owners
  ```
  values: list[i32] = [1, 2, 3]
  other: list[i32] = []
  total: i32 = 0
  for value in values:
    values.append(9)
    other = [value]
    total += other[0]
    for inner in [0]:
      values: list[i32] = [inner]
      values = [7]
      assert values[0] == 7
  assert total == 6
  assert len(values) == 6
  values = [total]
  for values in values:
    assert values == 6
  values = []
  for value in values:
    assert false
  for value in return_iterated_list():
    total += value
  assert total == 21
  values = [1]
  try:
    for value in values:
      raise ValueError("leave iteration")
  except ValueError:
    values = [2]
  assert values[0] == 2


fn grow(values: &&list[i32], fail: bool) -> none:
  ```
  title: Grow borrowed storage and optionally raise after growth
  ```
  before: i64 = count(&values)
  for index in range(0, 24):
    values.append(cast(index, i32))
  assert count(&values) == before + 24
  if fail:
    raise ValueError("after growth")

fn combined_length(left: &list[i32], right: &list[i32]) -> i64:
  ```
  title: Read independently through compatible shared borrows
  ```
  return len(left) + len(right)

fn length_difference(values: &list[i32], length: i64) -> i64:
  ```
  title: Compare the shared view's length with a scalar call argument
  ```
  return len(values) - length

fn test_call_scoped_list_borrows() -> none:
  ```
  title: Commit growth through a borrow and release the loan on return or raise
  ```
  values: list[i32] = [99]
  grow(fail=false, values=&&values)
  assert values[24] == 23
  assert combined_length(&values, &values) == 50
  difference: i64 = length_difference(
    &values,
    cast(
      len(values) - 1,
      i64
    )
  )
  assert difference == 1
  assert length_difference(length=len(values), values=&values) == 0

  try:
    grow(&&values, true)
    assert false
  except ValueError:
    assert count(&values) == 49
    assert values[48] == 23
  values.append(4)
  assert values[49] == 4


class ListReader:
  ```
  title: View lists through method overloads
  ```
  fn process(self, values: &list[i32]) -> i64:
    ```
    title: Read the length through a shared loan
    ```
    return len(values)

  fn process(self, values: &&list[i32]) -> i64:
    ```
    title: Append through an exclusive loan
    ```
    values.append(1)
    return len(values)

class ListEditor(ListReader):
  ```
  title: Override only the exclusive overload
  ```
  fn process(self, values: &&list[i32]) -> i64:
    ```
    title: Grow the caller list across a buffer reallocation
    ```
    grow(&&values, false)
    return len(values)

  fn size(values: &list[i32]) -> static :: i64:
    ```
    title: Accept a read-only borrow in a static method
    ```
    return len(values)

class ListInitializer:
  ```
  title: Borrow a list for construction
  ```
  fn __init__(self, values: &&list[i32], fail: bool) -> none:
    ```
    title: Grow the list even when construction raises
    ```
    values.append(42)
    if fail:
      raise ValueError("after append")

fn process_through_base(reader: ListReader, values: &&list[i32]) -> i64:
  ```
  title: Dispatch an exclusive method through its base type
  ```
  return reader.process(values=&&values)

fn test_method_list_borrows() -> none:
  ```
  title: Preserve access modes through overload selection and dispatch
  ```
  values: list[i32] = [7]
  editor: ListEditor = ListEditor()
  length: i64 = editor.process(
    &values,
  )
  assert length == 1
  assert process_through_base(editor, &&values) == 25
  assert ListEditor.size(&values,) == 25
  assert values[24] == 23

  try:
    failed: ListInitializer = ListInitializer(fail=true, values=&&values)
    assert false
  except ValueError:
    assert values[25] == 42
  built: ListInitializer = ListInitializer(
    &&values,
    false,
  )
  assert values[26] == 42

fn update_list_element(values: &&list[i32]) -> i32:
  ```
  title: Borrow a writable element through an exclusive list parameter
  ```
  first: &&i32 = &&values[0]
  second: &&i32 = &&values[1]
  first += 1
  ++second
  assert values[2] == 30
  return first + second

fn test_list_element_borrows() -> none:
  ```
  title: Check element addresses once and release loans on lexical exits
  ```
  values: list[i32] = [10, 20, 30]
  assert update_list_element(&&values) == 32
  assert values[0] == 11
  assert values[1] == 21

  index: i32 = 0
  scalar: i32 = 5
  item: auto = &&values[++index]
  assert index == 1
  index = 2
  item = 42
  assert index == 2
  item = &&values[0]
  item = &&values[0]
  assert values[1] == 42
  item = &&scalar
  values.append(4)
  values.append(5)
  item = &&values[4]
  assert item == 5
  item = &&scalar

  try:
    entry: auto = &&values[1]
    entry = &&values[99]
    assert false
  except IndexError:
    assert values[1] == 42
  values.append(6)

  backup: list[i32] = [8]
  item = &&values[1]
  try:
    item = &&backup[99]
    assert false
  except IndexError:
    assert item == 42
    item = 43
  finally:
    item = &&scalar
  assert values[1] == 43
  values.append(7)

  try:
    overflow: u64 = 18446744073709551615
    missing: auto = &values[overflow]
    assert false
  except IndexError:
    assert values[0] == 11

  flags: list[bool] = [false, true]
  if true:
    flag: const :: &&bool = &&flags[0]
    flag = true
    assert flags[1]
  assert flags[0]

  reader: &i32 = &values[0]
  same: auto = &values[0]
  assert reader == same
  assert values[0] == 11

fn bump_element(value: &&i32, amount: i32) -> i32:
  ```
  title: Write through a call-scoped exclusive scalar parameter
  ```
  value += amount
  return value

fn combine_elements(left: &i32, right: &i32) -> i32:
  ```
  title: Read two compatible shared loans of the same or disjoint places
  ```
  return left + right

fn exchange_elements(left: &&i32, right: &&i32) -> none:
  ```
  title: Forward one scalar loan and assign through another
  ```
  old: auto = left
  left = right
  right = old
  bump_element(&&right, 1)

class ElementEditor:
  ```
  title: Use scalar loans through constructors and virtual dispatch
  ```
  fn __init__(self, value: &&i32) -> none:
    ```
    title: Update the caller's element before returning
    ```
    ++value

  fn edit(self, flag: &&bool, value: &&i32) -> none:
    ```
    title: Mutate borrowed elements and propagate a checked exception
    ```
    flag = true
    ++value
    raise ValueError("after updating elements")

fn test_call_scoped_list_element_borrows() -> none:
  ```
  title: Bind projected arguments once and release loans on success or failure
  ```
  values: list[i32] = [10, 20, 30]
  index: i32 = -1
  assert bump_element(amount=30, value=&&values[++index]) == 40
  assert index == 0
  assert bump_element(&&values[0], values[2] - 30) == 40
  assert combine_elements(&values[0], &values[0]) == 80
  exchange_elements(&&values[0], &&values[1])
  assert values[0] == 20
  assert values[1] == 41

  try:
    bump_element(&&values[99], ++index)
    assert false
  except IndexError:
    assert index == 0
  values.append(4)

  editor: ElementEditor = ElementEditor(&&values[1])
  flags: list[bool] = [false]
  try:
    editor.edit(&&flags[0], &&values[1])
    assert false
  except ValueError:
    assert flags[0]
    assert values[1] == 43
  values = [1]
  assert bump_element(&&values[0], 1) == 2
