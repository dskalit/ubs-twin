"""A tiny ASGI test client (no httpx needed): ``Client(app).get(path)`` / ``.post(path, content=...)``.

FastAPI's ``TestClient`` requires ``httpx``, which is not a pinned dependency (plans/00-overview.md §4);
adding it needs a decision-log entry. This helper drives the same ASGI app in-process.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode


@dataclass
class Response:
    status_code: int
    headers: dict[str, str]
    content: bytes

    def json(self) -> Any:
        return json.loads(self.content)


class Client:
    def __init__(self, app: Any) -> None:
        self.app = app

    def request(self, method: str, path: str, *, params: dict[str, str] | None = None, content: bytes = b"",
                headers: dict[str, str] | None = None) -> Response:
        return asyncio.run(self._call(method, path, params, content, headers or {}))

    async def _call(self, method: str, path: str, params: dict[str, str] | None, content: bytes,
                    headers: dict[str, str]) -> Response:
        raw_headers = [(b"host", b"testserver"), (b"content-length", str(len(content)).encode())]
        raw_headers += [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                 "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "",
                 "query_string": urlencode(params or {}).encode(), "headers": raw_headers,
                 "client": ("testclient", 50000), "server": ("testserver", 80)}
        sent = False
        status, out_headers, chunks = 0, {}, []

        async def receive() -> dict:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": content, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                out_headers.update({k.decode().lower(): v.decode() for k, v in message["headers"]})
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await self.app(scope, receive, send)
        return Response(status, out_headers, b"".join(chunks))

    def get(self, path: str, **kw: Any) -> Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw: Any) -> Response:
        return self.request("POST", path, **kw)

    def options(self, path: str, **kw: Any) -> Response:
        return self.request("OPTIONS", path, **kw)


def multipart(fields: dict[str, tuple[str | None, bytes]]) -> tuple[bytes, dict[str, str]]:
    """Body and headers of a multipart/form-data request; fields map to ``(filename or None, bytes)``."""
    boundary = uuid.uuid4().hex
    body = b""
    for name, (filename, data) in fields.items():
        disposition = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
        body += (f"--{boundary}\r\nContent-Disposition: {disposition}\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return body, {"content-type": f"multipart/form-data; boundary={boundary}"}
