"""Errors of the scenario engine; the API maps them to HTTP 422 (plan 00 §4)."""

from __future__ import annotations


class ScenarioError(ValueError):
    """Invalid scenario input with a message a user can understand."""


class RequestError(ScenarioError):
    """The request (tree, events, parameters) is invalid. ``code`` is the API error code."""

    def __init__(self, message: str, code: str = "INVALID_REQUEST") -> None:
        super().__init__(message)
        self.code = code
