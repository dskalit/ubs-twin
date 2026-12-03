"""Run the pragmatiq synthetic generator with our world settings.

Run it with the interpreter of the isolated pragmatiq environment, not the project one:

    .venv-pragmatiq/bin/python -I generate_pragmatiq.py            # -> raw/pragmatiq/
    .venv-pragmatiq/bin/python -I generate_pragmatiq.py --n-users 500 --out raw/pragmatiq-small

Settings live in pragmatiq_world.json; README.md explains each choice. The generator is
deterministic for a given seed and pyarrow version.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pragmatiq.data.synthetic import WorldConfig, generate

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=str(HERE / "pragmatiq_world.json"))
    parser.add_argument("--out", default=str(HERE / "raw" / "pragmatiq"))
    parser.add_argument("--n-users", type=int, help="override n_users from the config")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    settings = json.loads(Path(args.config).read_text())
    if args.n_users is not None:
        settings["n_users"] = args.n_users
    manifest = generate(WorldConfig.from_dict(settings), args.out, n_workers=args.workers, write_report=False)
    print(json.dumps({k: manifest[k] for k in ("n_users", "n_events", "elapsed_sec")}, indent=2))


if __name__ == "__main__":
    main()
