```
title: Synchronous HTTP item route
summary: Serve one body-free HTTP/1.1 request per loopback connection.
```

import socket from stdlib
import TcpStream from stdlib.socket

HEADER_LIMIT: const :: i64 = 8192
READ_CHUNK: const :: i64 = 1024
IO_TIMEOUT_MS: const :: i32 = 5000


class Request:
  method: str = ""
  path: str = ""


class Response:
  status: i32 = 200
  body: str = ""


type Handler = Callable[[Request], Response]


fn reply(status: i32, body: str) -> Response:
  response: Response = Response()
  response.status = status
  response.body = body
  return response


fn ascii_text(octets: &list[i64], start: i64, stop: i64) -> str:
  # Combine a nonempty ASCII range without repeatedly copying its prefix.
  size: i64 = stop - start
  if size == 1:
    return chr(octets[start])
  middle: i64 = start + size / 2
  return ascii_text(&octets, start, middle) + ascii_text(&octets, middle, stop)


fn read_head(stream: TcpStream) -> str:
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


fn is_token(text: str) -> bool:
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


fn header_is(name: str, lowercase: str) -> bool:
  if len(name) != len(lowercase):
    return false
  for index in range(len(name)):
    point: i64 = ord(name[index])
    if point >= 65 and point <= 90:
      point += 32
    if point != ord(lowercase[index]):
      return false
  return true


fn host_is_valid(value: str) -> bool:
  for point in value.codepoints():
    if point <= 32 or point == 44:
      return false
  return len(value) > 0


fn parse_request(head: str) -> Request:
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
  return request


fn read_item(id: i64) -> Response:
  return reply(200, "{\"id\":" + cast(id, str) + "}\n")


fn bind_item(request: Request) -> Response:
  raw_id: str = request.path[len("/items/"):]
  id: i64 = 0
  try:
    id = int(raw_id)
  except ValueError:
    return reply(400, "invalid item id\n")
  except OverflowError:
    return reply(400, "invalid item id\n")
  return read_item(id)


fn dispatch(request: Request, get_item: Handler) -> Response:
  if request.method != "GET":
    return reply(405, "")
  segments: list[str] = request.path.split(sep="/")
  if len(segments) != 3 or segments[1] != "items" or segments[2] == "":
    return reply(404, "route not found\n")
  return get_item(request)


fn handle(stream: TcpStream, get_item: Handler) -> Response:
  request: Request = Request()
  try:
    request = parse_request(read_head(stream))
  except ValueError:
    return reply(400, "invalid request\n")
  except OverflowError:
    return reply(431, "request headers too large\n")
  return dispatch(request, get_item)


fn send(stream: TcpStream, response: Response) -> none:
  status: str = ""
  content: str = "Content-Type: text/plain\r\n"
  if response.status == 200:
    status = "200 OK"
    content = "Content-Type: application/json\r\n"
  elif response.status == 400:
    status = "400 Bad Request"
  elif response.status == 404:
    status = "404 Not Found"
  elif response.status == 405:
    status = "405 Method Not Allowed"
    content = "Allow: GET\r\n"
  elif response.status == 431:
    status = "431 Request Header Fields Too Large"
  else:
    raise ValueError("unsupported response status")
  if response.status != 405:
    length: str = cast(len(response.body), str)
    content = content + "Content-Length: " + length + "\r\n"
  text: str = (
    "HTTP/1.1 " + status + "\r\n" + content +
    "Connection: close\r\n\r\n" + response.body
  )
  stream.send_all(bytes(text.codepoints()))


fn main() -> i32:
  get_item: Handler = bind_item
  with socket.listen(
    "127.0.0.1",
    port=0,
    timeout_ms=IO_TIMEOUT_MS
  ) as listener:
    print("Listening on http://127.0.0.1:" + cast(listener.local_port(), str))
    while true:
      try:
        with listener.accept() as stream:
          try:
            send(stream, handle(stream, get_item))
          except OSError:
            continue
      except OSError as error:
        if error.message != "socket operation timed out: accept":
          raise error
  return 0
