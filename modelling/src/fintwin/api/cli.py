"""Command line interface (plan 05 §3)::

    python -m fintwin.api.cli profile --dataset P00001 [--answers answers.json] --out profile.json
    python -m fintwin.api.cli profile --upload tx.csv --answers answers.json --out profile.json
    python -m fintwin.api.cli run --request request.json --out result.json
    python -m fintwin.api.cli validate-contracts

Exit codes: 0 success, 1 contract validation errors, 2 invalid input (message on stderr). ``profile`` and
``run`` use the same code and the same caches (``modelling/.cache/``) as the API, so a result written by the
CLI is byte-identical to the response of ``POST /scenarios/run``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from fintwin.api.contracts import default_contracts_dir, validate_contracts
from fintwin.api.errors import ApiError, from_exception
from fintwin.api.service import Service, get_scenario_runner, parse_json_bytes
from fintwin.api.settings import load_settings
from fintwin.profile.ingest import list_profile_ids


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m fintwin.api.cli")
    parser.add_argument("--cache-dir", type=Path, default=None,
                        help="cache folder (default: modelling/.cache or $FINTWIN_CACHE_DIR)")
    sub = parser.add_subparsers(dest="command", required=True)
    profile = sub.add_parser("profile", help="build a profile from a synthetic user or an uploaded ledger")
    source = profile.add_mutually_exclusive_group(required=True)
    source.add_argument("--dataset", metavar="PROFILE_ID", help="synthetic profile id of Data/, e.g. P00001")
    source.add_argument("--upload", type=Path, metavar="FILE", help="transactions as CSV or JSON rows")
    profile.add_argument("--answers", type=Path, help="questionnaire answers JSON (required with --upload)")
    profile.add_argument("--as-of-date", help="reference date YYYY-MM-DD for --upload (default: last transaction)")
    profile.add_argument("--out", type=Path, required=True)
    run = sub.add_parser("run", help="run a scenario request")
    run.add_argument("--request", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    vc = sub.add_parser("validate-contracts", help="validate contracts/ schemas, examples and cross references")
    vc.add_argument("--contracts-dir", type=Path, default=None)
    return parser


def _read(path: Path, what: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ApiError("INVALID_REQUEST", f"cannot read {what} {path}: {exc.strerror}") from exc


def _profile(service: Service, args: argparse.Namespace) -> Path:
    answers = parse_json_bytes(_read(args.answers, "answers"), "the answers file") if args.answers else None
    if args.dataset:
        document = service.build_dataset(args.dataset, answers)
    else:
        if answers is None:
            raise ApiError("INVALID_REQUEST", "--upload needs --answers")
        document = service.build_upload(_read(args.upload, "transactions"), args.upload.name, answers,
                                        args.as_of_date)
    args.out.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return args.out


def _run(service: Service, args: argparse.Namespace) -> Path:
    doc = parse_json_bytes(_read(args.request, "request"), "the request file")
    profile_id = doc.get("profile_id") if isinstance(doc, dict) else None
    if isinstance(profile_id, str) and profile_id in list_profile_ids():
        try:
            service.profile(profile_id)
        except ApiError:  # a synthetic user that is not built yet: build it on the fly
            service.build_dataset(profile_id, None)
    data, _, _ = service.run_scenario(doc, get_scenario_runner())
    args.out.write_bytes(data)
    return args.out


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "validate-contracts":
        directory = args.contracts_dir or default_contracts_dir()
        errors = validate_contracts(directory)
        for err in errors:
            print(f"ERROR {err}", file=sys.stderr)
        print(f"{len(errors)} error(s) in {directory}")
        return 1 if errors else 0
    service = Service(load_settings(args.cache_dir))
    try:
        out = _profile(service, args) if args.command == "profile" else _run(service, args)
    except Exception as exc:
        error = from_exception(exc)
        if error is None:
            raise
        print(f"ERROR {error.code}: {error.message}", file=sys.stderr)
        return 2
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
