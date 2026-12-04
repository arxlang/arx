```
title: TCP socket native functions
```

fn arx_socket_new() -> private :: SocketHandle
fn arx_socket_release(handle: SocketHandle) -> private :: none
fn arx_socket_close(handle: SocketHandle) -> private :: i32
fn arx_socket_require_open(handle: SocketHandle) -> private :: i32
fn arx_socket_connect(handle: SocketHandle, host: str, port: i32, connect_timeout_ms: i32, io_timeout_ms: i32) -> private :: i32
fn arx_socket_listen(handle: SocketHandle, host: str, port: i32, backlog: i32, timeout_ms: i32) -> private :: i32
fn arx_socket_local_port(handle: SocketHandle) -> private :: i32
fn arx_socket_accept(listener: SocketHandle, stream: SocketHandle) -> private :: i32
fn arx_socket_set_read_deadline(handle: SocketHandle, timeout_ms: i32) -> private :: i32
fn arx_socket_read(handle: SocketHandle, max_size: i64) -> private :: bytes
fn arx_socket_send_all(handle: SocketHandle, data: bytes) -> private :: i32
fn arx_socket_shutdown_write(handle: SocketHandle) -> private :: i32
