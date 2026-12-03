"""CLI: ``python -m fintwin.profile.build_peer_priors`` rebuilds ``modelling/config/peer_priors.json``.

Rebuild whenever ``Data/`` or the category map changes (plan 01 §4).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from fintwin.profile.priors import PEER_PRIORS_PATH, build_peer_priors, write_peer_priors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the empirical-Bayes peer priors from Data/.")
    parser.add_argument("--out", type=Path, default=PEER_PRIORS_PATH, help="output JSON file")
    parser.add_argument("--data-dir", type=Path, default=None, help="folder with the synthetic-*.csv files")
    parser.add_argument("--history-end-month", default=None, help="ignore transactions after this month (YYYY-MM)")
    args = parser.parse_args(argv)
    priors = build_peer_priors(history_end_month=args.history_end_month, data_path=args.data_dir)
    path = write_peer_priors(priors, args.out)
    print(f"wrote {path}: {priors.meta['n_profiles']} profiles, {len(priors.groups)} peer groups")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
