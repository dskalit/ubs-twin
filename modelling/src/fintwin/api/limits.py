"""Request size limits (plan 05 §2): a body above the limit is answered with 413 before the endpoint runs.

Checked twice: against ``Content-Length`` before anything is read, and while the body streams in (a client
may omit or understate the header).
"""

from __future__ import annotations

from collections.abc import Callable

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fintwin.api.errors import ApiError

UPLOAD_PATH = "/profiles/upload"
#: multipart framing and the small fields around the two files
MULTIPART_OVERHEAD = 64 * 1024


def too_large(limit: int) -> ApiError:
    return ApiError("INVALID_REQUEST", f"the request body is larger than {limit} bytes", {"limit_bytes": limit},
                    status=413)


class BodyLimitMiddleware:
    """Pure ASGI middleware. ``limit_for(path)`` gives the byte limit of a POST path."""

    def __init__(self, app: ASGIApp, limit_for: Callable[[str], int]) -> None:
        self.app = app
        self.limit_for = limit_for

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope["path"])
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            await JSONResponse(too_large(limit).body(), status_code=413)(scope, receive, send)
            return
        received = 0

        async def counting() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise too_large(limit)
            return message

        await self.app(scope, counting, send)
