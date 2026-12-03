"""API errors and their mapping to ``contracts/error.schema.json`` bodies (plan 05 §2)."""

from __future__ import annotations

import re
from typing import Any

from fintwin.engine.errors import RequestError, ScenarioError
from fintwin.profile.errors import ProfileInputError

ERROR_CODES = ("BAD_JSON", "NOT_FOUND", "INVALID_REQUEST", "INVALID_PARAMS", "UNKNOWN_TEMPLATE",
               "TOO_MANY_BRANCHES", "PROFILE_INPUT_ERROR", "INTERNAL_ERROR")
STATUS = {"BAD_JSON": 400, "NOT_FOUND": 404, "INTERNAL_ERROR": 500}  # everything else: 422


class ApiError(Exception):
    """An error answered with ``{"error": {code, message, details}}`` and ``status``."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None,
                 status: int | None = None) -> None:
        super().__init__(message)
        if code not in ERROR_CODES:
            raise ValueError(f"unknown API error code {code!r}")
        self.code = code
        self.message = message
        self.details = details or {}
        self.status = status or STATUS.get(code, 422)

    def with_details(self, **details: Any) -> ApiError:
        self.details = {**self.details, **details}
        return self

    def body(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


def not_found(message: str, **details: Any) -> ApiError:
    return ApiError("NOT_FOUND", message, details)


_WHERE = (("node_id", re.compile(r"\bnode '([^']+)'")), ("event_id", re.compile(r"\bevent '([^']+)'")),
          ("param", re.compile(r"\bparameter '([^']+)'")), ("template", re.compile(r"\btemplate '([^']+)'")))


def from_exception(exc: Exception) -> ApiError | None:
    """Map the user-input errors of the model to HTTP 422; ``None`` for everything else (a bug: 500).

    Engine ``RequestError`` codes pass through when the contract knows them; others (e.g.
    ``START_BEFORE_PROFILE``) become ``INVALID_REQUEST`` with the engine code in ``details.reason``.
    """
    if isinstance(exc, ApiError):
        return exc
    if isinstance(exc, RequestError):
        details: dict[str, Any] = {key: m.group(1) for key, rx in _WHERE if (m := rx.search(str(exc)))}
        code = exc.code
        if code not in ERROR_CODES:
            details["reason"] = code
            code = "INVALID_REQUEST"
        return ApiError(code, str(exc), details)
    if isinstance(exc, ProfileInputError):
        return ApiError("PROFILE_INPUT_ERROR", str(exc))
    if isinstance(exc, ScenarioError):
        return ApiError("INVALID_REQUEST", str(exc))
    return None
