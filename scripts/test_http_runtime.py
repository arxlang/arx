"""
title: Verify the libcurl C ABI against a local TLS server.
summary: Pass the native test executable built against the runtime under
  test. Test certificates are generated with the PyPI package trustme.
"""

from __future__ import annotations

import argparse
import http.server
import ssl
import subprocess
import threading

from pathlib import Path

import trustme

PAYLOAD = bytes(range(256)) * 512


class Handler(http.server.BaseHTTPRequestHandler):
    """
    title: Loopback HTTPS responses for the native ABI tests.
    """

    protocol_version = "HTTP/1.1"

    def handle(self) -> None:
        """
        title: Treat early client disconnects as connection completion.
        """
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_GET(self) -> None:
        """
        title: Serve a deterministic response for the selected path.
        """
        if self.path == "/large":
            self.send_response_only(103)
            self.end_headers()
            self.respond(200, PAYLOAD)
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/large")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/connection-id":
            self.respond(200, f"{self.client_address[1]:05d}".encode("ascii"))
        elif self.path == "/empty":
            self.respond(204, b"")
        elif self.path == "/not-found":
            self.respond(404, b"")
        elif self.path == "/truncated":
            self.respond(200, b"*", length=16)
            self.close_connection = True
        elif self.path in {"/early-close", "/slow"}:
            self.respond(200, b"", length=16)
            threading.Event().wait(2)
            self.close_connection = True
        elif self.path == "/oversized-headers":
            self.send_response(200)
            for _ in range(8):
                self.send_header("X-Test-Header", "x" * 9000)
            self.end_headers()
        else:
            self.respond(500, b"unexpected request")

    def respond(
        self, status: int, data: bytes, *, length: int | None = None
    ) -> None:
        """
        title: Send a response with an optionally mismatched content length.
        parameters:
          status: HTTP status code.
          data: Bytes on the wire.
          length: Optional Content-Length override.
        """
        self.send_response(status)
        self.send_header(
            "Content-Length", str(len(data) if length is None else length)
        )
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        """
        title: Keep successful loopback requests out of the test output.
        parameters:
          format: Log format.
          args: Log arguments.
        """
        _ = format, args


def main() -> None:
    """
    title: Run the native test executable against a temporary TLS server.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "driver", type=Path, help="native HTTP test executable"
    )
    driver = parser.parse_args().driver.resolve(strict=True)
    ca = trustme.CA()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ca.issue_cert("localhost", key_type=trustme.KeyType.RSA).configure_cert(
        context
    )

    with (
        ca.cert_pem.tempfile() as certificate,
        http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
    ):
        server.socket = context.wrap_socket(server.socket, server_side=True)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            subprocess.run(
                [
                    str(driver),
                    f"https://localhost:{port}",
                    certificate,
                    f"https://user:password@localhost:{port}",
                    f"https://127.0.0.1:{port}",
                ],
                check=True,
                timeout=20,
            )
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
