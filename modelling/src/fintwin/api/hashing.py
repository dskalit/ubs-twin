"""Canonical JSON and the hashes behind the cache key (plan 05 §2).

``cache_key`` = SHA-256 of the canonical request JSON + the profile content hash + the package version +
a hash of ``reference-data/`` (``tables/`` and ``sources.csv``) and ``modelling/config/``. A rebuilt
profile keeps its id, so the id alone is not enough.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

import fintwin
from fintwin.api.settings import CONFIG_DIR
from fintwin.reference import catalog

_LOCK = threading.Lock()
_MEMO: dict[tuple, str] = {}


def canonical_json(doc: Any) -> str:
    """Sorted keys, no whitespace, non-ASCII kept: the same document always gives the same text."""
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _files_hash(files: list[Path], root: Path) -> str:
    """SHA-256 over ``relative path`` and bytes of every file; memoised on (path, mtime, size)."""
    signature = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files)
    with _LOCK:
        if signature in _MEMO:
            return _MEMO[signature]
    digest = hashlib.sha256()
    for f in files:
        digest.update(f.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(f.read_bytes() + b"\0")
    with _LOCK:
        _MEMO[signature] = digest.hexdigest()
    return digest.hexdigest()


def reference_data_hash() -> str:
    """SHA-256 of every file in ``reference-data/tables/`` and of ``sources.csv`` (plan 05 §2, /health)."""
    root = catalog.reference_dir()
    files = sorted((root / "tables").glob("*")) + [root / "sources.csv"]
    return _files_hash([f for f in files if f.is_file()], root)


def config_hash() -> str:
    """SHA-256 of every file in ``modelling/config/``."""
    return _files_hash(sorted(f for f in CONFIG_DIR.rglob("*") if f.is_file()), CONFIG_DIR)


def profile_hash(profile_doc: dict[str, Any]) -> str:
    """Content hash of a profile document."""
    return sha256_text(canonical_json(profile_doc))


def cache_key(request: dict[str, Any], profile_content_hash: str) -> str:
    """Key of ``results/<key>.json``."""
    parts = [canonical_json(request), profile_content_hash, fintwin.__version__, reference_data_hash(),
             config_hash()]
    return sha256_text("\n".join(parts))
