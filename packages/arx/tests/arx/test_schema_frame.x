```
title: Typed heterogeneous frame construction, selection and atomic append
```

import (downgrade, upgrade) from stdlib.memory
import MySeries from tests.arx.support.owned_collections
import (MyDF, Record) from tests.arx.support.schema_frame

fn test_owned_frame() -> none:
  ids: list[i64] = [7]
  scores: list[f32] = [2.5]
  columns: Record[[id: MySeries[i64], score: MySeries[f32]]] = Record()
  columns.id = MySeries<i64>(&ids)
  columns.score = MySeries<f32>(&scores)
  columns.score.set_limit(3)
  frame: MyDF[id: i64, score: f32] = MyDF(columns)
  frame.append(score=3.5, id=8)
  frame.append(id=9, score=4.5)
  assert frame.nrows() == 3
  score: MySeries[f32] = frame.score
  assert score.get(1) == 3.5
  id: MySeries[i64] = frame["id"]
  assert id.get(2) == 9
  watcher: auto = downgrade(score)
  score.replace(&scores)
  assert frame.score.size() == 3
  score = frame.score
  assert is_null(upgrade(watcher))
  subset: MyDF[score: f32] = frame[["score"]]
  assert subset.score.get(2) == 4.5
  reversed: MyDF[score: f32, id: i64] = frame[["score", "id"]]
  assert reversed.id.get(1) == 8
  sliced: MyDF[id: i64, score: f32] = frame[1:3]
  assert sliced.nrows() == 2
  assert sliced.score.get(0) == 3.5
  tail: MyDF[id: i64, score: f32] = frame[-2:]
  assert tail.nrows() == 2
  assert tail.score.get(1) == 4.5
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
    frame.append(id=10, score=5.5)
  except ValueError:
    caught = true
  assert caught
  assert frame.nrows() == 3
  assert frame.id.size() == 3
  assert frame.score.size() == 3
  assert frame.id.get(2) == 9
  assert frame.score.get(2) == 4.5
  retained: MySeries[f32] = frame.score[:1]
  assert retained.get(0) == 2.5
  ids.append(12)
  columns.id.replace(&ids)
  assert frame.id.size() == 3

fn empty_schema() -> Map[str, Type]:
  ids: list[i64] = []
  scores: list[f32] = []
  columns: Record[[id: MySeries[i64], score: MySeries[f32]]] = Record()
  columns.id = MySeries<i64>(&ids)
  columns.score = MySeries<f32>(&scores)
  frame: MyDF[id: i64, score: f32] = MyDF(columns)
  assert frame.nrows() == 0
  return frame.schema

fn test_record_and_construction_failure() -> none:
  record: Record[[name: str, priority: i32]] = Record()
  record["name"] = "build"
  record.priority = 3
  assert record.name == "build"
  assert record["priority"] == 3
  schema: Map[str, Type] = empty_schema()
  assert len(schema) == 2
  assert schema["id"] != schema["score"]
  ids: list[i64] = [1]
  scores: list[f32] = []
  columns: Record[[id: MySeries[i64], score: MySeries[f32]]] = Record()
  columns.id = MySeries<i64>(&ids)
  columns.score = MySeries<f32>(&scores)
  caught: bool = false
  try:
    bad: MyDF[id: i64, score: f32] = MyDF(columns)
  except ValueError:
    caught = true
  assert caught
  assert columns.id.get(0) == 1
  assert columns.score.size() == 0


@<**FIELDS>
class Settings:
  **FIELDS

  fn __init__(self, **fields: FIELDS) -> none:
    for key in FIELDS:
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
