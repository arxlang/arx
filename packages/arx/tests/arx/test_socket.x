```
title: Compiled tests for stdlib.socket
summary: Test native TCP connections entirely in Arx over loopback.
```

import socket from stdlib
import TcpStream from stdlib.socket

fn check_payload(stream: TcpStream) -> none:
  ```
  title: Check arbitrary bytes across short reads and orderly EOF.
  ```
  expected: bytes = bytes([0, 255, 13, 10])
  total: i64 = 0
  while total < len(expected):
    chunk: bytes = stream.read_bytes(2)
    assert len(chunk) > 0
    assert len(chunk) <= 2
    index: i64 = 0
    while index < len(chunk):
      assert chunk[index] == expected[total]
      total = total + 1
      index = index + 1
  assert total == len(expected)
  assert len(stream.read_bytes(16)) == 0

fn test_tcp_loopback() -> none:
  ```
  title: Exchange NUL and non-UTF-8 bytes in both directions.
  ```
  with socket.listen("127.0.0.1", port=0) as listener:
    assert listener.local_port() > 0
    with socket.connect("localhost", listener.local_port()) as client:
      with listener.accept() as peer:
        client.send_all(bytes())
        client.send_all(bytes([0, 255, 13, 10]))
        client.shutdown_write()
        peer.send_all(bytes([0, 255, 13, 10]))
        peer.shutdown_write()
        check_payload(peer)
        check_payload(client)

fn test_tcp_timeout_and_close() -> none:
  ```
  title: Recover after timeout and keep received bytes valid after close.
  ```
  with socket.listen("127.0.0.1", 0, timeout_ms=100) as listener:
    try:
      listener.accept()
      assert false, "accept timed out"
    except OSError as error:
      assert error.message == "socket operation timed out: accept"
    with socket.connect("127.0.0.1", listener.local_port(), io_timeout_ms=100) as client:
      with listener.accept() as peer:
        try:
          client.read_bytes(1)
          assert false, "read timed out"
        except OSError as error:
          assert error.message == "socket read timed out"
        try:
          client.read_bytes(0)
          assert false, "zero-byte reads fail"
        except ValueError as error:
          assert error.message == "socket read size must be positive"
        client.set_read_deadline(25)
        try:
          client.read_bytes(1)
          assert false, "the shared read deadline expires"
        except OSError as error:
          assert error.message == "socket read timed out"
        peer.send_all(bytes([42]))
        try:
          client.read_bytes(1)
          assert false, "the same deadline applies to the next read"
        except OSError as error:
          assert error.message == "socket read timed out"
        client.set_read_deadline(0)
        payload: bytes = client.read_bytes(9223372036854775807)
        alias: TcpStream = client
        alias.close()
        client.close()
        assert len(payload) == 1
        assert payload[0] == 42
        try:
          client.send_all(bytes([1]))
          assert false, "socket aliases share closure"
        except OSError as error:
          assert error.message == "socket is closed"


fn test_tcp_socket_validation() -> none:
  ```
  title: Validate endpoint options before requesting a native socket.
  ```
  for port in [0, 65536]:
    try:
      socket.connect("127.0.0.1", port)
      assert false, "clients require a port from 1 to 65535"
    except ValueError as error:
      assert error.message == "invalid socket options"
  try:
    socket.connect("", 1)
    assert false, "clients require a nonempty hostname"
  except ValueError as error:
    assert error.message == "invalid socket options"
  try:
    socket.connect("127.0.0.1", 1, io_timeout_ms=0)
    assert false, "clients require a positive I/O timeout"
  except ValueError as error:
    assert error.message == "invalid socket options"
  try:
    socket.listen("127.0.0.1", 0, backlog=0)
    assert false, "listeners require a positive backlog"
  except ValueError as error:
    assert error.message == "invalid socket options"

  try:
    socket.listen("127.0.0.1", 0, timeout_ms=0)
    assert false, "listeners require a positive timeout"
  except ValueError as error:
    assert error.message == "invalid socket options"


fn test_tcp_ipv6() -> none:
  ```
  title: Accept a connection on a numeric IPv6 loopback address.
  ```
  with socket.listen("::1", 0) as listener:
    with socket.connect("::1", listener.local_port()) as client:
      with listener.accept() as peer:
        client.send_all(bytes([42]))
        client.shutdown_write()
        received: bytes = peer.read_bytes(1)
        assert len(received) == 1
        assert received[0] == 42
        assert len(peer.read_bytes(1)) == 0
