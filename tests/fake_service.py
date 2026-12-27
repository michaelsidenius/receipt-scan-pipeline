"""An AI service on this computer, for the tests: it answers what it is told and keeps the questions."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

KEY = "secret-for-tests"


class FakeService:
    """Set ``lines``, ``details`` and ``grain`` to the answers of the models, and ``codes`` to what goes wrong first."""

    def __init__(self) -> None:
        self.lines: Any = {"lines": []}
        self.details: Any = {}
        self.grain: Any = {"noise": False}
        self.cut_off = False
        self.codes: list[int] = []
        self.location = ""
        self.requests: list[dict[str, Any]] = []
        self.keys: list[str | None] = []
        self.url = ""

    def answer(self, model: str) -> str:
        content = {"lines-model": self.lines, "grain-model": self.grain}.get(model, self.details)
        return content if isinstance(content, str) else json.dumps(content)

    @contextmanager
    def running(self) -> Iterator[FakeService]:
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                service.requests.append(body)
                service.keys.append(self.headers.get("Authorization"))
                code = service.codes.pop(0) if service.codes else 200
                message = {"content": service.answer(body["model"])}
                reason = "length" if service.cut_off else "stop"
                reply: Any = {
                    "choices": [{"message": message, "finish_reason": reason}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                }
                if code != 200:
                    reply = {"error": f"no luck\nwith {self.headers.get('Authorization')}"}
                data = json.dumps(reply).encode()
                self.send_response(code)
                if service.location:
                    self.send_header("Location", service.location)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                data = json.dumps({"data": [{"id": f"{name}-model"} for name in ("lines", "details", "grain")]}).encode()
                self.send_response(200 if self.headers.get("Authorization") == f"Bearer {KEY}" else 401)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_: object) -> None:
                """Quiet."""

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{server.server_port}/v1"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield self
        finally:
            server.shutdown()
            server.server_close()
