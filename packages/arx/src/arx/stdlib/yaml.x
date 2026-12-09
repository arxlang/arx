```
title: YAML
summary: Read and write a single YAML 1.2 configuration document in Arx.
```

NULL: const :: i32 = 0
BOOLEAN: const :: i32 = 1
INTEGER: const :: i32 = 2
FLOAT: const :: i32 = 3
STRING: const :: i32 = 4
SEQUENCE: const :: i32 = 5
MAPPING: const :: i32 = 6
NONFINITE: const :: i32 = 7
MAX_DEPTH: const :: i64 = 128


fn horizontal(point: i64) -> private :: bool:
  return point == 32 or point == 9


fn line_break(point: i64) -> private :: bool:
  return point == 10 or point == 13


fn separation(point: i64) -> private :: bool:
  return point == -1 or horizontal(point) or line_break(point)


fn flow_delimiter(point: i64) -> private :: bool:
  return (
    point == 44 or point == 91 or point == 93 or point == 123 or point == 125
  )


fn decimal(point: i64) -> private :: bool:
  return point >= 48 and point <= 57


fn hex_digit(point: i64) -> private :: i64:
  if decimal(point):
    return point - 48
  if point >= 65 and point <= 70:
    return point - 55
  if point >= 97 and point <= 102:
    return point - 87
  return -1


fn yaml_true(value: str) -> private :: bool:
  return value == "true" or value == "True" or value == "TRUE"


fn scalar_kind(value: str) -> private :: i32:
  # YAML 1.2 core scalar resolution. Quoted and block scalars bypass it.
  if (
    value == "" or value == "~" or
    value == "null" or value == "Null" or value == "NULL"
  ):
    return NULL
  if (
    yaml_true(value) or
    value == "false" or value == "False" or value == "FALSE"
  ):
    return BOOLEAN
  points: list[i64] = value.codepoints()
  stop: i64 = len(points)
  points.append(-1)
  if stop > 2 and points[0] == 48 and (points[1] == 111 or points[1] == 120):
    radix: i64 = 16
    if points[1] == 111:
      radix = 8
    for i in range(2, stop):
      digit: i64 = hex_digit(points[i])
      if digit < 0 or digit >= radix:
        return STRING
    return INTEGER
  i: i64 = 0
  if points[i] == 43 or points[i] == 45:
    i += 1
  start: i64 = i
  while decimal(points[i]):
    i += 1
  has_digits: bool = i > start
  if has_digits and i == stop:
    return INTEGER
  if points[i] == 46:
    i += 1
    fraction: i64 = i
    while decimal(points[i]):
      i += 1
    has_digits = has_digits or i > fraction
  if has_digits and (points[i] == 69 or points[i] == 101):
    i += 1
    if points[i] == 43 or points[i] == 45:
      i += 1
    exponent: i64 = i
    while decimal(points[i]):
      i += 1
    if exponent == i:
      return STRING
  if has_digits and i == stop:
    return FLOAT
  if value == ".nan" or value == ".NaN" or value == ".NAN":
    return NONFINITE
  tail: str = value[start:stop]
  if tail == ".inf" or tail == ".Inf" or tail == ".INF":
    return NONFINITE
  return STRING


fn join_parts(parts: &list[str], start: i64, stop: i64) -> private :: str:
  size: i64 = stop - start
  if size == 0:
    return ""
  if size == 1:
    return parts[start]
  middle: i64 = start + size / 2
  return join_parts(&parts, start, middle) + join_parts(&parts, middle, stop)


fn unsigned_text(value: i64) -> private :: str:
  digit: str = chr(48 + value % 10)
  if value < 10:
    return digit
  return unsigned_text(value / 10) + digit


fn source_error(
  points: &list[i64],
  index: i64,
  message: str
) -> private :: none:
  line: i64 = 1
  column: i64 = 1
  previous: i64 = -1
  for i in range(index):
    point: i64 = points[i]
    if point == 13 or (point == 10 and previous != 13):
      line += 1
      column = 1
    elif point != 10 and (i != 0 or point != 65279):
      column += 1
    previous = point
  raise ValueError(
    "YAML line " + unsigned_text(line) + ", column " +
    unsigned_text(column) + ": " + message
  )


fn printable(point: i64) -> private :: bool:
  return horizontal(point) or line_break(point) or (
    point >= 32 and point <= 126
  ) or point == 133 or (
    point >= 160 and point <= 55295
  ) or (
    point >= 57344 and point <= 65533
  ) or point >= 65536


fn text_range(points: &list[i64], start: i64, stop: i64) -> private :: str:
  # Code-point offsets avoid rescanning a growing UTF-8 prefix for each token.
  parts: list[str] = []
  for i in range(start, stop):
    parts.append(chr(points[i]))
  return join_parts(&parts, 0, len(parts))


fn yaml_integer(text: str) -> private :: i64:
  if len(text) > 2:
    prefix: str = text[0:2]
    if prefix == "0x":
      return int(text[2:len(text)], 16)
    if prefix == "0o":
      return int(text[2:len(text)], 8)
  return int(text)


class YamlParser :: private:
  ```
  title: Cursor for block and flow YAML productions.
  ```
  position: i64
  line_start: i64

  fn __init__(self) -> none:
    self.position = 0
    self.line_start = 0

  fn scan_line(self, points: &list[i64]) -> private :: none:
    point: i64 = points[self.position]
    while point != -1 and not line_break(point):
      self.position += 1
      point = points[self.position]

  fn newline(self, points: &list[i64]) -> private :: none:
    if points[self.position] == 13 and points[self.position + 1] == 10:
      self.position += 1
    self.position += 1
    self.line_start = self.position

  fn spaces(self, points: &list[i64]) -> private :: none:
    while horizontal(points[self.position]):
      self.position += 1

  fn seek_line(self, points: &list[i64]) -> private :: none:
    # Enter at the start of a physical line and skip empty/comment lines.
    while true:
      while points[self.position] == 32:
        self.position += 1
      point: i64 = points[self.position]
      if point == 9:
        source_error(&points, self.position, "tab in indentation")
      if point == 35:
        self.scan_line(&points)
      if not line_break(points[self.position]):
        return
      self.newline(&points)

  fn finish_line(self, points: &list[i64]) -> private :: none:
    start: i64 = self.position
    self.spaces(&points)
    if points[self.position] == 35 and self.position > start:
      self.scan_line(&points)
    point: i64 = points[self.position]
    if line_break(point):
      self.newline(&points)
      self.seek_line(&points)
    elif point != -1:
      source_error(&points, self.position, "expected end of line")

  fn flow_space(self, points: &list[i64], indent: i64) -> private :: none:
    continued: bool = false
    while true:
      start: i64 = self.position
      if continued:
        while points[self.position] == 32:
          self.position += 1
      spaces: i64 = self.position - start
      self.spaces(&points)
      if points[self.position] == 35:
        if not continued and self.position == start:
          source_error(&points, start, "expected separation before comment")
        self.scan_line(&points)
      if not line_break(points[self.position]):
        if points[self.position] != -1 and continued:
          if spaces < indent:
            source_error(&points, self.position, "under-indented flow line")
          if self.marker(&points, 45) or self.marker(&points, 46):
            source_error(&points, self.position, "document marker inside flow")
        return
      self.newline(&points)
      continued = true

  fn marker(self, points: &list[i64], indicator: i64) -> private :: bool:
    pos: i64 = self.position
    if pos != self.line_start or points[pos] != indicator:
      return false
    return (
      points[pos + 1] == indicator and points[pos + 2] == indicator and
      separation(points[pos + 3])
    )

  fn entry(self, points: &list[i64]) -> private :: bool:
    pos: i64 = self.position
    return points[pos] == 45 and separation(points[pos + 1])

  fn block_colon(self, points: &list[i64]) -> private :: bool:
    pos: i64 = self.position
    point: i64 = points[pos]
    if point == 91 or point == 123 or point == 124 or point == 62:
      return false
    if point == 34 or point == 39:
      quote: i64 = point
      pos += 1
      while points[pos] != -1 and not line_break(points[pos]):
        point = points[pos]
        if quote == 34 and point == 92:
          if points[pos + 1] == -1 or line_break(points[pos + 1]):
            return false
          pos += 2
        elif point == quote:
          if quote == 39 and points[pos + 1] == 39:
            pos += 2
          else:
            pos += 1
            while horizontal(points[pos]):
              pos += 1
            return points[pos] == 58 and separation(points[pos + 1])
        else:
          pos += 1
      return false
    while not separation(points[pos]) or horizontal(points[pos]):
      point = points[pos]
      if point == 58 and separation(points[pos + 1]):
        return true
      if point == 35 and (pos == self.position or horizontal(points[pos - 1])):
        return false
      pos += 1
    return false

  fn expect(
    self,
    points: &list[i64],
    point: i64,
    message: str
  ) -> private :: none:
    if points[self.position] != point:
      source_error(&points, self.position, message)
    self.position += 1

  fn escape(self, points: &list[i64]) -> private :: i64:
    start: i64 = self.position
    point: i64 = points[self.position]
    self.position += 1
    if point == 34 or point == 47 or point == 92 or point == 32:
      return point
    if point == 97:
      return 7
    if point == 98:
      return 8
    if point == 116 or point == 9:
      return 9
    if point == 110:
      return 10
    if point == 118:
      return 11
    if point == 102:
      return 12
    if point == 114:
      return 13
    if point == 101:
      return 27
    if point == 78:
      return 133
    if point == 95:
      return 160
    if point == 76:
      return 8232
    if point == 80:
      return 8233
    width: i64 = 0
    if point == 120:
      width = 2
    elif point == 117:
      width = 4
    elif point == 85:
      width = 8
    else:
      source_error(&points, start, "unsupported or invalid escape")
    result: i64 = 0
    for i in range(width):
      digit: i64 = hex_digit(points[self.position])
      if digit < 0:
        source_error(&points, self.position, "expected hexadecimal digit")
      result = result * 16 + digit
      self.position += 1
    if (
      result == 0 or result > 1114111 or (result >= 55296 and result <= 57343)
    ):
      source_error(&points, start, "escape cannot be represented as Arx text")
    return result

  fn quoted(self, points: &list[i64]) -> str:
    quote: i64 = points[self.position]
    self.position += 1
    parts: list[str] = []
    start: i64 = self.position
    while true:
      point: i64 = points[self.position]
      if point == -1 or line_break(point):
        source_error(
          &points, self.position, "expected closing quote on this line"
        )
      if point == quote or (quote == 34 and point == 92):
        parts.append(text_range(&points, start, self.position))
        self.position += 1
        if quote == 39 and points[self.position] == 39:
          self.position += 1
          parts.append("'")
        elif point == quote:
          return join_parts(&parts, 0, len(parts))
        else:
          parts.append(chr(self.escape(&points)))
        start = self.position
      else:
        self.position += 1
    return ""

  fn plain(self, points: &list[i64], flow: bool) -> private :: str:
    start: i64 = self.position
    point: i64 = points[start]
    if point == 33 or point == 38 or point == 42 or point == 37:
      source_error(
        &points, start, "tags, anchors, aliases and directives are unsupported"
      )
    if (
      point == 64 or point == 96 or point == 93 or point == 125 or
      point == 44 or point == 124 or point == 62
    ):
      source_error(&points, start, "invalid plain scalar")
    next_point: i64 = points[start + 1]
    if (
      (point == 45 or point == 58 or point == 63) and
      (separation(next_point) or (flow and flow_delimiter(next_point)))
    ):
      source_error(&points, start, "expected a scalar")
    end: i64 = start
    while true:
      point = points[self.position]
      if point == -1 or line_break(point) or (flow and flow_delimiter(point)):
        break
      if point == 35 and (
        self.position == start or horizontal(points[self.position - 1])
      ):
        break
      if point == 58:
        next_point = points[self.position + 1]
        if separation(next_point) or (flow and flow_delimiter(next_point)):
          break
      self.position += 1
      if not horizontal(point):
        end = self.position
    self.position = end
    if end == start:
      source_error(&points, start, "expected a scalar")
    return text_range(&points, start, end)

  fn key(
    self,
    points: &list[i64],
    flow: bool,
    keys: &&set[str]
  ) -> private :: str:
    start: i64 = self.position
    point: i64 = points[start]
    text: str = ""
    if point == 34 or point == 39:
      text = self.quoted(&points)
    else:
      text = self.plain(&points, flow)
      if scalar_kind(text) != STRING:
        source_error(&points, start, "mapping key must be a string")
    if text in keys:
      source_error(&points, start, "duplicate mapping key")
    keys.add(text)
    self.spaces(&points)
    self.expect(&points, 58, "expected ':' after mapping key")
    return text

  fn scalar(
    self,
    points: &list[i64],
    parts: &&list[str],
    flow: bool
  ) -> private :: i32:
    start: i64 = self.position
    point: i64 = points[start]
    if point == 34 or point == 39:
      parts.append(quote(self.quoted(&points)))
      return STRING
    text: str = self.plain(&points, flow)
    tag: i32 = scalar_kind(text)
    if tag == NONFINITE:
      source_error(&points, start, "nonfinite numbers are unsupported")
    if tag == STRING:
      parts.append(quote(text))
    elif tag == NULL:
      parts.append("null")
    elif tag == BOOLEAN:
      if yaml_true(text):
        parts.append("true")
      else:
        parts.append("false")
    else:
      # Preserve numeric lexemes even when a typed conversion would overflow.
      parts.append(text)
    return tag

  fn flow(
    self,
    points: &list[i64],
    parts: &&list[str],
    depth: i64,
    indent: i64
  ) -> private :: i32:
    if depth >= MAX_DEPTH:
      source_error(&points, self.position, "nesting exceeds 128 levels")
    point: i64 = points[self.position]
    if point != 91 and point != 123:
      return self.scalar(&points, &&parts, true)
    tag: i32 = SEQUENCE
    closing: i64 = 93
    if point == 123:
      tag = MAPPING
      closing = 125
    parts.append(chr(point))
    self.position += 1
    self.flow_space(&points, indent)
    keys: set[str] = set()
    while points[self.position] != closing:
      if tag == MAPPING:
        parts.append(quote(self.key(&points, true, &&keys)))
        parts.append(": ")
        self.flow_space(&points, indent)
      point = points[self.position]
      if tag == MAPPING and (point == 44 or point == closing):
        parts.append("null")
      else:
        self.flow(&points, &&parts, depth + 1, indent)
      self.flow_space(&points, indent)
      if points[self.position] == closing:
        break
      self.expect(&points, 44, "expected ',' or end of flow collection")
      self.flow_space(&points, indent)
      if points[self.position] != closing:
        parts.append(", ")
    parts.append(chr(closing))
    self.position += 1
    return tag

  fn block_scalar(
    self,
    points: &list[i64],
    parent_indent: i64
  ) -> private :: str:
    folded: bool = points[self.position] == 62
    self.position += 1
    chomp: i64 = 0
    indent: i64 = -1
    for i in range(2):
      point: i64 = points[self.position]
      if chomp == 0 and (point == 43 or point == 45):
        chomp = point
        self.position += 1
      elif indent == -1 and point >= 49 and point <= 57:
        indent = parent_indent + point - 48
        self.position += 1
    start: i64 = self.position
    self.spaces(&points)
    if points[self.position] == 35 and self.position > start:
      self.scan_line(&points)
    if points[self.position] == -1:
      return ""
    if not line_break(points[self.position]):
      source_error(&points, self.position, "invalid block scalar header")
    self.newline(&points)

    parts: list[str] = []
    breaks: i64 = 0
    leading_spaces: i64 = 0
    has_text: bool = false
    previous_more: bool = false
    while points[self.position] != -1:
      start = self.position
      while points[self.position] == 32:
        self.position += 1
      point: i64 = points[self.position]
      spaces: i64 = self.position - start
      blank: bool = point == -1 or line_break(point)
      if blank and (indent == -1 or spaces <= indent):
        if spaces > leading_spaces:
          leading_spaces = spaces
      else:
        if indent == -1 and spaces > parent_indent:
          indent = spaces
          if leading_spaces > indent:
            source_error(&points, start, "over-indented leading blank line")
        if indent == -1 or spaces < indent:
          self.position = start
          break
        more: bool = spaces > indent or point == 9
        if folded and has_text and not previous_more and not more:
          if breaks == 1:
            parts.append(" ")
          else:
            for i in range(breaks - 1):
              parts.append("\n")
        else:
          for i in range(breaks):
            parts.append("\n")
        self.scan_line(&points)
        parts.append(text_range(&points, start + indent, self.position))
        breaks = 0
        has_text = true
        previous_more = more
      if line_break(points[self.position]):
        self.newline(&points)
        breaks += 1
    if chomp == 43:
      for i in range(breaks):
        parts.append("\n")
    elif chomp != 45 and has_text and breaks > 0:
      parts.append("\n")
    self.seek_line(&points)
    return join_parts(&parts, 0, len(parts))

  fn block_value(
    self,
    points: &list[i64],
    parts: &&list[str],
    indent: i64,
    depth: i64,
    map_value: bool
  ) -> private :: none:
    start: i64 = self.position
    self.spaces(&points)
    point: i64 = points[self.position]
    if point == 35 and self.position == start:
      source_error(&points, start, "expected separation before comment")
    if point == -1 or point == 35 or line_break(point):
      self.position = start
      self.finish_line(&points)
      next_indent: i64 = self.position - self.line_start
      if points[self.position] != -1 and (
        next_indent > indent or
        (map_value and next_indent == indent and self.entry(&points))
      ):
        self.block(&points, &&parts, indent, depth)
      else:
        parts.append("null")
    elif map_value and (self.entry(&points) or self.block_colon(&points)):
      source_error(
        &points, self.position, "block mapping value needs a new line"
      )
    else:
      self.block(&points, &&parts, indent, depth)

  fn block_collection(
    self,
    points: &list[i64],
    parts: &&list[str],
    depth: i64,
    tag: i32
  ) -> private :: i32:
    indent: i64 = self.position - self.line_start
    opening: str = "["
    closing: str = "]"
    if tag == MAPPING:
      opening = "{"
      closing = "}"
    parts.append(opening)
    keys: set[str] = set()
    first: bool = true
    while points[self.position] != -1:
      if self.position - self.line_start != indent:
        break
      if self.marker(&points, 45) or self.marker(&points, 46):
        break
      if tag == SEQUENCE and not self.entry(&points):
        break
      if tag == MAPPING and not self.block_colon(&points):
        break
      if not first:
        parts.append(", ")
      first = false
      if tag == MAPPING:
        parts.append(quote(self.key(&points, false, &&keys)))
        parts.append(": ")
      else:
        self.position += 1
      self.block_value(&points, &&parts, indent, depth + 1, tag == MAPPING)
    parts.append(closing)
    return tag

  fn block(
    self,
    points: &list[i64],
    parts: &&list[str],
    parent_indent: i64,
    depth: i64
  ) -> private :: i32:
    if depth >= MAX_DEPTH:
      source_error(&points, self.position, "nesting exceeds 128 levels")
    point: i64 = points[self.position]
    if point == 124 or point == 62:
      parts.append(quote(self.block_scalar(&points, parent_indent)))
      return STRING
    if self.entry(&points):
      return self.block_collection(&points, &&parts, depth, SEQUENCE)
    if self.block_colon(&points):
      return self.block_collection(&points, &&parts, depth, MAPPING)
    indent: i64 = 0
    if depth > 0:
      indent = parent_indent + 1
    tag: i32 = self.flow(&points, &&parts, depth, indent)
    self.finish_line(&points)
    return tag

  fn document(self, points: &list[i64], parts: &&list[str]) -> i32:
    if points[0] == 65279:
      self.position = 1
      self.line_start = 1
    self.seek_line(&points)
    if self.marker(&points, 45):
      self.position += 3
      start: i64 = self.position
      self.spaces(&points)
      if points[self.position] == 35 or line_break(points[self.position]):
        self.position = start
        self.finish_line(&points)
      elif self.entry(&points) or self.block_colon(&points):
        source_error(
          &points, self.position, "block collection needs a new line"
        )
    tag: i32 = NULL
    if points[self.position] == -1 or self.marker(&points, 46):
      parts.append("null")
    else:
      tag = self.block(&points, &&parts, 0, 0)
    if self.marker(&points, 46):
      self.position += 3
      self.finish_line(&points)
    if points[self.position] != -1:
      if self.marker(&points, 45):
        source_error(
          &points, self.position, "multiple documents are unsupported"
        )
      source_error(&points, self.position, "unexpected content after document")
    return tag


fn quote(text: str) -> private :: str:
  parts: list[str] = ["\""]
  hex: str = "0123456789abcdef"
  points: list[i64] = text.codepoints()
  for point in points:
    if point == 34:
      parts.append("\\\"")
    elif point == 92:
      parts.append("\\\\")
    elif point < 32 or not printable(point):
      parts.append(
        "\\u" + hex[point / 4096] + hex[point / 256 % 16] +
        hex[point / 16 % 16] + hex[point % 16]
      )
    else:
      parts.append(chr(point))
  parts.append("\"")
  return join_parts(&parts, 0, len(parts))


fn canonical_points(source: str) -> private :: list[i64]:
  points: list[i64] = source.codepoints()
  points.append(-1)
  points.append(-1)
  return points


fn skip_value(points: &list[i64], start: i64) -> private :: i64:
  # Canonical flow values are balanced and strings are always quoted.
  cursor: i64 = start
  depth: i64 = 0
  quoted: bool = false
  while points[cursor] != -1:
    point: i64 = points[cursor]
    if quoted:
      if point == 34:
        quoted = false
      elif point == 92:
        cursor += 1
    elif point == 34:
      quoted = true
    elif point == 91 or point == 123:
      depth += 1
    elif point == 93 or point == 125:
      if depth == 0:
        break
      depth -= 1
    elif (point == 44 or point == 58) and depth == 0:
      break
    cursor += 1
  return cursor


fn canonical_kind(source: str) -> private :: i32:
  first: str = source[0]
  if first == "[":
    return SEQUENCE
  if first == "{":
    return MAPPING
  if first == "\"":
    return STRING
  return scalar_kind(source)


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


class YamlValue:
  ```
  title: An immutable YAML value.
  summary: Obtain values with loads or load. Selected values own their text
    and can outlive their parent. Mapping order follows the input.
  ```
  raw: private :: str
  tag: private :: i32

  fn __init__(self, raw: str, tag: i32) -> private :: none:
    self.raw = raw
    self.tag = tag

  fn parse(source: str) -> static :: YamlValue:
    ```
    title: Construct a validated YAML value from one document.
    ```
    points: list[i64] = canonical_points(source)
    for i in range(len(points) - 2):
      if not printable(points[i]):
        source_error(&points, i, "invalid character")
    parts: list[str] = []
    parser: YamlParser = YamlParser()
    tag: i32 = parser.document(&points, &&parts)
    return YamlValue(join_parts(&parts, 0, len(parts)), tag)

  fn kind(self) -> str:
    ```
    title: Return null, bool, integer, float, string, sequence, or mapping.
    ```
    if self.tag == NULL:
      return "null"
    if self.tag == BOOLEAN:
      return "bool"
    if self.tag == INTEGER:
      return "integer"
    if self.tag == FLOAT:
      return "float"
    if self.tag == STRING:
      return "string"
    if self.tag == SEQUENCE:
      return "sequence"
    return "mapping"

  fn as_bool(self) -> bool:
    ```
    title: Read a YAML boolean.
    summary: A different kind raises TypeError.
    ```
    if self.tag != BOOLEAN:
      raise TypeError("expected a YAML boolean")
    return self.raw == "true"

  fn as_i64(self) -> i64:
    ```
    title: Read a YAML integer representable as i64.
    summary: A different kind raises TypeError. Overflow raises OverflowError.
    ```
    if self.tag != INTEGER:
      raise TypeError("expected a YAML integer")
    return yaml_integer(self.raw)

  fn as_f64(self) -> f64:
    ```
    title: Read a YAML number as f64.
    summary: Octal and hexadecimal integers first convert to i64. A different
      kind raises TypeError and conversion overflow raises OverflowError.
    ```
    if self.tag != INTEGER and self.tag != FLOAT:
      raise TypeError("expected a YAML number")
    text: str = self.raw
    if self.tag == INTEGER and len(text) > 2:
      prefix: str = text[0:2]
      if prefix == "0o" or prefix == "0x":
        return cast(yaml_integer(text), f64)
    return float(text)

  fn as_str(self) -> str:
    ```
    title: Read a YAML string.
    summary: A different kind raises TypeError.
    ```
    if self.tag != STRING:
      raise TypeError("expected a YAML string")
    points: list[i64] = canonical_points(self.raw)
    parser: YamlParser = YamlParser()
    return parser.quoted(&points)

  fn size(self) -> i64:
    ```
    title: Count the elements of a sequence or the entries of a mapping.
    summary: A different kind raises TypeError.
    ```
    if self.tag != SEQUENCE and self.tag != MAPPING:
      raise TypeError("expected a YAML collection")
    points: list[i64] = canonical_points(self.raw)
    count: i64 = 0
    cursor: i64 = 1
    while points[cursor] != 93 and points[cursor] != 125:
      if self.tag == MAPPING:
        cursor = skip_value(&points, cursor) + 2
      cursor = skip_value(&points, cursor)
      count += 1
      if points[cursor] == 44:
        cursor += 2
    return count

  fn at(self, index: i64) -> YamlValue:
    ```
    title: Read a sequence element by its zero-based index.
    summary: A different kind raises TypeError. Invalid indices raise
      IndexError.
    ```
    if self.tag != SEQUENCE:
      raise TypeError("expected a YAML sequence")
    return self.select(index, "", false, false)

  fn key_at(self, index: i64) -> YamlValue:
    ```
    title: Read a mapping key by its zero-based position.
    summary: A different kind raises TypeError. Invalid indices raise
      IndexError.
    ```
    if self.tag != MAPPING:
      raise TypeError("expected a YAML mapping")
    return self.select(index, "", false, true)

  fn get(self, key: str) -> YamlValue:
    ```
    title: Read the value associated with a string key.
    summary: A different kind raises TypeError. A missing key raises KeyError.
    ```
    if self.tag != MAPPING:
      raise TypeError("expected a YAML mapping")
    return self.select(0, quote(key), true, false)

  @<T: YamlValue>
  fn get(self, key: str) -> YamlValue:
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
  ) -> private :: YamlValue:
    if index < 0:
      raise IndexError("YAML position is out of range")
    text: str = self.raw
    points: list[i64] = canonical_points(text)
    key_points: list[i64] = []
    if by_key:
      key_points = key.codepoints()
    cursor: i64 = 1
    position: i64 = 0
    while points[cursor] != 93 and points[cursor] != 125:
      matches: bool = position == index
      if self.tag == MAPPING:
        stop: i64 = skip_value(&points, cursor)
        if want_key and matches:
          return YamlValue(text[cursor:stop], STRING)
        if by_key:
          matches = matches_key(&points, cursor, stop, &key_points)
        cursor = stop + 2
      stop: i64 = skip_value(&points, cursor)
      if matches:
        value: str = text[cursor:stop]
        return YamlValue(value, canonical_kind(value))
      cursor = stop
      position += 1
      if points[cursor] == 44:
        cursor += 2
    if by_key:
      raise KeyError("YAML mapping key not found")
    raise IndexError("YAML position is out of range")

  fn encoded(self) -> str:
    ```
    title: Return the value as normalized YAML flow syntax.
    ```
    return self.raw


fn loads(source: str) -> YamlValue:
  ```
  title: Parse a single YAML 1.2 configuration document from text.
  summary: Accept block and flow collections with string keys, single-line
    plain and quoted scalars, and literal and folded block strings. Empty
    input is null. Invalid and unsupported input raises ValueError with a
    one-based line and column. The nesting limit is 128.
  ```
  return YamlValue.parse(source)


fn load(source: file) -> YamlValue:
  ```
  title: Parse the remaining text of an open file.
  summary: The caller owns the file. A failure may leave it advanced.
  ```
  return loads(source.read())


fn dumps(value: YamlValue) -> str:
  ```
  title: Serialize a parsed value as YAML flow syntax.
  summary: Preserve types, mapping order and numeric spellings. Comments,
    original indentation and quoting style are discarded.
  ```
  return value.encoded()


fn dump(value: YamlValue, target: file) -> none:
  ```
  title: Write a parsed YAML value to an open text file.
  summary: The caller owns the file. A failed write may leave a prefix.
  ```
  target.write(dumps(value))
