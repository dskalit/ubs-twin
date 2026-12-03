"""File caches under ``modelling/.cache/`` (plan 05 §2): ``profiles/<profile_id>.json`` and
``results/<key>.json``. Writes are atomic (temp file + rename), so concurrent requests never read half a file."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from fintwin.api.errors import not_found

ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class ProfileStore:
    """Built profiles as JSON documents (``Profile.to_json_dict()``)."""

    def __init__(self, cache_dir: Path) -> None:
        self.dir = cache_dir / "profiles"

    def _path(self, profile_id: str) -> Path:
        if not ID_RE.fullmatch(profile_id):
            raise not_found(f"profile {profile_id!r} not found", profile_id=profile_id)
        return self.dir / f"{profile_id}.json"

    def save(self, profile_id: str, document: dict[str, Any]) -> None:
        _write_atomic(self._path(profile_id), json.dumps(document, ensure_ascii=False).encode("utf-8"))

    def load(self, profile_id: str) -> dict[str, Any]:
        path = self._path(profile_id)
        if not path.is_file():
            raise not_found(f"profile {profile_id!r} not found; build it first with POST /profiles/dataset/{{id}} or "
                            "POST /profiles/upload", profile_id=profile_id)
        return json.loads(path.read_text(encoding="utf-8"))


class ResultCache:
    """Serialised ``ScenarioResult`` bytes by cache key."""

    def __init__(self, cache_dir: Path) -> None:
        self.dir = cache_dir / "results"

    def get(self, key: str) -> bytes | None:
        path = self.dir / f"{key}.json"
        return path.read_bytes() if path.is_file() else None

    def put(self, key: str, data: bytes) -> None:
        _write_atomic(self.dir / f"{key}.json", data)
