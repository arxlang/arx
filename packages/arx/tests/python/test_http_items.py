"""
title: Run the compiled synchronous HTTP example over loopback.
"""

import json
import os
import select
import shutil
import socket
import subprocess

from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPResponse
from pathlib import Path

import pytest

from irx.typecheck import typechecked
from public import private

if os.name == "posix":
    import pty

EXAMPLE = Path(__file__).resolve().parents[4] / "examples/http-items.x"
REQUEST = b"GET /items/42 HTTP/1.1\r\nHost: localhost\r\n"


@private
@typechecked
def exchange(port: int, request: bytes) -> tuple[int, dict[str, str], bytes]:
    """
    title: Send one request and read its complete response.
    parameters:
      port: Loopback port announced by the example.
      request: HTTP request octets.
    returns: Status, response headers, and body.
    """
    with socket.create_connection(("127.0.0.1", port), timeout=10) as peer:
        peer.sendall(request)
        peer.shutdown(socket.SHUT_WR)
        with HTTPResponse(peer) as response:
            response.begin()
            return (
                response.status,
                dict(response.getheaders()),
                response.read(),
            )


@private
@contextmanager
@typechecked
def running_server(source: Path, tmp_path: Path) -> Iterator[int]:
    """
    title: Link and run an Arx server until its loopback test finishes.
    parameters:
      source: Arx server entry point.
      tmp_path: Isolated build and execution directory.
    returns: '...'
    yields: Port reported by the running server.
    """
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
    except PermissionError as error:
        pytest.skip(f"loopback socket access prohibited: {error}")

    binary = tmp_path / "http-items"
    subprocess.run(
        ["arx", str(source), "--output-file", str(binary)],
        cwd=tmp_path,
        check=True,
        timeout=60,
    )
    master, terminal = pty.openpty()
    with (
        os.fdopen(master, "rb") as output,
        os.fdopen(terminal, "wb") as child_output,
        subprocess.Popen(
            [str(binary)],
            cwd=tmp_path,
            stdout=child_output,
            stderr=subprocess.PIPE,
        ) as server,
    ):
        child_output.close()
        try:
            assert select.select([output], [], [], 10)[0], (
                "server did not start"
            )
            announcement = output.readline()
            assert announcement.startswith(b"Listening on http://127.0.0.1:")
            port = int(announcement.rsplit(b":", 1)[1])

            yield port
        finally:
            server.kill()
            server.communicate(timeout=10)


pytestmark = pytest.mark.skipif(
    os.name != "posix" or shutil.which("clang") is None,
    reason="native loopback test requires Clang and a POSIX terminal",
)


def test_http_items_server(tmp_path: Path) -> None:
    """
    title: Exercise typed item binding and connection handling.
    parameters:
      tmp_path: Isolated build and execution directory.
    """
    with running_server(EXAMPLE, tmp_path) as port:
        # This header exceeds a single server socket read.
        padded = REQUEST + b"X-Padding: " + b"a" * 2048 + b"\r\n\r\n"
        status, headers, body = exchange(port, padded)
        assert status == 200
        assert headers["Content-Type"] == "application/json"
        assert headers["Connection"] == "close"
        assert int(headers["Content-Length"]) == len(body)
        assert json.loads(body) == {"id": 42}
        minimum = (
            b"GET /items/-9223372036854775808?ignored=true HTTP/1.1\r\n"
            b"hOsT: localhost\r\n\r\n"
        )
        status, _, body = exchange(port, minimum)
        assert status == 200
        assert json.loads(body) == {"id": -(2**63)}

        for target, expected in (
            (b"/items/bad", 400),
            (b"/items/9223372036854775808", 400),
            (b"/elsewhere", 404),
        ):
            request = (
                b"GET " + target + b" HTTP/1.1\r\nHost: localhost\r\n\r\n"
            )
            assert exchange(port, request)[0] == expected

        status, headers, _ = exchange(port, b"POST" + REQUEST[3:] + b"\r\n")
        assert status == 405
        assert headers["Allow"] == "GET"

        assert exchange(port, REQUEST)[0] == 400
        assert exchange(port, REQUEST + b"Content-Length: 2\r\n\r\n")[0] == 400
        prefix = REQUEST + b"X-Padding: "
        head_at_limit = prefix.ljust(8192, b"a")
        assert exchange(port, head_at_limit)[0] == 431
        assert exchange(port, REQUEST + b"\r\n")[0] == 200


def test_reusable_http_server(tmp_path: Path) -> None:
    """
    title: Serve a different application with a deadline and UTF-8 output.
    parameters:
      tmp_path: Isolated build and execution directory.
    """
    source = tmp_path / "hello.x"
    source.write_text(
        """```
title: An independent HTTP application
```

import socket from stdlib
import (Request, Response, serve) from stdlib.http

fn hello(request: Request) -> Response:
  if request.path == "/reset" and request.method == "GET":
    return Response(205)
  if request.path != "/hello" or request.query != "lang=en":
    return Response(404)
  if request.method == "PUT" or request.method == "HEAD":
    return Response(201, "héllo ☀ 🌍")
  return Response(405, allow="PUT, HEAD")

fn main() -> i32:
  with socket.listen("127.0.0.1", port=0, timeout_ms=5000) as listener:
    print("Listening on http://127.0.0.1:" + cast(listener.local_port(), str))
    serve(listener, hello, header_timeout_ms=500)
  return 0
""",
        encoding="utf-8",
    )
    with running_server(source, tmp_path) as port:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as peer:
            peer.sendall(b"PUT /hello")
            assert peer.recv(1) == b""

        suffix = b" /hello?lang=en HTTP/1.1\r\nHost: localhost\r\n\r\n"
        status, headers, body = exchange(port, b"PUT" + suffix)
        assert status == 201
        assert body.decode() == "héllo ☀ 🌍"
        assert int(headers["Content-Length"]) == len(body)
        assert headers["Content-Type"] == "text/plain; charset=utf-8"
        status, _, body = exchange(port, b"HEAD" + suffix)
        assert status == 201
        assert body == b""
        status, headers, body = exchange(
            port, b"GET /reset HTTP/1.1\r\nHost: localhost\r\n\r\n"
        )
        assert status == 205
        assert "Content-Length" not in headers
        assert body == b""
