```
title: Compiled tests for stdlib.json
summary: Check JSON text, value lifetimes, and recoverable failures.
```

import json from stdlib
import JsonValue from stdlib.json

fn read_child() -> JsonValue:
  parsed: JsonValue = json.loads("{\"servers\":[{\"port\":8080,\"ready\":true}]}")
  return parsed.get<JsonValue>("servers").at(0)

fn test_json_nested_values() -> none:
  ```
  title: Navigate independent values after releasing their parent.
  ```
  child: JsonValue = read_child()
  assert child.kind() == "object"
  assert child.size() == 2
  assert child.get<i64>("port") == 8080
  assert child.get<bool>("ready")
  assert not json.loads("false").as_bool()
  assert json.loads("null").kind() == "null"
  assert json.loads("[]").size() == 0
  assert json.loads("{}").size() == 0
  doc: JsonValue = json.loads("{\"x\":0,\"\\u0078\":1,\"name\":\"é\\ud83d\\ude00\"}")
  assert doc.size() == 3
  assert doc.get<f64>("x") == 1.0
  assert doc.key_at(1).as_str() == "x"
  assert doc.at(0).as_i64() == 0
  assert doc.get<str>("name") == "é😀"

fn test_json_round_trip() -> none:
  ```
  title: Preserve numeric lexemes and encode Arx strings safely.
  ```
  encoded: str = "[ -1.2e+400, 9007199254740993, \"\\u0000\" ]"
  parsed: JsonValue = json.loads("\t" + encoded + "\r\n")
  assert json.dumps(parsed) == encoded
  assert json.dumps(parsed.at(0)) == "-1.2e+400"
  assert parsed.at(1).as_i64() == 9007199254740993
  assert json.dumps(parsed.at(2)) == "\"\\u0000\""
  assert json.loads("-7.5e-1").as_f64() == -0.75
  assert json.loads("1e-400").as_f64() == 0.0
  assert json.loads(json.quote("é\"\n\\")).as_str() == "é\"\n\\"

fn test_json_rejects_invalid_input() -> none:
  ```
  title: Reject malformed syntax, invalid escapes and excessive nesting.
  ```
  invalid: list[str] = ["", "{\"a\" 1}", "[1,]", "01", "1.", "1e+", "true false",
                        "[NaN]", "\"\\q\"", "\"\\u123\"", "\"\\ud800\"",
                        "\"\\ude00\"", "\"\n\""]
  for source in invalid:
    try:
      json.loads(source)
      assert false, "invalid JSON accepted"
    except ValueError as error:
      assert error.message == "invalid JSON"
  deep: str = "0"
  for i in range(256):
    deep = "[" + deep + "]"
  assert json.loads(deep).kind() == "array"
  try:
    json.loads("[" + deep + "]")
    assert false, "excessive JSON depth accepted"
  except ValueError as error:
    assert error.message == "JSON nesting exceeds 256 levels"

fn test_json_access_errors() -> none:
  ```
  title: Raise recoverable errors for invalid typed access.
  ```
  values: JsonValue = json.loads("[9223372036854775808,1.2,\"\\u0000\"]")
  try:
    values.at(0).as_i64()
    assert false
  except OverflowError:
    assert values.at(0).kind() == "number"
  try:
    json.loads("1e400").as_f64()
    assert false
  except OverflowError as error:
    assert error.message == "float result exceeds the f64 range"
  try:
    values.at(1).as_i64()
    assert false
  except ValueError:
    assert values.at(1).kind() == "number"
  try:
    values.at(2).as_str()
    assert false
  except ValueError:
    assert values.at(2).kind() == "string"
  try:
    values.at(2).as_bool()
    assert false
  except TypeError as error:
    assert error.message == "expected a JSON boolean"
  try:
    values.at(-1)
    assert false
  except IndexError as error:
    assert error.message == "JSON position is out of range"
  try:
    json.loads("{}").get<i64>("missing")
    assert false
  except KeyError as error:
    assert error.message == "JSON object key not found"
  fields: JsonValue = json.loads(
    "{\"port\":\"8080\",\"large\":9223372036854775808}"
  )
  try:
    fields.get<i64>("port")
    assert false, "numeric string converted implicitly"
  except TypeError:
    assert fields.get<str>("port") == "8080"
  try:
    fields.get<i64>("large")
    assert false, "integer overflow accepted"
  except OverflowError:
    assert fields.get("large").kind() == "number"
