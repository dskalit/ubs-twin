"""Canonical JSON and the hashes behind the cache key (plan 05 §2).

``cache_key`` = SHA-256 of the canonical (parsed, normalised) request + the profile content hash + the
package version + a hash of the data the result depends on: ``reference-data/`` (``tables/*.csv|json`` and
``sources.csv``), ``modelling/config/`` (``*.csv|json`` except ``api.json``, server settings do not change
results) and the contracts ``event-catalog.json`` and ``scenario-request.schema.json``. A rebuilt profile
keeps its id, so the id alone is not enough.

The data hashes are computed once per folder and registered with ``catalog.register_cache``: they live as
long as the loaded data (``catalog.clear_caches()`` forgets both), so the key always matches the data the
process actually uses.
"""

from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
from typing import Any

import fintwin
from fintwin.api.settings import CONFIG_DIR
from fintwin.reference import catalog

DATA_SUFFIXES = (".csv", ".json")
NOT_HASHED_CONFIG = ("api.json",)
CONTRACT_FILES = ("event-catalog.json", "scenario-request.schema.json")


def _normalise(doc: Any) -> Any:
    """Integral floats become ints (``seed: 1.0`` and ``seed: 1`` are the same request)."""
    if isinstance(doc, bool):
        return doc
    if isinstance(doc, float) and doc.is_integer():
        return int(doc)
    if isinstance(doc, dict):
        return {k: _normalise(v) for k, v in doc.items()}
    if isinstance(doc, (list, tuple)):
        return [_normalise(v) for v in doc]
    return doc


def canonical_json(doc: Any) -> str:
    """Sorted keys, no whitespace, non-ASCII kept, integral floats as ints: equal documents give equal text."""
    return json.dumps(_normalise(doc), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _files_hash(files: list[Path], root: Path) -> str:
    """SHA-256 over ``relative path`` and bytes of every file (in the given order)."""
    digest = hashlib.sha256()
    for f in files:
        digest.update(f.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(f.read_bytes() + b"\0")
    return digest.hexdigest()


def _data_files(folder: Path, exclude: tuple[str, ...] = ()) -> list[Path]:
    return sorted(f for f in folder.glob("*") if f.is_file() and f.suffix in DATA_SUFFIXES
                  and f.name not in exclude)


@catalog.register_cache
@functools.lru_cache(maxsize=8)
def _reference_hash(directory: str) -> str:
    root = Path(directory)
    return _files_hash(_data_files(root / "tables") + [f for f in [root / "sources.csv"] if f.is_file()], root)


@catalog.register_cache
@functools.lru_cache(maxsize=8)
def _config_hash(directory: str) -> str:
    root = Path(directory)
    return _files_hash(_data_files(root, NOT_HASHED_CONFIG), root)


@catalog.register_cache
@functools.lru_cache(maxsize=8)
def _contracts_hash(directory: str) -> str:
    root = Path(directory)
    return _files_hash([root / name for name in CONTRACT_FILES if (root / name).is_file()], root)


def reference_data_hash() -> str:
    """SHA-256 of ``reference-data/tables/*.csv|json`` and ``sources.csv`` (plan 05 §2, /health)."""
    return _reference_hash(str(catalog.reference_dir()))


def config_hash() -> str:
    """SHA-256 of ``modelling/config/*.csv|json`` without ``api.json``."""
    return _config_hash(str(CONFIG_DIR))


def contracts_hash() -> str:
    """SHA-256 of the contract files that decide how a request is read (event catalogue, request schema)."""
    return _contracts_hash(str(catalog.repo_root() / "contracts"))


def profile_hash(profile_doc: dict[str, Any]) -> str:
    """Content hash of a profile document."""
    return sha256_text(canonical_json(profile_doc))


def cache_key(request: dict[str, Any], profile_content_hash: str) -> str:
    """Key of ``results/<key>.json``; ``request`` is the parsed, normalised request."""
    parts = [canonical_json(request), profile_content_hash, fintwin.__version__, reference_data_hash(),
             config_hash(), contracts_hash()]
    return sha256_text("\n".join(parts))
