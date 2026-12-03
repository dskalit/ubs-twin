"""Minimal ``multipart/form-data`` reader (standard library only).

FastAPI's own form parsing needs the ``python-multipart`` package, which is not one of the pinned
dependencies (plan 00 §4). The upload endpoint only needs named parts with a filename and bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.parser import BytesParser

from fintwin.api.errors import ApiError


@dataclass(frozen=True)
class Part:
    name: str
    filename: str | None
    data: bytes


def parse_multipart(content_type: str, body: bytes) -> dict[str, Part]:
    """Parts of a ``multipart/form-data`` body by field name (last one wins)."""
    if not content_type.lower().startswith("multipart/form-data") or "boundary=" not in content_type.lower():
        raise ApiError("INVALID_REQUEST", "expected a multipart/form-data body with the fields 'transactions' "
                       "and 'answers'")
    message = BytesParser(policy=policy.HTTP).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body)
    if not message.is_multipart():
        raise ApiError("INVALID_REQUEST", "malformed multipart body")
    parts: dict[str, Part] = {}
    for item in message.iter_parts():
        name = item.get_param("name", header="content-disposition")
        if not name:
            continue
        parts[str(name)] = Part(str(name), item.get_filename(), item.get_payload(decode=True) or b"")
    return parts
