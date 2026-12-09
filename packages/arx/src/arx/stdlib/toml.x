```
title: TOML
summary: Read and write TOML 1.0 configuration using Arx text operations.
```

STRING: const :: i64 = 1
BOOLEAN: const :: i64 = 2
INTEGER: const :: i64 = 3
FLOAT: const :: i64 = 4
OFFSET_DATETIME: const :: i64 = 5
LOCAL_DATETIME: const :: i64 = 6
LOCAL_DATE: const :: i64 = 7
LOCAL_TIME: const :: i64 = 8
ARRAY: const :: i64 = 9
TABLE_ARRAY: const :: i64 = 10
TABLE: const :: i64 = 11
IMPLICIT_TABLE: const :: i64 = 12
DOTTED_TABLE: const :: i64 = 13
INLINE_TABLE: const :: i64 = 14

# The parser keeps its tree in lists. Each record holds a kind, sibling
# links, and a cached index key. Text stores the name and scalar per record.
NODE_WIDTH: const :: i64 = 6
FIRST: const :: i64 = 1
LAST: const :: i64 = 2
NEXT: const :: i64 = 3
PARENT: const :: i64 = 4
HASH: const :: i64 = 5
MAX_DEPTH: const :: i64 = 128


fn is_space(point: i64) -> private :: bool:
  return point == 32 or point == 9


fn is_break(point: i64) -> private :: bool:
  return point == 10 or point == 13


fn is_digit(point: i64) -> private :: bool:
  return point >= 48 and point <= 57


fn bare_key(point: i64) -> private :: bool:
  return is_digit(point) or point == 45 or point == 95 or (
    point >= 65 and point <= 90
  ) or (point >= 97 and point <= 122)


fn digit_value(point: i64) -> private :: i64:
  if is_digit(point):
    return point - 48
  if point >= 65 and point <= 70:
    return point - 55
  if point >= 97 and point <= 102:
    return point - 87
  return -1


fn joined(parts: &list[str], start: i64, stop: i64) -> private :: str:
  if start == stop:
    return ""
  if stop - start == 1:
    return parts[start]
  middle: i64 = start + (stop - start) / 2
  return joined(&parts, start, middle) + joined(&parts, middle, stop)


fn text_range(points: &list[i64], start: i64, stop: i64) -> private :: str:
  # Rebuild this span without scanning the previous UTF-8 text again.
  parts: list[str] = []
  for i in range(start, stop):
    parts.append(chr(points[i]))
  return joined(&parts, 0, len(parts))


fn decimal_text(value: i64) -> private :: str:
  digit: str = chr(48 + value % 10)
  if value < 10:
    return digit
  return decimal_text(value / 10) + digit


fn syntax_error(
  points: &list[i64],
  index: i64,
  message: str
) -> private :: none:
  line: i64 = 1
  column: i64 = 1
  for i in range(index):
    if points[i] == 10:
      line += 1
      column = 1
    else:
      column += 1
  raise ValueError(
    "TOML line " + decimal_text(line) + ", column " +
    decimal_text(column) + ": " + message
  )


fn source_points(source: str) -> private :: list[i64]:
  points: list[i64] = source.codepoints()
  for i in range(4):
    points.append(-1)
  return points


fn append_quoted(point: i64, parts: &&list[str]) -> private :: none:
  if point == 34:
    parts.append("\\\"")
  elif point == 92:
    parts.append("\\\\")
  elif point < 32 or point == 127:
    hex: str = "0123456789abcdef"
    parts.append("\\u00" + hex[point / 16] + hex[point % 16])
  else:
    parts.append(chr(point))


fn append_string_range(
  points: &list[i64],
  start: i64,
  stop: i64,
  parts: &&list[str],
  encoded: bool
) -> private :: none:
  for i in range(start, stop):
    point: i64 = points[i]
    if encoded:
      append_quoted(point, &&parts)
    else:
      parts.append(chr(point))


fn string_result(parts: &&list[str], encoded: bool) -> private :: str:
  if encoded:
    parts.append("\"")
  return joined(&parts, 0, len(parts))


fn quote(value: str) -> private :: str:
  parts: list[str] = ["\""]
  points: list[i64] = value.codepoints()
  append_string_range(&points, 0, len(points), &&parts, true)
  return string_result(&&parts, true)


fn table_kind(tag: i64) -> private :: bool:
  return tag >= TABLE and tag <= INLINE_TABLE


fn name_hash(parent: i64, name: str) -> private :: i64:
  hash: i64 = (parent + 2166136261) % 4294967291
  points: list[i64] = name.codepoints()
  for point in points:
    hash = ((hash ^ point) * 16777619) % 4294967291
  return hash


fn insert_index(
  index: &&list[i64],
  hash: i64,
  node: i64
) -> private :: none:
  size: i64 = len(index)
  slot: i64 = hash % size
  while index[slot] != 0:
    slot = (slot + 1) % size
  index[slot] = node


fn entry_named(
  nodes: &list[i64],
  texts: &list[str],
  index: &list[i64],
  parent: i64,
  name: str,
  hash: i64
) -> private :: i64:
  size: i64 = len(index)
  slot: i64 = hash % size
  while index[slot] != 0:
    node: i64 = index[slot]
    offset: i64 = node * NODE_WIDTH
    if nodes[offset + HASH] == hash and nodes[offset + PARENT] == parent:
      if texts[node * 2] == name:
        return node
    slot = (slot + 1) % size
  return 0


fn append_node(
  nodes: &&list[i64],
  texts: &&list[str],
  index: &&list[i64],
  parent: i64,
  name: str,
  tag: i64,
  hash: i64
) -> private :: i64:
  node: i64 = len(nodes) / NODE_WIDTH
  nodes.append(tag)
  nodes.append(0)
  nodes.append(0)
  nodes.append(0)
  nodes.append(parent)
  nodes.append(hash)
  texts.append(name)
  texts.append("")
  if node != 0:
    offset: i64 = parent * NODE_WIDTH
    tail: i64 = nodes[offset + LAST]
    if tail == 0:
      nodes[offset + FIRST] = node
    else:
      nodes[tail * NODE_WIDTH + NEXT] = node
    nodes[offset + LAST] = node
  if hash >= 0:
    size: i64 = len(index)
    if 2 * node >= size:
      while size <= 2 * node:
        size *= 2
      for i in range(len(index)):
        index[i] = 0
      while len(index) < size:
        index.append(0)
      # Keyed children belong to tables. Array elements have no named entry.
      for i in range(1, node + 1):
        cached_hash: i64 = nodes[i * NODE_WIDTH + HASH]
        if cached_hash >= 0:
          insert_index(&&index, cached_hash, i)
    else:
      insert_index(&&index, hash, node)
  return node


fn digits_end(
  points: &list[i64],
  start: i64,
  stop: i64,
  radix: i64
) -> private :: i64:
  pos: i64 = start
  while pos < stop:
    digit: i64 = digit_value(points[pos])
    if digit < 0 or digit >= radix:
      break
    pos += 1
    if pos < stop and points[pos] == 95:
      next_digit: i64 = digit_value(points[pos + 1])
      if pos + 1 == stop or next_digit < 0 or next_digit >= radix:
        break
      pos += 1
  return pos


fn number_kind(
  points: &list[i64],
  start: i64,
  stop: i64
) -> private :: i64:
  pos: i64 = start
  if points[pos] == 43 or points[pos] == 45:
    pos += 1
  if pos == stop:
    return 0
  if pos == start and stop - pos > 2 and points[pos] == 48:
    radix: i64 = 0
    if points[pos + 1] == 120:
      radix = 16
    elif points[pos + 1] == 111:
      radix = 8
    elif points[pos + 1] == 98:
      radix = 2
    if radix != 0:
      if digits_end(&points, pos + 2, stop, radix) == stop:
        return INTEGER
      return 0
  if not is_digit(points[pos]):
    return 0
  integer_end: i64 = digits_end(&points, pos, stop, 10)
  if points[pos] == 48 and integer_end > pos + 1:
    return 0
  if integer_end == stop:
    return INTEGER
  pos = integer_end
  if points[pos] == 46:
    pos += 1
    fraction_end: i64 = digits_end(&points, pos, stop, 10)
    if fraction_end == pos:
      return 0
    pos = fraction_end
  if pos < stop and (points[pos] == 101 or points[pos] == 69):
    pos += 1
    if points[pos] == 43 or points[pos] == 45:
      pos += 1
    exponent_end: i64 = digits_end(&points, pos, stop, 10)
    if exponent_end == pos:
      return 0
    pos = exponent_end
  if pos == stop:
    return FLOAT
  return 0


fn fixed_decimal(
  points: &list[i64],
  start: i64,
  width: i64
) -> private :: i64:
  result: i64 = 0
  for i in range(start, start + width):
    if not is_digit(points[i]):
      return -1
    result = result * 10 + points[i] - 48
  return result


fn valid_date(points: &list[i64], start: i64) -> private :: bool:
  year: i64 = fixed_decimal(&points, start, 4)
  month: i64 = fixed_decimal(&points, start + 5, 2)
  day: i64 = fixed_decimal(&points, start + 8, 2)
  if year < 0 or month < 1 or month > 12 or day < 1:
    return false
  max_day: i64 = 31
  if month == 2:
    max_day = 28
    if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
      max_day = 29
  elif month == 4 or month == 6 or month == 9 or month == 11:
    max_day = 30
  return day <= max_day


fn date_prefix(
  points: &list[i64],
  start: i64,
  stop: i64
) -> private :: bool:
  return stop - start >= 10 and points[start + 4] == 45 and (
    points[start + 7] == 45
  )


fn datetime_kind(
  points: &list[i64],
  start: i64,
  stop: i64
) -> private :: i64:
  time_start: i64 = start
  if date_prefix(&points, start, stop):
    if not valid_date(&points, start):
      return 0
    if stop == start + 10:
      return LOCAL_DATE
    separator: i64 = points[start + 10]
    if separator != 84 and separator != 116 and separator != 32:
      return 0
    time_start = start + 11
  if stop - time_start < 8:
    return 0
  if points[time_start + 2] != 58 or points[time_start + 5] != 58:
    return 0
  hour: i64 = fixed_decimal(&points, time_start, 2)
  minute: i64 = fixed_decimal(&points, time_start + 3, 2)
  second: i64 = fixed_decimal(&points, time_start + 6, 2)
  if (
    hour < 0 or hour > 23 or minute < 0 or minute > 59 or
    second < 0 or second > 59
  ):
    return 0
  pos: i64 = time_start + 8
  if pos < stop and points[pos] == 46:
    pos += 1
    fraction_start: i64 = pos
    while pos < stop and is_digit(points[pos]):
      pos += 1
    if fraction_start == pos:
      return 0
  if pos == stop:
    if time_start == start:
      return LOCAL_TIME
    return LOCAL_DATETIME
  if time_start == start:
    return 0
  point: i64 = points[pos]
  if (point == 90 or point == 122) and pos + 1 == stop:
    return OFFSET_DATETIME
  if (point == 43 or point == 45) and stop - pos == 6:
    offset_hour: i64 = fixed_decimal(&points, pos + 1, 2)
    offset_minute: i64 = fixed_decimal(&points, pos + 4, 2)
    if points[pos + 3] == 58 and (
      offset_hour >= 0 and offset_hour <= 23 and
      offset_minute >= 0 and offset_minute <= 59
    ):
      return OFFSET_DATETIME
  return 0


class TomlParser :: private:
  ```
  title: Cursor for one TOML document.
  ```
  position: i64

  fn __init__(self) -> none:
    self.position = 0

  fn take(self, points: &list[i64], expected: i64) -> private :: bool:
    if points[self.position] != expected:
      return false
    self.position += 1
    return true

  fn expect(
    self,
    points: &list[i64],
    expected: i64,
    message: str
  ) -> private :: none:
    if not self.take(&points, expected):
      syntax_error(&points, self.position, message)

  fn spaces(self, points: &list[i64]) -> private :: none:
    while is_space(points[self.position]):
      self.position += 1

  fn newline(self, points: &list[i64]) -> private :: none:
    if points[self.position] == 13:
      self.position += 1
    self.position += 1

  fn comment(self, points: &list[i64]) -> private :: none:
    if self.take(&points, 35):
      point: i64 = points[self.position]
      while point != -1 and not is_break(point):
        self.position += 1
        point = points[self.position]

  fn line_end(self, points: &list[i64]) -> private :: none:
    self.spaces(&points)
    self.comment(&points)
    if is_break(points[self.position]):
      self.newline(&points)
    elif points[self.position] != -1:
      syntax_error(&points, self.position, "expected end of line")

  fn array_space(self, points: &list[i64]) -> private :: none:
    self.spaces(&points)
    self.comment(&points)
    while is_break(points[self.position]):
      self.newline(&points)
      self.spaces(&points)
      self.comment(&points)

  fn unicode_escape(self, points: &list[i64], width: i64) -> private :: i64:
    start: i64 = self.position
    result: i64 = 0
    for i in range(width):
      digit: i64 = digit_value(points[self.position])
      if digit < 0:
        syntax_error(&points, self.position, "expected hexadecimal digit")
      result = result * 16 + digit
      self.position += 1
    if result > 1114111 or (
      result >= 55296 and result <= 57343
    ):
      syntax_error(&points, start, "escape must denote a Unicode scalar")
    return result

  fn escape(self, points: &list[i64]) -> private :: i64:
    point: i64 = points[self.position]
    self.position += 1
    if point == 34 or point == 92:
      return point
    if point == 98:
      return 8
    if point == 116:
      return 9
    if point == 110:
      return 10
    if point == 102:
      return 12
    if point == 114:
      return 13
    if point == 117:
      return self.unicode_escape(&points, 4)
    if point == 85:
      return self.unicode_escape(&points, 8)
    syntax_error(&points, self.position - 1, "invalid basic string escape")
    return 0

  fn string(
    self,
    points: &list[i64],
    allow_multiline: bool,
    encoded: bool
  ) -> str:
    delimiter: i64 = points[self.position]
    self.position += 1
    multiline: bool = (
      allow_multiline and points[self.position] == delimiter and
      points[self.position + 1] == delimiter
    )
    if multiline:
      self.position += 2
      if is_break(points[self.position]):
        self.newline(&points)

    parts: list[str] = []
    if encoded:
      parts.append("\"")
    start: i64 = self.position
    while true:
      point: i64 = points[self.position]
      if point == -1 or (not multiline and is_break(point)):
        syntax_error(&points, self.position, "unterminated string")
      if point == delimiter:
        if not multiline:
          append_string_range(&points, start, self.position, &&parts, encoded)
          self.position += 1
          return string_result(&&parts, encoded)
        end: i64 = self.position
        while points[self.position] == delimiter:
          self.position += 1
        run: i64 = self.position - end
        if run > 5:
          syntax_error(&points, end, "too many consecutive quotes")
        if run >= 3:
          append_string_range(&points, start, end + run - 3, &&parts, encoded)
          return string_result(&&parts, encoded)
      elif point == 92 and delimiter == 34:
        append_string_range(&points, start, self.position, &&parts, encoded)
        self.position += 1
        if multiline and (
          is_space(points[self.position]) or is_break(points[self.position])
        ):
          self.spaces(&points)
          if not is_break(points[self.position]):
            syntax_error(&points, self.position, "expected line continuation")
          while is_space(points[self.position]) or (
            is_break(points[self.position])
          ):
            self.position += 1
        else:
          escaped: i64 = self.escape(&points)
          if encoded:
            append_quoted(escaped, &&parts)
          elif escaped == 0:
            raise ValueError("NUL cannot be represented as Arx text")
          else:
            parts.append(chr(escaped))
        start = self.position
      elif point == 13:
        append_string_range(&points, start, self.position, &&parts, encoded)
        if encoded:
          append_quoted(10, &&parts)
        else:
          parts.append("\n")
        self.newline(&points)
        start = self.position
      else:
        self.position += 1
    return ""

  fn key(self, points: &list[i64]) -> private :: str:
    point: i64 = points[self.position]
    if point == 34 or point == 39:
      return self.string(&points, false, true)
    start: i64 = self.position
    while bare_key(points[self.position]):
      self.position += 1
    if start == self.position:
      syntax_error(&points, self.position, "expected a key")
    parts: list[str] = ["\""]
    append_string_range(&points, start, self.position, &&parts, true)
    return string_result(&&parts, true)

  fn path(self, points: &list[i64]) -> private :: list[str]:
    keys: list[str] = []
    self.spaces(&points)
    keys.append(self.key(&points))
    self.spaces(&points)
    while self.take(&points, 46):
      if len(keys) >= MAX_DEPTH:
        syntax_error(&points, self.position, "key has too many components")
      self.spaces(&points)
      keys.append(self.key(&points))
      self.spaces(&points)
    return keys

  fn scalar(
    self,
    points: &list[i64],
    nodes: &&list[i64],
    texts: &&list[str],
    node: i64
  ) -> private :: none:
    start: i64 = self.position
    while true:
      point: i64 = points[self.position]
      if point == 32 and self.position == start + 10 and (
        date_prefix(&points, start, self.position) and
        is_digit(points[self.position + 1])
      ):
        self.position += 1
        continue
      if (
        point == 44 or point == 93 or point == 125 or point == 35 or
        point == -1 or is_space(point) or is_break(point)
      ):
        break
      self.position += 1
    end: i64 = self.position
    if start == end:
      syntax_error(&points, start, "expected a value")
    tag: i64 = number_kind(&points, start, end)
    if tag == 0:
      tag = datetime_kind(&points, start, end)
    if tag == 0:
      text: str = text_range(&points, start, end)
      if text == "true" or text == "false":
        tag = BOOLEAN
      elif (
        text == "inf" or text == "+inf" or text == "-inf" or
        text == "nan" or text == "+nan" or text == "-nan"
      ):
        tag = FLOAT
      else:
        syntax_error(&points, start, "invalid scalar")
      texts[node * 2 + 1] = text
    else:
      parts: list[str] = []
      for i in range(start, end):
        point: i64 = points[i]
        if point == 32:
          parts.append("T")
        elif point != 95:
          parts.append(chr(point))
      texts[node * 2 + 1] = joined(&parts, 0, len(parts))
    nodes[node * NODE_WIDTH] = tag

  fn descend_table(
    self,
    points: &list[i64],
    nodes: &&list[i64],
    texts: &&list[str],
    index: &&list[i64],
    parent: i64,
    name: str,
    header: bool
  ) -> private :: i64:
    hash: i64 = name_hash(parent, name)
    entry: i64 = entry_named(&nodes, &texts, &index, parent, name, hash)
    if entry == 0:
      tag: i64 = DOTTED_TABLE
      if header:
        tag = IMPLICIT_TABLE
      return append_node(&&nodes, &&texts, &&index, parent, name, tag, hash)

    tag: i64 = nodes[entry * NODE_WIDTH]
    if header and tag == TABLE_ARRAY:
      return nodes[entry * NODE_WIDTH + LAST]
    if (
      tag == DOTTED_TABLE or tag == IMPLICIT_TABLE or (header and tag == TABLE)
    ):
      if not header and tag == IMPLICIT_TABLE:
        nodes[entry * NODE_WIDTH] = DOTTED_TABLE
      return entry
    syntax_error(&points, self.position, "key path crosses a defined value")
    return 0

  fn assignment(
    self,
    points: &list[i64],
    nodes: &&list[i64],
    texts: &&list[str],
    index: &&list[i64],
    table: i64,
    depth: i64
  ) -> private :: none:
    start: i64 = self.position
    keys: list[str] = self.path(&points)
    self.expect(&points, 61, "expected '=' after key")
    parent: i64 = table
    last: i64 = len(keys) - 1
    for i in range(last):
      parent = self.descend_table(
        &points, &&nodes, &&texts, &&index, parent, keys[i], false
      )
    name: str = keys[last]
    hash: i64 = name_hash(parent, name)
    if entry_named(&nodes, &texts, &index, parent, name, hash) != 0:
      syntax_error(&points, start, "duplicate key")
    self.spaces(&points)
    node: i64 = append_node(&&nodes, &&texts, &&index, parent, name, 0, hash)
    self.value(&points, &&nodes, &&texts, &&index, node, depth)

  fn header(
    self,
    points: &list[i64],
    nodes: &&list[i64],
    texts: &&list[str],
    index: &&list[i64]
  ) -> private :: i64:
    start: i64 = self.position - 1
    array: bool = self.take(&points, 91)
    keys: list[str] = self.path(&points)
    self.expect(&points, 93, "expected ']' after table name")
    if array:
      self.expect(&points, 93, "expected ']]' after array-of-tables name")
    parent: i64 = 0
    last: i64 = len(keys) - 1
    for i in range(last):
      parent = self.descend_table(
        &points, &&nodes, &&texts, &&index, parent, keys[i], true
      )
    name: str = keys[last]
    hash: i64 = name_hash(parent, name)
    entry: i64 = entry_named(&nodes, &texts, &index, parent, name, hash)
    if array:
      if entry == 0:
        entry = append_node(
          &&nodes, &&texts, &&index, parent, name, TABLE_ARRAY, hash
        )
      elif nodes[entry * NODE_WIDTH] != TABLE_ARRAY:
        syntax_error(&points, start, "array of tables conflicts with a value")
      return append_node(&&nodes, &&texts, &&index, entry, "", TABLE, -1)
    if entry == 0:
      return append_node(&&nodes, &&texts, &&index, parent, name, TABLE, hash)
    if nodes[entry * NODE_WIDTH] != IMPLICIT_TABLE:
      syntax_error(&points, start, "table is already defined")
    nodes[entry * NODE_WIDTH] = TABLE
    return entry

  fn value(
    self,
    points: &list[i64],
    nodes: &&list[i64],
    texts: &&list[str],
    index: &&list[i64],
    node: i64,
    depth: i64
  ) -> private :: none:
    if depth >= MAX_DEPTH:
      syntax_error(&points, self.position, "nesting exceeds 128 levels")
    point: i64 = points[self.position]
    if point == 34 or point == 39:
      nodes[node * NODE_WIDTH] = STRING
      texts[node * 2 + 1] = self.string(&points, true, true)
    elif self.take(&points, 91):
      nodes[node * NODE_WIDTH] = ARRAY
      self.array_space(&points)
      while not self.take(&points, 93):
        child: i64 = append_node(&&nodes, &&texts, &&index, node, "", 0, -1)
        self.value(&points, &&nodes, &&texts, &&index, child, depth + 1)
        self.array_space(&points)
        if self.take(&points, 93):
          break
        self.expect(&points, 44, "expected ',' or ']'")
        self.array_space(&points)
    elif self.take(&points, 123):
      nodes[node * NODE_WIDTH] = INLINE_TABLE
      self.spaces(&points)
      if not self.take(&points, 125):
        while true:
          self.assignment(&points, &&nodes, &&texts, &&index, node, depth + 1)
          self.spaces(&points)
          if self.take(&points, 125):
            break
          self.expect(&points, 44, "expected ',' or '}'")
          self.spaces(&points)
    else:
      self.scalar(&points, &&nodes, &&texts, node)

  fn document(
    self,
    points: &list[i64],
    nodes: &&list[i64],
    texts: &&list[str],
    index: &&list[i64]
  ) -> none:
    current: i64 = 0
    append_node(&&nodes, &&texts, &&index, 0, "", TABLE, -1)
    while points[self.position] != -1:
      self.spaces(&points)
      point: i64 = points[self.position]
      if self.take(&points, 91):
        current = self.header(&points, &&nodes, &&texts, &&index)
      elif point != -1 and point != 35 and not is_break(point):
        self.assignment(&points, &&nodes, &&texts, &&index, current, 0)
      self.line_end(&points)


fn encode(
  nodes: &list[i64],
  texts: &list[str],
  parts: &&list[str],
  node: i64,
  depth: i64
) -> private :: none:
  if depth > MAX_DEPTH:
    raise ValueError("TOML nesting exceeds 128 levels")
  offset: i64 = node * NODE_WIDTH
  tag: i64 = nodes[offset]
  if tag == ARRAY or tag == TABLE_ARRAY or table_kind(tag):
    table: bool = table_kind(tag)
    if table:
      parts.append("{")
    else:
      parts.append("[")
    child: i64 = nodes[offset + FIRST]
    while child != 0:
      if table:
        parts.append(texts[child * 2])
        parts.append(" = ")
      encode(&nodes, &texts, &&parts, child, depth + 1)
      child = nodes[child * NODE_WIDTH + NEXT]
      if child != 0:
        parts.append(", ")
    if table:
      parts.append("}")
    else:
      parts.append("]")
  else:
    parts.append(texts[node * 2 + 1])


fn string_end(points: &list[i64], start: i64) -> private :: i64:
  cursor: i64 = start + 1
  while points[cursor] != 34:
    if points[cursor] == 92:
      cursor += 1
    cursor += 1
  return cursor + 1


fn value_end(points: &list[i64], start: i64) -> private :: i64:
  # Only normalized inline TOML reaches this scanner.
  cursor: i64 = start
  depth: i64 = 0
  while points[cursor] != -1:
    point: i64 = points[cursor]
    if point == 34:
      cursor = string_end(&points, cursor)
      continue
    if point == 91 or point == 123:
      depth += 1
    elif point == 93 or point == 125:
      if depth == 0:
        break
      depth -= 1
    elif point == 44 and depth == 0:
      break
    cursor += 1
  return cursor


fn value_kind(source: str) -> private :: i64:
  first: str = source[0]
  if first == "{":
    return TABLE
  if first == "[":
    return ARRAY
  if first == "\"":
    return STRING
  if source == "true" or source == "false":
    return BOOLEAN
  points: list[i64] = source_points(source)
  stop: i64 = len(points) - 4
  tag: i64 = number_kind(&points, 0, stop)
  if tag != 0:
    return tag
  tag = datetime_kind(&points, 0, stop)
  if tag != 0:
    return tag
  return FLOAT


fn matches_key(
  points: &list[i64],
  start: i64,
  stop: i64,
  key: &list[i64]
) -> private :: bool:
  if stop - start != len(key):
    return false
  for i in range(stop - start):
    if points[start + i] != key[i]:
      return false
  return true


fn integer_radix(text: str) -> private :: i64:
  if len(text) > 2:
    prefix: str = text[0:2]
    if prefix == "0x":
      return 16
    if prefix == "0o":
      return 8
    if prefix == "0b":
      return 2
  return 10


class TomlValue:
  ```
  title: An immutable TOML value.
  summary: Obtain values with loads or load. A selected value owns its text
    and can outlive the parent document. Tables preserve source key order.
  ```
  raw: private :: str
  tag: private :: i64

  fn __init__(self, raw: str, tag: i64) -> private :: none:
    self.raw = raw
    self.tag = tag

  fn parse(source: str) -> static :: TomlValue:
    ```
    title: Parse a TOML 1.0 document.
    summary: Malformed syntax and duplicate definitions raise ValueError.
    ```
    points: list[i64] = source_points(source)
    for i in range(len(points) - 4):
      point: i64 = points[i]
      if point == 13 and points[i + 1] != 10:
        syntax_error(&points, i, "expected LF after carriage return")
      if point == 127 or (point < 32 and not (
        point == 9 or is_break(point)
      )):
        syntax_error(&points, i, "invalid control character")
    nodes: list[i64] = []
    texts: list[str] = []
    index: list[i64] = [0, 0, 0, 0, 0, 0, 0, 0]
    parser: TomlParser = TomlParser()
    parser.document(&points, &&nodes, &&texts, &&index)
    parts: list[str] = []
    encode(&nodes, &texts, &&parts, 0, 0)
    return TomlValue(joined(&parts, 0, len(parts)), TABLE)

  fn kind(self) -> str:
    ```
    title: Return the TOML kind of this value.
    summary: Possible kinds are table, array, string, bool, integer, float,
      offset_datetime, local_datetime, local_date, and local_time.
    ```
    if self.tag == STRING:
      return "string"
    if self.tag == BOOLEAN:
      return "bool"
    if self.tag == INTEGER:
      return "integer"
    if self.tag == FLOAT:
      return "float"
    if self.tag == OFFSET_DATETIME:
      return "offset_datetime"
    if self.tag == LOCAL_DATETIME:
      return "local_datetime"
    if self.tag == LOCAL_DATE:
      return "local_date"
    if self.tag == LOCAL_TIME:
      return "local_time"
    if self.tag == ARRAY:
      return "array"
    return "table"

  fn as_bool(self) -> bool:
    ```
    title: Read a boolean.
    summary: Other kinds raise TypeError.
    ```
    if self.tag != BOOLEAN:
      raise TypeError("expected a TOML boolean")
    return self.raw == "true"

  fn as_i64(self) -> i64:
    ```
    title: Read an integer as i64.
    summary: Other kinds raise TypeError. Overflow raises OverflowError.
    ```
    if self.tag != INTEGER:
      raise TypeError("expected a TOML integer")
    text: str = self.raw
    radix: i64 = integer_radix(text)
    if radix != 10:
      return int(text[2:len(text)], radix)
    return int(text)

  fn as_f64(self) -> f64:
    ```
    title: Read a number as f64.
    summary: Nondecimal integers first convert to i64. Other kinds raise
      TypeError. Finite numbers out of range raise OverflowError.
    ```
    if self.tag != INTEGER and self.tag != FLOAT:
      raise TypeError("expected a TOML number")
    text: str = self.raw
    if self.tag == INTEGER and integer_radix(text) != 10:
      return cast(self.as_i64(), f64)
    zero: f64 = 0.0
    if text == "inf" or text == "+inf":
      return 1.0 / zero
    if text == "-inf":
      return (0.0 - 1.0) / zero
    if text == "nan" or text == "+nan":
      return zero / zero
    if text == "-nan":
      return 0.0 - (zero / zero)
    return float(text)

  fn as_str(self) -> str:
    ```
    title: Read a string.
    summary: Other kinds raise TypeError. Escaped NUL raises ValueError.
    ```
    if self.tag != STRING:
      raise TypeError("expected a TOML string")
    points: list[i64] = source_points(self.raw)
    parser: TomlParser = TomlParser()
    return parser.string(&points, false, false)

  fn as_datetime_text(self) -> str:
    ```
    title: Read the ISO text of a TOML date, time, or date-time.
    summary: Preserve fractional precision and offsets. Other kinds raise
      TypeError.
    ```
    if self.tag < OFFSET_DATETIME or self.tag > LOCAL_TIME:
      raise TypeError("expected a TOML date or time")
    return self.raw

  fn size(self) -> i64:
    ```
    title: Count table keys or array elements.
    summary: Other kinds raise TypeError.
    ```
    if self.tag != TABLE and self.tag != ARRAY:
      raise TypeError("expected a TOML table or array")
    points: list[i64] = source_points(self.raw)
    cursor: i64 = 1
    count: i64 = 0
    while points[cursor] != 93 and points[cursor] != 125:
      if self.tag == TABLE:
        cursor = string_end(&points, cursor) + 3
      cursor = value_end(&points, cursor)
      count += 1
      if points[cursor] == 44:
        cursor += 2
    return count

  fn at(self, index: i64) -> TomlValue:
    ```
    title: Read an array item by zero-based index.
    summary: Other kinds raise TypeError. Invalid indices raise IndexError.
    ```
    if self.tag != ARRAY:
      raise TypeError("expected a TOML array")
    return self.select(index, "", false, false)

  fn key_at(self, index: i64) -> TomlValue:
    ```
    title: Read a table key by zero-based position.
    summary: Other kinds raise TypeError. Invalid indices raise IndexError.
    ```
    if self.tag != TABLE:
      raise TypeError("expected a TOML table")
    return self.select(index, "", false, true)

  fn get(self, key: str) -> TomlValue:
    ```
    title: Read the value associated with a string key.
    summary: Other kinds raise TypeError. A missing key raises KeyError.
    ```
    if self.tag != TABLE:
      raise TypeError("expected a TOML table")
    return self.select(0, quote(key), true, false)

  @<T: TomlValue>
  fn get(self, key: str) -> TomlValue:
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

  fn select(
    self,
    index: i64,
    key: str,
    by_key: bool,
    want_key: bool
  ) -> private :: TomlValue:
    if index < 0:
      raise IndexError("TOML position is out of range")
    text: str = self.raw
    points: list[i64] = source_points(text)
    key_points: list[i64] = []
    if by_key:
      key_points = key.codepoints()
    cursor: i64 = 1
    position: i64 = 0
    while points[cursor] != 93 and points[cursor] != 125:
      matches: bool = position == index
      if self.tag == TABLE:
        stop: i64 = string_end(&points, cursor)
        if want_key and matches:
          return TomlValue(text[cursor:stop], STRING)
        if by_key:
          matches = matches_key(&points, cursor, stop, &key_points)
        cursor = stop + 3
      stop: i64 = value_end(&points, cursor)
      if matches:
        value: str = text[cursor:stop]
        return TomlValue(value, value_kind(value))
      cursor = stop
      position += 1
      if points[cursor] == 44:
        cursor += 2
    if by_key:
      raise KeyError("TOML table key not found")
    raise IndexError("TOML position is out of range")

  fn encoded(self) -> str:
    ```
    title: Return the normalized TOML representation of this value.
    summary: A table's value is written using inline table syntax.
    ```
    return self.raw


fn loads(source: str) -> TomlValue:
  ```
  title: Parse a single TOML 1.0 document from text.
  summary: The result is a table. Syntax errors identify their line and column.
    The parser bounds nesting and rejects leap seconds.
  ```
  return TomlValue.parse(source)


fn load(source: file) -> TomlValue:
  ```
  title: Parse the remaining text of an open file.
  summary: The file interface normalizes newlines before parsing. The caller
    owns the file. A failure may leave it advanced.
  ```
  return loads(source.read())


fn dumps(value: TomlValue) -> str:
  ```
  title: Serialize a table as a TOML document.
  summary: Preserve types and table entry order. Nested tables use inline
    syntax. Comments, whitespace, and numeric separators are discarded.
    Other kinds raise TypeError.
  ```
  if value.kind() != "table":
    raise TypeError("expected a TOML table for serialization")
  points: list[i64] = source_points(value.encoded())
  parts: list[str] = []
  cursor: i64 = 1
  while points[cursor] != 125:
    start: i64 = string_end(&points, cursor) + 3
    stop: i64 = value_end(&points, start)
    parts.append(text_range(&points, cursor, stop))
    parts.append("\n")
    cursor = stop
    if points[cursor] == 44:
      cursor += 2
  return joined(&parts, 0, len(parts))


fn dump(value: TomlValue, target: file) -> none:
  ```
  title: Write a table to an open TOML text file.
  summary: The caller owns the file. A failed write may leave a prefix.
  ```
  target.write(dumps(value))
