```
title: JSON
summary: Read, inspect and write JSON using Arx text operations.
```

fn codepoints(source: str) -> private :: list[i64]:
  points: list[i64] = source.codepoints()
  points.append(-1)
  return points

fn whitespace(points: &list[i64], cursor: &&i64) -> private :: none:
  while points[cursor] == 32 or points[cursor] == 9 or points[cursor] == 10 or points[cursor] == 13:
    cursor += 1

fn take(points: &list[i64], cursor: &&i64, expected: i64) -> private :: bool:
  if points[cursor] == expected:
    cursor += 1
    return true
  return false

fn expect(points: &list[i64], cursor: &&i64, expected: i64) -> private :: none:
  if not take(&points, &&cursor, expected):
    raise ValueError("invalid JSON")

fn digits(points: &list[i64], cursor: &&i64) -> private :: none:
  start: i64 = cursor
  while points[cursor] >= 48 and points[cursor] <= 57:
    cursor += 1
  if cursor == start:
    raise ValueError("invalid JSON")

fn number(points: &list[i64], cursor: &&i64) -> private :: none:
  take(&points, &&cursor, 45)
  if not take(&points, &&cursor, 48):
    digits(&points, &&cursor)
  if take(&points, &&cursor, 46):
    digits(&points, &&cursor)
  if take(&points, &&cursor, 69) or take(&points, &&cursor, 101):
    if not take(&points, &&cursor, 43):
      take(&points, &&cursor, 45)
    digits(&points, &&cursor)

fn literal(points: &list[i64], cursor: &&i64, expected: str) -> private :: none:
  i: i64 = 0
  size: i64 = len(expected)
  while i < size:
    expect(&points, &&cursor, ord(expected[i]))
    i += 1

fn hex_quad(points: &list[i64], cursor: &&i64) -> private :: i64:
  value: i64 = 0
  for i in range(4):
    ch: i64 = points[cursor]
    digit: i64 = 0
    if ch >= 48 and ch <= 57:
      digit = ch - 48
    elif ch >= 65 and ch <= 70:
      digit = ch - 55
    elif ch >= 97 and ch <= 102:
      digit = ch - 87
    else:
      raise ValueError("invalid JSON")
    value = value * 16 + digit
    cursor += 1
  return value

fn string_point(points: &list[i64], cursor: &&i64) -> private :: i64:
  ch: i64 = points[cursor]
  if ch < 32:
    raise ValueError("invalid JSON")
  cursor += 1
  if ch != 92:
    return ch
  escape: i64 = points[cursor]
  if escape < 0:
    raise ValueError("invalid JSON")
  cursor += 1
  if escape == 34 or escape == 92 or escape == 47:
    return escape
  if escape == 98:
    return 8
  if escape == 102:
    return 12
  if escape == 110:
    return 10
  if escape == 114:
    return 13
  if escape == 116:
    return 9
  if escape != 117:
    raise ValueError("invalid JSON")
  high: i64 = hex_quad(&points, &&cursor)
  if high < 55296 or high > 57343:
    return high
  if high > 56319:
    raise ValueError("invalid JSON")
  expect(&points, &&cursor, 92)
  expect(&points, &&cursor, 117)
  low: i64 = hex_quad(&points, &&cursor)
  if low < 56320 or low > 57343:
    raise ValueError("invalid JSON")
  return 65536 + (high - 55296) * 1024 + low - 56320

fn string(points: &list[i64], cursor: &&i64) -> private :: none:
  expect(&points, &&cursor, 34)
  while not take(&points, &&cursor, 34):
    string_point(&points, &&cursor)

fn match_key(points: &list[i64], cursor: &&i64, key: &list[i64]) -> private :: bool:
  expect(&points, &&cursor, 34)
  i: i64 = 0
  matches: bool = true
  while not take(&points, &&cursor, 34):
    ch: i64 = string_point(&points, &&cursor)
    if matches:
      matches = ch == key[i]
      i += 1
  return matches and key[i] == -1

fn value(points: &list[i64], cursor: &&i64, depth: i64, items: &&i64) -> private :: i32:
  ```
  title: Consume one value and report its kind and immediate member count.
  ```
  whitespace(&points, &&cursor)
  items = 0
  ch: i64 = points[cursor]
  if ch == 110:
    literal(&points, &&cursor, "null")
    return 0
  if ch == 102:
    literal(&points, &&cursor, "false")
    return 1
  if ch == 116:
    literal(&points, &&cursor, "true")
    return 2
  if ch == 34:
    string(&points, &&cursor)
    return 4
  if ch != 91 and ch != 123:
    number(&points, &&cursor)
    return 3
  if depth == 256:
    raise ValueError("JSON nesting exceeds 256 levels")
  cursor += 1
  closing: i64 = 93
  kind: i32 = 5
  if ch == 123:
    closing = 125
    kind = 6
  whitespace(&points, &&cursor)
  if take(&points, &&cursor, closing):
    return kind
  nested: i64 = 0
  while true:
    if kind == 6:
      string(&points, &&cursor)
      whitespace(&points, &&cursor)
      expect(&points, &&cursor, 58)
    value(&points, &&cursor, depth + 1, &&nested)
    items += 1
    whitespace(&points, &&cursor)
    if take(&points, &&cursor, closing):
      return kind
    expect(&points, &&cursor, 44)
    whitespace(&points, &&cursor)
  return kind

fn join_parts(parts: &list[str], start: i64, stop: i64) -> private :: str:
  ```
  title: Combine text fragments with balanced concatenation.
  ```
  size: i64 = stop - start
  if size == 0:
    return ""
  if size == 1:
    return parts[start]
  middle: i64 = start + size / 2
  return join_parts(&parts, start, middle) + join_parts(&parts, middle, stop)

class JsonValue:
  ```
  title: An immutable JSON value.
  summary: Obtain values with loads or load. A child can outlive its parent.
    Object lookup returns the last value for a duplicate key.
  ```
  raw: private :: str
  tag: private :: i32
  items: private :: i64

  fn __init__(self, source: str, tag: i32, items: i64) -> private :: none:
    self.raw = source
    self.tag = tag
    self.items = items

  fn parse(source: str) -> static :: JsonValue:
    ```
    title: Construct a validated JSON value.
    ```
    points: list[i64] = codepoints(source)
    cursor: i64 = 0
    whitespace(&points, &&cursor)
    start: i64 = cursor
    count: i64 = 0
    kind: i32 = value(&points, &&cursor, 0, &&count)
    stop: i64 = cursor
    whitespace(&points, &&cursor)
    if points[cursor] != -1:
      raise ValueError("invalid JSON")
    return JsonValue(source[start:stop], kind, count)

  fn kind(self) -> str:
    ```
    title: Return null, bool, number, string, array, or object.
    ```
    kind: i32 = self.tag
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
    kind: i32 = self.tag
    if kind != 1 and kind != 2:
      raise TypeError("expected a JSON boolean")
    return kind == 2

  fn as_i64(self) -> i64:
    ```
    title: Read a JSON integer representable as i64.
    summary: A different kind raises TypeError. Fractional or exponent
      notation raises ValueError and an out-of-range integer raises OverflowError.
    ```
    if self.tag != 3:
      raise TypeError("expected a JSON number")
    return int(self.encoded())

  fn as_f64(self) -> f64:
    ```
    title: Read a JSON number using native f64 rounding.
    summary: A different kind raises TypeError. A conversion to infinity
      raises OverflowError. Small magnitudes may round to zero.
    ```
    if self.tag != 3:
      raise TypeError("expected a JSON number")
    return float(self.encoded())

  fn as_str(self) -> str:
    ```
    title: Read a decoded JSON string.
    summary: A different kind raises TypeError. Embedded NUL raises ValueError
      because the Arx str type cannot hold it.
    ```
    if self.tag != 4:
      raise TypeError("expected a JSON string")
    source: str = self.raw
    points: list[i64] = codepoints(source)
    quote_end: i64 = len(points) - 2
    first_escape: i64 = 1
    while first_escape < quote_end and points[first_escape] != 92:
      first_escape += 1
    if first_escape == quote_end:
      return source[1:quote_end]
    pieces: list[str] = []
    if first_escape > 1:
      pieces.append(source[1:first_escape])
    cursor: i64 = first_escape
    while not take(&points, &&cursor, 34):
      point: i64 = string_point(&points, &&cursor)
      if point == 0:
        raise ValueError("JSON string contains NUL and cannot be returned as str")
      pieces.append(chr(point))
    return join_parts(&pieces, 0, len(pieces))

  fn size(self) -> i64:
    ```
    title: Count array elements or object members, including duplicate keys.
    summary: Raise TypeError for a scalar value.
    ```
    kind: i32 = self.tag
    if kind != 5 and kind != 6:
      raise TypeError("expected a JSON array or object")
    return self.items

  fn at(self, index: i64) -> JsonValue:
    ```
    title: Read an array element or object member value by zero-based position.
    summary: Object positions follow the source order. An invalid position
      raises IndexError. A scalar raises TypeError.
    ```
    kind: i32 = self.tag
    if kind != 5 and kind != 6:
      raise TypeError("expected a JSON array or object")
    if index < 0 or index >= self.items:
      raise IndexError("JSON position is out of range")
    return self.select(index, "", false, false)

  fn key_at(self, index: i64) -> JsonValue:
    ```
    title: Read the JSON string key of an object member by zero-based position.
    summary: An invalid position raises IndexError. A non-object raises TypeError.
    ```
    if self.tag != 6:
      raise TypeError("expected a JSON object")
    if index < 0 or index >= self.items:
      raise IndexError("JSON position is out of range")
    return self.select(index, "", false, true)

  fn get(self, key: str) -> JsonValue:
    ```
    title: Look up a JSON object member by decoded key.
    summary: Raise KeyError if the key is missing, or TypeError for a non-object.
    ```
    if self.tag != 6:
      raise TypeError("expected a JSON object")
    return self.select(0, key, true, false)

  @<T: JsonValue>
  fn get(self, key: str) -> JsonValue:
    ```
    title: Select a subtree and preserve its kind.
    ```
    return self.get(key)

  @<T: bool>
  fn get(self, key: str) -> @{T}:
    ```
    title: Select a boolean member.
    ```
    return self.get(key).as_bool()

  @<T: i64>
  fn get(self, key: str) -> @{T}:
    ```
    title: Select an integer member representable as i64.
    ```
    return self.get(key).as_i64()

  @<T: f64>
  fn get(self, key: str) -> @{T}:
    ```
    title: Select a numeric member as f64.
    ```
    return self.get(key).as_f64()

  @<T: str>
  fn get(self, key: str) -> @{T}:
    ```
    title: Select a string member.
    ```
    return self.get(key).as_str()

  fn select(self, position: i64, name: str, by_name: bool, want_key: bool) -> private :: JsonValue:
    source: str = self.raw
    points: list[i64] = codepoints(source)
    key: list[i64] = []
    if by_name:
      key = codepoints(name)
    cursor: i64 = 1
    index: i64 = 0
    selected_start: i64 = -1
    selected_stop: i64 = -1
    selected_kind: i32 = 0
    selected_count: i64 = 0
    count: i64 = 0
    limit: i64 = self.items
    object: bool = self.tag == 6
    while index < limit:
      whitespace(&points, &&cursor)
      key_start: i64 = cursor
      key_stop: i64 = cursor
      matches: bool = index == position
      if object:
        if by_name:
          matches = match_key(&points, &&cursor, &key)
        else:
          string(&points, &&cursor)
        key_stop = cursor
        whitespace(&points, &&cursor)
        expect(&points, &&cursor, 58)
        whitespace(&points, &&cursor)
      start: i64 = cursor
      kind: i32 = value(&points, &&cursor, 1, &&count)
      if matches:
        selected_start = start
        selected_stop = cursor
        selected_kind = kind
        selected_count = count
        if want_key:
          selected_start = key_start
          selected_stop = key_stop
          selected_kind = 4
          selected_count = 0
        if not by_name:
          break
      index += 1
      if index < limit:
        whitespace(&points, &&cursor)
        expect(&points, &&cursor, 44)
    if selected_start < 0:
      raise KeyError("JSON object key not found")
    return JsonValue(source[selected_start:selected_stop], selected_kind, selected_count)

  fn encoded(self) -> str:
    ```
    title: Return the encoded value with its original precision and spelling.
    ```
    return self.raw

fn loads(source: str) -> JsonValue:
  ```
  title: Parse exactly one JSON value from text.
  summary: Accept at most 256 levels of object or array nesting. Invalid JSON
    and unpaired Unicode surrogates raise ValueError.
  ```
  return JsonValue.parse(source)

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
  pieces: list[str] = ["\""]
  hex: str = "0123456789abcdef"
  size: i64 = len(value)
  i: i64 = 0
  while i < size:
    ch: str = value[i]
    point: i64 = ord(ch)
    if point == 34 or point == 92:
      pieces.append("\\" + ch)
    elif point < 32:
      high: i64 = point / 16
      low: i64 = point % 16
      pieces.append("\\u00" + hex[high] + hex[low])
    else:
      pieces.append(ch)
    i += 1
  pieces.append("\"")
  return join_parts(&pieces, 0, len(pieces))

fn dump(value: JsonValue, target: file) -> none:
  ```
  title: Write a parsed JSON value to an open text file.
  summary: The caller owns the stream. A failed write may leave a prefix.
  ```
  target.write(dumps(value))
