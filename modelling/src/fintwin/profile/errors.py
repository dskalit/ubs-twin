"""Errors of the profile builder. The API maps them to HTTP 422 (plan 00 §4)."""

from __future__ import annotations


class ProfileInputError(ValueError):
    """Invalid user input (transactions or questionnaire answers); the message is meant for the user."""
