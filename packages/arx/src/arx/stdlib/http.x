```
title: Synchronous HTTP server
summary: Serve body-free HTTP/1.1 requests through typed Arx handlers.
```

import (TcpListener, TcpStream) from stdlib.socket

HEADER_LIMIT: const :: i64 = 8192
READ_CHUNK: const :: i64 = 1024


class Request:
  ```
  title: A parsed HTTP request.
  summary: The path and query retain their original spelling before decoding.
  ```
  method: str = ""
  path: str = ""
  query: str = ""


class Response:
  ```
  title: One final HTTP response.
  summary: The body is encoded as UTF-8. Pass an Allow value for status 405.
  ```
  status: i32 = 200
  body: str = ""
  content_type: str = ""
  allow: str = ""

  fn __init__(
    self,
    status: i32 = 200,
    body: str = "",
    content_type: str = "text/plain; charset=utf-8",
    allow: str = ""
  ) -> none:
    self.status = status
    self.body = body
    self.content_type = content_type
    self.allow = allow


fn ascii_text(octets: &list[i64], start: i64, stop: i64) -> private :: str:
  # Combine a nonempty ASCII range without repeatedly copying its prefix.
  size: i64 = stop - start
  if size == 1:
    return chr(octets[start])
  middle: i64 = start + size / 2
  return ascii_text(&octets, start, middle) + ascii_text(&octets, middle, stop)


fn read_head(stream: TcpStream) -> private :: str:
  octets: list[i64]
  previous: i64 = 0
  line_size: i64 = 0
  while len(octets) < HEADER_LIMIT:
    remaining: i64 = HEADER_LIMIT - len(octets)
    if remaining > READ_CHUNK:
      remaining = READ_CHUNK
    chunk: bytes = stream.read_bytes(remaining)
    if len(chunk) == 0:
      raise ValueError("incomplete request")
    for index in range(len(chunk)):
      octet: i64 = cast(chunk[index], i64)
      if previous == 13 and octet != 10:
        raise ValueError("invalid line ending")
      if octet == 10 and previous != 13:
        raise ValueError("invalid line ending")
      control: bool = octet < 32 and octet != 9 and octet != 13 and octet != 10
      if control or octet > 126:
        raise ValueError("expected ASCII HTTP headers")
      octets.append(octet)
      if octet == 10:
        if line_size == 0:
          return ascii_text(&octets, 0, len(octets))
        line_size = 0
      elif octet != 13:
        line_size += 1
      previous = octet
  raise OverflowError("request headers too large")


fn is_token(text: str) -> private :: bool:
  if len(text) == 0:
    return false
  for point in text.codepoints():
    letter: bool = (
      (point >= 65 and point <= 90) or (point >= 97 and point <= 122)
    )
    digit: bool = point >= 48 and point <= 57
    punctuation: bool = (
      point == 33 or (point >= 35 and point <= 39) or point == 42 or
      point == 43 or point == 45 or point == 46 or
      (point >= 94 and point <= 96) or point == 124 or point == 126
    )
    if not (letter or digit or punctuation):
      return false
  return true


fn header_is(name: str, lowercase: str) -> private :: bool:
  if len(name) != len(lowercase):
    return false
  for index in range(len(name)):
    point: i64 = ord(name[index])
    if point >= 65 and point <= 90:
      point += 32
    if point != ord(lowercase[index]):
      return false
  return true


fn host_is_valid(value: str) -> private :: bool:
  for point in value.codepoints():
    if point <= 32 or point == 44:
      return false
  return len(value) > 0


fn parse_request(head: str) -> private :: Request:
  lines: list[str] = head.split(sep="\r\n")
  start: list[str] = lines[0].split(sep=" ")
  if len(start) != 3 or start[2] != "HTTP/1.1":
    raise ValueError("invalid request line")
  method: str = start[0]
  target: str = start[1]
  if not is_token(method) or len(target) == 0 or target[0] != "/":
    raise ValueError("expected a method and an origin-form target")
  for point in target.codepoints():
    if point <= 32 or point == 35:
      raise ValueError("invalid request target")

  has_host: bool = false
  has_length: bool = false
  for index in range(1, len(lines) - 2):
    field: list[str] = lines[index].split(sep=":", maxsplit=1)
    if len(field) != 2:
      raise ValueError("invalid header field")
    name: str = field[0]
    if not is_token(name):
      raise ValueError("invalid header name")
    value: str = field[1].strip(chars=" \t")
    if header_is(name, "host"):
      if has_host or not host_is_valid(value):
        raise ValueError("invalid Host header")
      has_host = true
    elif header_is(name, "content-length"):
      if has_length or value != "0":
        raise ValueError("expected a body-free request")
      has_length = true
    elif header_is(name, "transfer-encoding"):
      raise ValueError("expected a body-free request")
  if not has_host:
    raise ValueError("missing Host header")

  path: list[str] = target.split(sep="?", maxsplit=1)
  request: Request = Request()
  request.method = method
  request.path = path[0]
  if len(path) == 2:
    request.query = path[1]
  return request


fn validate_header_value(value: str) -> private :: none:
  for point in value.codepoints():
    if point < 32 or point > 126:
      raise ValueError("expected a printable ASCII response header")


fn append_utf8(output: &&list[i64], text: str) -> private :: none:
  for point in text.codepoints():
    if point < 128:
      output.append(point)
    elif point < 2048:
      output.append(192 + point / 64)
      output.append(128 + point % 64)
    elif point < 65536:
      output.append(224 + point / 4096)
      output.append(128 + point / 64 % 64)
      output.append(128 + point % 64)
    else:
      output.append(240 + point / 262144)
      output.append(128 + point / 4096 % 64)
      output.append(128 + point / 64 % 64)
      output.append(128 + point % 64)


fn send(
  stream: TcpStream,
  response: Response,
  method: str
) -> private :: none:
  status: i32 = response.status
  if status < 200 or status > 599:
    raise ValueError("expected a final HTTP status from 200 to 599")
  status_without_content: bool = (
    status == 204 or status == 205 or status == 304
  )
  if status_without_content and response.body != "":
    raise ValueError("response status requires an empty body")
  if status == 405 and response.allow == "":
    raise ValueError("status 405 requires an Allow header")

  head: str = "HTTP/1.1 " + cast(status, str) + " \r\nConnection: close\r\n"
  if response.content_type != "":
    validate_header_value(response.content_type)
    head = head + "Content-Type: " + response.content_type + "\r\n"
  if response.allow != "":
    validate_header_value(response.allow)
    head = head + "Allow: " + response.allow + "\r\n"
  body: list[i64]
  if method != "HEAD" and status != 204 and status != 304:
    append_utf8(&&body, response.body)
    head = head + "Content-Length: " + cast(len(body), str) + "\r\n"
  head = head + "\r\n"
  message: list[i64] = head.codepoints()
  for octet in body:
    message.append(octet)
  try:
    stream.send_all(bytes(message))
  except OSError:
    return


fn serve_connection(
  stream: TcpStream,
  handler: Callable[[Request], Response],
  header_timeout_ms: i32
) -> private :: none:
  request: Request | none = none
  try:
    stream.set_read_deadline(header_timeout_ms)
    request = parse_request(read_head(stream))
  except ValueError:
    send(stream, Response(400, "invalid request\n"), "")
    return
  except OverflowError:
    send(stream, Response(431, "request headers too large\n"), "")
    return
  except OSError:
    return
  incoming: Request = cast(request, Request)
  send(stream, handler(incoming), incoming.method)


fn accept_connection(listener: TcpListener) -> private :: TcpStream | none:
  try:
    return listener.accept()
  except OSError as error:
    if error.message == "socket operation timed out: accept":
      return none
    raise error


fn serve(
  listener: TcpListener,
  handler: Callable[[Request], Response],
  header_timeout_ms: i32 = 5000
) -> none:
  ```
  title: Serve one request per connection on an open TCP listener.
  summary: Read at most 8 KiB of ASCII HTTP/1.1 headers within a single
    deadline, then invoke the handler synchronously. Requests use origin-form
    targets and carry no body. Transport failures on individual connections
    close those connections. Handler and other listener failures propagate.
  parameters:
    listener: Open listener owned by the caller.
    handler: Function that produces a response for a parsed request.
    header_timeout_ms: Positive total deadline for receiving a request head.
  ```
  if header_timeout_ms <= 0:
    raise ValueError("HTTP header timeout must be positive")
  while true:
    connection: TcpStream | none = accept_connection(listener)
    if is_null(connection):
      continue
    with cast(connection, TcpStream) as stream:
      serve_connection(stream, handler, header_timeout_ms)
