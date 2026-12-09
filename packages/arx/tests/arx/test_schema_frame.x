```
title: Typed heterogeneous frame construction, selection and atomic append
```

import (downgrade, upgrade) from stdlib.memory
import MySeries from tests.arx.support.owned_collections
import (MyDF, Record, project_reversed) from tests.arx.support.schema_frame

fn test_owned_frame() -> none:
  ids: list[i64] = [7]
  scores: list[f32] = [2.5]
  original: MySeries[i64] = MySeries<i64>(&ids)
  limited: MySeries[f32] = MySeries<f32>(&scores)
  limited.set_limit(3)
  frame: MyDF[i64, f32] = MyDF("id", original, "score", limited)
  frame.append(second=3.5, first=8)
  frame.append(first=9, second=4.5)
  assert frame.nrows() == 3
  score: MySeries[f32] = frame.second("score")
  id: MySeries[i64] = frame.first("id")
  assert score.get(1) == 3.5
  assert id.get(2) == 9
  watcher: auto = downgrade(score)
  score.replace(&scores)
  assert frame.second("score").size() == 3
  score = frame.second("score")
  assert is_null(upgrade(watcher))
  reordered: MyDF[f32, i64] = project_reversed<i64, f32>(frame, "score", "id")
  assert reordered.first("score").get(2) == 4.5
  assert reordered.second("id").get(1) == 8
  sliced: MyDF[i64, f32] = frame[1:3]
  assert sliced.nrows() == 2
  assert sliced.second("score").get(0) == 3.5
  tail: MyDF[i64, f32] = frame[-2:]
  assert tail.nrows() == 2
  assert tail.second("score").get(1) == 4.5
  whole: MySeries[i64] = id[:]
  assert whole.get(2) == 9
  caught: bool = false
  try:
    frame[::2]
  except ValueError:
    caught = true
  assert caught
  caught = false
  try:
    frame.append(first=10, second=5.5)
  except ValueError:
    caught = true
  assert caught
  assert frame.nrows() == 3
  assert frame.first("id").size() == 3
  assert frame.second("score").size() == 3
  assert frame.first("id").get(2) == 9
  assert frame.second("score").get(2) == 4.5
  retained: MySeries[f32] = frame.second("score")[:1]
  assert retained.get(0) == 2.5
  ids.append(12)
  original.replace(&ids)
  assert frame.first("id").size() == 3

fn test_record_and_construction_failure() -> none:
  record: Record[[name: str, priority: i32]] = Record()
  record["name"] = "build"
  record.priority = 3
  assert record.name == "build"
  assert record["priority"] == 3
  ids: list[i64] = [1]
  scores: list[f32] = []
  left: MySeries[i64] = MySeries<i64>(&ids)
  right: MySeries[f32] = MySeries<f32>(&scores)
  caught: bool = false
  try:
    bad: MyDF[i64, f32] = MyDF("id", left, "score", right)
  except ValueError:
    caught = true
  assert caught
  assert left.get(0) == 1
  assert right.size() == 0


@<**FIELDS>
class Settings:
  **@{FIELDS}

  fn __init__(self, **fields: @{FIELDS}) -> none:
    for key in @{FIELDS}:
      self[key] = fields[key]


class Tracked:
  released: static var :: i32 = 0

  fn __del__(self) -> none:
    Tracked.released = Tracked.released + 1


fn partial_record() -> none:
  pending: Record[[left: Tracked, right: Tracked]] = Record()
  pending.left = Tracked()
  raise ValueError("partial record")


fn test_record_ownership() -> none:
  settings: Settings[retries: i32, strict: bool] = Settings(strict=true, retries=4)
  assert settings.retries == 4
  assert settings["strict"]
  Tracked.released = 0
  try:
    partial_record()
    assert false
  except ValueError:
    assert Tracked.released == 1

fn identity(rows: dataframe) -> dataframe:
  return rows


fn test_instance_schema() -> none:
  empty: dataframe = dataframe(schema={"id": i64, "score": f32})
  assert identity(empty).nrows() == 0
  assert identity(empty).ncols() == 2
  counts: dataframe = dataframe({count: [7]}, schema={"count": i32})
  assert identity(counts).ncols() == 1
  checked: auto = dataframe(identity(counts), schema={"count": i32})
  assert checked.count[0] == 7
  assert checked["count"][0] == 7
  caught: bool = false
  try:
    wrong: auto = dataframe(identity(empty), schema={"count": i32})
  except TypeError:
    caught = true
  assert caught

class Evaluation:
  order: static var :: i32 = 0


fn mark(value: i32) -> i32:
  Evaluation.order = Evaluation.order * 10 + value
  return value


fn test_column_evaluation_order() -> none:
  Evaluation.order = 0
  rows: dataframe = dataframe(
    {right: [mark(1)], left: [mark(2)]}, schema={"left": i32, "right": i32}
  )
  assert Evaluation.order == 12
  assert rows.left[0] == 2
  assert rows["right"][0] == 1
  Evaluation.order = 0
  nullable_rows: dataframe = dataframe(
    {right: [mark(1)], left: [mark(2)]},
    schema={"left": i32 | none, "right": i32}
  )
  assert Evaluation.order == 12
  assert nullable_rows.right[0] == 1
