```
title: Synchronous HTTP item route
summary: Bind an item ID before calling a typed handler through stdlib.http.
```

import socket from stdlib
import (Request, Response, serve) from stdlib.http

type Handler = Callable[[Request], Response]


fn read_item(id: i64) -> Response:
  return Response(200, "{\"id\":" + cast(id, str) + "}\n", "application/json")


fn bind_item(request: Request) -> Response:
  raw_id: str = request.path[len("/items/"):]
  id: i64 = 0
  try:
    id = int(raw_id)
  except ValueError:
    return Response(400, "invalid item id\n")
  except OverflowError:
    return Response(400, "invalid item id\n")
  return read_item(id)


fn dispatch(request: Request) -> Response:
  if request.method != "GET":
    return Response(405, allow="GET")
  segments: list[str] = request.path.split(sep="/")
  if len(segments) != 3 or segments[1] != "items" or segments[2] == "":
    return Response(404, "route not found\n")
  return bind_item(request)


fn main() -> i32:
  get_item: Handler = dispatch
  with socket.listen("127.0.0.1", port=0, timeout_ms=5000) as listener:
    print("Listening on http://127.0.0.1:" + cast(listener.local_port(), str))
    serve(listener, get_item)
  return 0
