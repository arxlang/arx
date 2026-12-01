```
title: JSON
summary: Read, inspect and write UTF-8 JSON without a native library dependency.
```

extern arx_json_new() -> private :: JsonHandle
extern arx_json_retain(handle: JsonHandle) -> private :: JsonHandle
extern arx_json_release(handle: JsonHandle) -> private :: none
extern arx_json_parse(handle: JsonHandle, source: str) -> private :: i32
extern arx_json_kind(handle: JsonHandle, index: i64) -> private :: i32
extern arx_json_size(handle: JsonHandle, index: i64) -> private :: i64
extern arx_json_at(handle: JsonHandle, index: i64, position: i64, key: bool) -> private :: i64
extern arx_json_get(handle: JsonHandle, index: i64, key: str) -> private :: i64
extern arx_json_f64(handle: JsonHandle, index: i64) -> private :: f64
extern arx_json_f64_status(value: f64) -> private :: i32
extern arx_json_encoded(handle: JsonHandle, index: i64) -> private :: str
extern arx_json_string(handle: JsonHandle, index: i64) -> private :: str
extern arx_json_quote(value: str) -> private :: str
extern arx_json_text_status(value: str) -> private :: i32
extern arx_json_string_has_nul(handle: JsonHandle, index: i64) -> private :: bool

fn check_status(status: i32) -> private :: none:
  if status == 0:
    return
  if status == 1:
    raise ValueError("invalid JSON")
  if status == 2:
    raise ValueError("JSON nesting exceeds 256 levels")
  if status == 4:
    raise OverflowError("JSON number is out of range for f64")
  raise RuntimeError("could not allocate JSON storage")

class JsonValue:
  ```
  title: An immutable JSON value.
  summary: Obtain values with loads or load. A child can outlive its parent.
    Object lookup returns the last value for a duplicate key.
  ```
  handle: private :: JsonHandle
  index: private :: i64

  fn __init__(self, handle: JsonHandle, index: i64) -> none:
    self.handle = handle
    self.index = index

  fn __del__(self) -> none:
    arx_json_release(self.handle)

  fn kind(self) -> str:
    ```
    title: Return null, bool, number, string, array, or object.
    ```
    kind: i32 = arx_json_kind(self.handle, self.index)
    if kind == 0:
      return "null"
    if kind == 1 or kind == 2:
      return "bool"
    if kind == 3:
      return "number"
    if kind == 4:
      return "string"
    if kind == 5:
      return "array"
    return "object"

  fn as_bool(self) -> bool:
    ```
    title: Read a JSON boolean.
    summary: Raise TypeError for any other kind.
    ```
    kind: i32 = arx_json_kind(self.handle, self.index)
    if kind != 1 and kind != 2:
      raise TypeError("expected a JSON boolean")
    return kind == 2

  fn as_i64(self) -> i64:
    ```
    title: Read a JSON integer representable as i64.
    summary: A different kind raises TypeError. Fractional or exponent
      notation raises ValueError and an out-of-range integer raises OverflowError.
    ```
    if arx_json_kind(self.handle, self.index) != 3:
      raise TypeError("expected a JSON number")
    return int(self.encoded())

  fn as_f64(self) -> f64:
    ```
    title: Read a JSON number using native f64 rounding.
    summary: A different kind raises TypeError. A conversion to infinity
      raises OverflowError. Small magnitudes may round to zero.
    ```
    if arx_json_kind(self.handle, self.index) != 3:
      raise TypeError("expected a JSON number")
    result: f64 = arx_json_f64(self.handle, self.index)
    check_status(arx_json_f64_status(result))
    return result

  fn as_str(self) -> str:
    ```
    title: Read a decoded JSON string.
    summary: A different kind raises TypeError. Embedded NUL raises ValueError
      because the Arx str type cannot hold it.
    ```
    if arx_json_kind(self.handle, self.index) != 4:
      raise TypeError("expected a JSON string")
    if arx_json_string_has_nul(self.handle, self.index):
      raise ValueError("JSON string contains NUL and cannot be returned as str")
    result: str = arx_json_string(self.handle, self.index)
    check_status(arx_json_text_status(result))
    return result

  fn size(self) -> i64:
    ```
    title: Count array elements or object members, including duplicate keys.
    summary: Raise TypeError for a scalar value.
    ```
    kind: i32 = arx_json_kind(self.handle, self.index)
    if kind != 5 and kind != 6:
      raise TypeError("expected a JSON array or object")
    return arx_json_size(self.handle, self.index)

  fn at(self, index: i64) -> JsonValue:
    ```
    title: Read an array element or object member value by zero-based position.
    summary: Object positions follow the source order. An invalid position
      raises IndexError. A scalar raises TypeError.
    ```
    kind: i32 = arx_json_kind(self.handle, self.index)
    if kind != 5 and kind != 6:
      raise TypeError("expected a JSON array or object")
    child: i64 = arx_json_at(self.handle, self.index, index, false)
    if child < 0:
      raise IndexError("JSON position is out of range")
    return JsonValue(arx_json_retain(self.handle), child)

  fn key_at(self, index: i64) -> JsonValue:
    ```
    title: Read the JSON string key of an object member by zero-based position.
    summary: An invalid position raises IndexError. A non-object raises TypeError.
    ```
    if arx_json_kind(self.handle, self.index) != 6:
      raise TypeError("expected a JSON object")
    child: i64 = arx_json_at(self.handle, self.index, index, true)
    if child < 0:
      raise IndexError("JSON position is out of range")
    return JsonValue(arx_json_retain(self.handle), child)

  fn get(self, key: str) -> JsonValue:
    ```
    title: Look up a JSON object member by decoded key.
    summary: Raise KeyError if the key is missing, or TypeError for a non-object.
    ```
    if arx_json_kind(self.handle, self.index) != 6:
      raise TypeError("expected a JSON object")
    child: i64 = arx_json_get(self.handle, self.index, key)
    if child < 0:
      raise KeyError("JSON object key not found")
    return JsonValue(arx_json_retain(self.handle), child)

  fn encoded(self) -> str:
    ```
    title: Return the encoded value with its original precision and spelling.
    ```
    result: str = arx_json_encoded(self.handle, self.index)
    check_status(arx_json_text_status(result))
    return result

fn loads(source: str) -> JsonValue:
  ```
  title: Parse exactly one JSON value from text.
  summary: Accept at most 256 levels of object or array nesting. Invalid JSON
    and unpaired Unicode surrogates raise ValueError.
  ```
  handle: JsonHandle = arx_json_new()
  result: JsonValue = JsonValue(handle, 0)
  check_status(arx_json_parse(handle, source))
  return result

fn load(source: file) -> JsonValue:
  ```
  title: Read and parse the remaining text of an open file.
  summary: The caller owns the stream. A failure may leave it advanced.
  ```
  return loads(source.read())

fn dumps(value: JsonValue) -> str:
  ```
  title: Serialize a parsed value.
  summary: Preserve number spellings, string escapes, member order, duplicate
    keys, and whitespace inside the selected value.
  ```
  return value.encoded()

fn quote(value: str) -> str:
  ```
  title: Encode one string as a JSON string literal.
  summary: Escape quotes, backslashes and controls when assembling JSON text.
  ```
  result: str = arx_json_quote(value)
  check_status(arx_json_text_status(result))
  return result

fn dump(value: JsonValue, target: file) -> none:
  ```
  title: Write a parsed JSON value to an open text file.
  summary: The caller owns the stream. A failed write may leave a prefix.
  ```
  target.write(dumps(value))
