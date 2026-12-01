```
title: TCP sockets
summary: Blocking TCP clients and listeners with bounded byte I/O.
```

extern arx_socket_new() -> private :: SocketHandle
extern arx_socket_release(handle: SocketHandle) -> private :: none
extern arx_socket_close(handle: SocketHandle) -> private :: i32
extern arx_socket_require_open(handle: SocketHandle) -> private :: i32
extern arx_socket_connect(handle: SocketHandle, host: str, port: i32, connect_timeout_ms: i32, io_timeout_ms: i32) -> private :: i32
extern arx_socket_listen(handle: SocketHandle, host: str, port: i32, backlog: i32, timeout_ms: i32) -> private :: i32
extern arx_socket_local_port(handle: SocketHandle) -> private :: i32
extern arx_socket_accept(listener: SocketHandle, stream: SocketHandle) -> private :: i32
extern arx_socket_set_read_deadline(handle: SocketHandle, timeout_ms: i32) -> private :: i32
extern arx_socket_read(handle: SocketHandle, max_size: i64) -> private :: bytes
extern arx_socket_send_all(handle: SocketHandle, data: bytes) -> private :: i32
extern arx_socket_shutdown_write(handle: SocketHandle) -> private :: i32

MAX_PORT: const :: i32 = 65535
MAX_READ_BYTES: const :: i64 = 65536


fn check_status(status: i32, operation: str) -> private :: none:
  ```
  title: Translate a native socket status into a recoverable exception.
  ```
  if status == 0:
    return none
  if status == 1:
    raise ValueError("invalid socket options")
  if status == 2:
    raise OSError("socket is closed")
  if status == 3:
    raise OSError("socket operation timed out: " + operation)
  if status == 4:
    raise OSError("socket address resolution failed")
  if status == 6:
    raise OSError("could not allocate socket storage")
  raise OSError("socket operation failed: " + operation)


fn validate_endpoint(
  host: str,
  port: i32,
  min_port: i32,
  timeout_ms: i32
) -> private :: none:
  ```
  title: Validate endpoint options before allocating a socket.
  ```
  if host == "" or port < min_port or port > MAX_PORT or timeout_ms <= 0:
    raise ValueError("invalid socket options")


class TcpStream:
  ```
  title: A bidirectional TCP connection.
  summary: Use connect or TcpListener.accept to acquire a stream.
  ```
  handle: private :: SocketHandle

  fn __init__(self, handle: SocketHandle) -> none:
    self.handle = handle

  fn __del__(self) -> none:
    arx_socket_release(self.handle)

  fn __enter__(self) -> TcpStream:
    check_status(arx_socket_require_open(self.handle), "enter")
    return self

  fn __exit__(self, success: bool) -> none:
    self.close()

  fn close(self) -> none:
    ```
    title: Close the connection. Repeated calls are safe.
    ```
    check_status(arx_socket_close(self.handle), "close")

  fn set_read_deadline(self, timeout_ms: i32) -> none:
    ```
    title: Set a deadline shared by subsequent reads on this stream.
    summary: A positive timeout starts the deadline now. Zero clears it.
      Each read still respects the ordinary socket timeout. Writes are
      unaffected. Negative timeouts raise ValueError.
    ```
    check_status(arx_socket_set_read_deadline(self.handle, timeout_ms), "read deadline")

  fn read_bytes(self, max_bytes: i64) -> bytes:
    ```
    title: Receive at most max_bytes octets.
    summary: Size must be positive. Each read returns at most 65536 octets.
      An empty result is EOF. The owned result survives close. A timeout raises
      OSError.
    ```
    if max_bytes <= 0:
      raise ValueError("socket read size must be positive")
    capacity: i64 = max_bytes
    if capacity > MAX_READ_BYTES:
      capacity = MAX_READ_BYTES
    return arx_socket_read(self.handle, capacity)

  fn send_all(self, data: bytes) -> none:
    ```
    title: Send all bytes with one write deadline.
    summary: A failed send may already have sent a prefix.
    ```
    check_status(arx_socket_send_all(self.handle, data), "send")

  fn shutdown_write(self) -> none:
    ```
    title: Finish sending while keeping the read side open.
    ```
    check_status(arx_socket_shutdown_write(self.handle), "shutdown")


class TcpListener:
  ```
  title: A listening TCP socket.
  summary: Use listen to acquire a listener.
  ```
  handle: private :: SocketHandle

  fn __init__(self, handle: SocketHandle) -> none:
    self.handle = handle

  fn __del__(self) -> none:
    arx_socket_release(self.handle)

  fn __enter__(self) -> TcpListener:
    check_status(arx_socket_require_open(self.handle), "enter")
    return self

  fn __exit__(self, success: bool) -> none:
    self.close()

  fn close(self) -> none:
    ```
    title: Stop accepting connections. Repeated calls are safe.
    ```
    check_status(arx_socket_close(self.handle), "close")

  fn local_port(self) -> i32:
    ```
    title: Return the actual bound port, including one assigned by the OS.
    ```
    port: i32 = arx_socket_local_port(self.handle)
    if port < 0:
      check_status(-port, "local port")
    return port

  fn accept(self) -> TcpStream:
    ```
    title: Accept one connection with the listener's timeout.
    summary: The accepted stream owns its socket and inherits the timeout for I/O.
    ```
    handle: SocketHandle = arx_socket_new()
    stream: TcpStream = TcpStream(handle)
    check_status(arx_socket_accept(self.handle, handle), "accept")
    return stream


fn connect(
  host: str,
  port: i32,
  connect_timeout_ms: i32 = 30000,
  io_timeout_ms: i32 = 30000
) -> TcpStream:
  ```
  title: Connect to a TCP endpoint.
  summary: Resolve the hostname, then apply one deadline across address attempts.
    The separate I/O timeout applies to each read or send. Timeouts are positive.
  ```
  validate_endpoint(host, port, 1, connect_timeout_ms)
  if io_timeout_ms <= 0:
    raise ValueError("invalid socket options")
  handle: SocketHandle = arx_socket_new()
  stream: TcpStream = TcpStream(handle)
  check_status(
    arx_socket_connect(handle, host, port, connect_timeout_ms, io_timeout_ms),
    "connect"
  )
  return stream


fn listen(
  host: str,
  port: i32,
  backlog: i32 = 128,
  timeout_ms: i32 = 30000
) -> TcpListener:
  ```
  title: Bind and listen on a TCP endpoint.
  summary: Port zero requests a port from the operating system. The backlog
    and timeout are positive.
  ```
  validate_endpoint(host, port, 0, timeout_ms)
  if backlog <= 0:
    raise ValueError("invalid socket options")
  handle: SocketHandle = arx_socket_new()
  listener: TcpListener = TcpListener(handle)
  check_status(
    arx_socket_listen(handle, host, port, backlog, timeout_ms),
    "listen"
  )
  return listener
