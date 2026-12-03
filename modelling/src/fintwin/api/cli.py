"""Command line interface (plan 05 §3). Milestone M1 provides ``validate-contracts``;
``profile`` and ``run`` arrive with milestones M2 and M6."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fintwin.api.contracts import default_contracts_dir, validate_contracts

NOT_YET = {"profile": "milestone M2 (profile builder)", "run": "milestone M6 (API and CLI)"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fintwin.api.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    vc = sub.add_parser("validate-contracts", help="validate contracts/ schemas, examples and cross references")
    vc.add_argument("--contracts-dir", type=Path, default=None)
    for name in NOT_YET:
        sub.add_parser(name, add_help=False)
    args, _ = parser.parse_known_args(argv)
    if args.command in NOT_YET:
        print(f"'{args.command}' is not implemented yet ({NOT_YET[args.command]}).", file=sys.stderr)
        return 2
    directory = args.contracts_dir or default_contracts_dir()
    errors = validate_contracts(directory)
    for err in errors:
        print(f"ERROR {err}", file=sys.stderr)
    print(f"{len(errors)} error(s) in {directory}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
