"""An HTTP server that answers and remembers what it was asked, for the tests of what talks HTTP."""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import NamedTuple

import pytest


class Request(NamedTuple):
    method: str
    path: str
    headers: dict[str, str]
    body: bytes


class Web:
    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.status, self.answer = 200, b""
        web = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                web.requests.append(Request(self.command, self.path, dict(self.headers), body))
                self.send_response(web.status)
                self.send_header("Content-Length", str(len(web.answer)))
                self.end_headers()
                self.wfile.write(web.answer)

            do_GET = do_POST = do_PUT = _answer

            def log_message(self, *_) -> None: ...

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"


@pytest.fixture
def web():
    web = Web()
    # A short poll interval, so shutdown() doesn't wait half a second per test
    threading.Thread(target=web.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield web
    web.server.shutdown()
    web.server.server_close()
