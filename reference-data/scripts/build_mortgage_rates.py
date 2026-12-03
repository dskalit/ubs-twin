"""Build reference-data/tables/mortgage_rates.csv (plan 02 §5.11).

Source (row in reference-data/sources.csv): snb_mortgage_rates_2026 = SNB data portal cube `zikrepro`
(interest rates on customer products of banks), monthly, percent per year.

  product    SNB dimension D1                                          history
  saron      SARJOBD  mortgages linked to SARON, unlimited maturity    2021-01 ...
  fixed_5y   50       fixed-rate mortgages, maturity 5 years           2007-12 ...
  fixed_10y  10       fixed-rate mortgages, maturity 10 years          2007-12 ...

Statistics: D0 = M (mean value) -> stat `mean`; D0 = 05Q (median) -> stat `median`. The rate is divided by
100 (fraction/year). Nothing is imputed: months without a value are left out.

Usage:  .venv/bin/python -I reference-data/scripts/build_mortgage_rates.py [--download]
"""

from __future__ import annotations

import csv
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "snb_mortgage_rates_2026"
RAW = ROOT / "raw" / SRC / "zikrepro.csv"
URL = "https://data.snb.ch/api/cube/zikrepro/data/csv/en"
OUT = ROOT / "tables" / "mortgage_rates.csv"

COLUMNS = ["product", "metric", "stat", "value", "unit", "period", "source_id", "quality", "notes"]
PRODUCTS = {
    "saron": ("SARJOBD", "mortgages linked to SARON (SNB label 'With SARON-linked rates', maturity 'Unlimited')"),
    "fixed_5y": ("50", "fixed-rate mortgages, maturity 5 years (SNB label 'With fixed interest rates', maturity '5')"),
    "fixed_10y": ("10", "fixed-rate mortgages, maturity 10 years (SNB label 'With fixed interest rates', maturity '10')"),
}
STATS = {"M": ("mean", "mean value"), "05Q": ("median", "median")}


def download() -> None:
    RAW.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(URL, headers={"User-Agent": "reference-data-build/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        RAW.write_bytes(resp.read())


def main() -> None:
    if "--download" in sys.argv:
        download()
    lines = RAW.read_text(encoding="utf-8-sig").splitlines()
    pub = next(ln for ln in lines if ln.startswith('"PublishingDate"')).split(";")[1].strip('"')
    start = next(i for i, ln in enumerate(lines) if ln.startswith('"Date"'))
    wanted = {(d0, code): (product, d0) for product, (code, _) in PRODUCTS.items() for d0 in STATS}
    rows = []
    for rec in csv.reader(lines[start + 1:], delimiter=";"):
        if len(rec) != 4 or rec[3] == "":
            continue
        date, d0, d1, val = rec
        hit = wanted.get((d0, d1))
        if hit is None:
            continue
        product, _ = hit
        stat, label = STATS[d0]
        note = (f"SNB cube zikrepro, D0={d0} ({label}), D1={d1}: {PRODUCTS[product][1]}; month {date}; published "
                f"value {val} percent per year divided by 100; bank customer interest rates, cube publishing date {pub}")
        rows.append([product, "rate", stat, f"{float(val) / 100:.6f}", "fraction/year", date, SRC, "official", note])
    rows.sort(key=lambda r: (r[0], r[2], r[5]))
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(rows)
    print(f"{len(rows)} rows -> {OUT}")


if __name__ == "__main__":
    main()
