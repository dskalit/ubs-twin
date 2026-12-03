"""Build reference-data/tables/macro.csv (plan 02 §5.8).

Sources (rows in reference-data/sources.csv):
  fso_cpi_2025               FSO CPI, total index on all bases (cc-d-05.02.08), sheet Index_y, column '%'
  fso_wage_index_2025        FSO Swiss wage index 1993=100 (je-d-03.04.03.00.04), sheet T1.93, nominal TOTAL change
  snb_policy_rate_2025       SNB data portal cube snbgwdzid, item LZ (SNB policy rate, daily)
  snb_money_market_2025      SNB data portal cube zimoma, item SARON (monthly)
  snb_product_rates_2025     SNB data portal cube zikrepro, D0=M (mean value), D1=S1 (savings deposits, monthly)
  bwo_reference_rate_2025    Federal Office for Housing: history of the mortgage reference rate (web page table)
  pictet_swiss_shares_bonds_2025  Pictet Wealth Management, 'The long-term performance of Swiss equities and
                             bonds (1926-2024)', Table 1 (published summary statistics; no index data used)

Usage:  .venv/bin/python -I reference-data/scripts/build_macro.py [--download]
--download fetches the raw files into reference-data/raw/<source_id>/ (git-ignored); without it the script
only reads raw/. Output is deterministic for given raw files. Units: fraction/year (percent / 100).
History rows: period YYYY, stat value. Projection rows: period long_run, stats mean and sd (sample sd,
ddof=1) of the yearly history values in the window given in notes.
"""

from __future__ import annotations

import csv
import html
import json
import math
import re
import statistics
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "macro.csv"

FIRST_YEAR = 2000          # first history year written for every series where data exist
LAST_YEAR = 2025           # last complete calendar year at retrieval (2026-12-03)

DOWNLOADS = {
    "pictet_swiss_shares_bonds_2025/performance_swiss_shares_and_bonds_en.pdf": None,  # set below
    "fso_cpi_2025/cc-d-05.02.08.xlsx":
        "https://dam-api.bfs.admin.ch/hub/api/dam/assets/37071043/master",
    "fso_wage_index_2025/je-d-03.04.03.00.04.xlsx":
        "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36506601/master",
    "snb_policy_rate_2025/snbgwdzid.csv": "https://data.snb.ch/api/cube/snbgwdzid/data/csv/en",
    "snb_money_market_2025/zimoma.csv": "https://data.snb.ch/api/cube/zimoma/data/csv/en",
    "snb_product_rates_2025/zikrepro.csv": "https://data.snb.ch/api/cube/zikrepro/data/csv/en",
    "bwo_reference_rate_2025/page.html":
        "https://www.bwo.admin.ch/de/entwicklung-referenzzinssatz-und-durchschnittszinssatz",
}

PICTET_PDF = RAW / "pictet_swiss_shares_bonds_2025/performance_swiss_shares_and_bonds_en.pdf"
PICTET_URL = ("https://www.pictet.com/content/dam/www/documents/publications/shares-and-bonds-in-switzerland/2025/"
              "PWM_Performance-Swiss-shares-and-bonds-EN.pdf")

COLUMNS = ["series", "metric", "stat", "value", "unit", "period", "source_id", "quality", "notes"]


def download() -> None:
    DOWNLOADS["pictet_swiss_shares_bonds_2025/performance_swiss_shares_and_bonds_en.pdf"] = PICTET_URL
    for rel, url in DOWNLOADS.items():
        dest = RAW / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "reference-data-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            dest.write_bytes(resp.read())


def cpi_yearly() -> dict[int, float]:
    wb = openpyxl.load_workbook(RAW / "fso_cpi_2025/cc-d-05.02.08.xlsx", read_only=True, data_only=True)
    out: dict[int, float] = {}
    for row in wb["Index_y"].iter_rows(min_row=5, values_only=True):
        year, change = row[0], row[12]
        if isinstance(year, int) and isinstance(change, (int, float)):
            out[year] = float(change)
    return out


def wage_yearly() -> dict[int, float]:
    wb = openpyxl.load_workbook(RAW / "fso_wage_index_2025/je-d-03.04.03.00.04.xlsx", read_only=True,
                                data_only=True)
    rows = list(wb["T1.93"].iter_rows(values_only=True))
    header = rows[14]                     # 'Veränderung in % gegenüber Vorjahr' year header
    total = rows[15]                      # TOTAL row of the change block
    assert str(total[2]).strip() == "TOTAL" and str(total[22]).strip() == "TOTAL", total
    out: dict[int, float] = {}
    for col, label in enumerate(header):
        if col in (0, 1, 2, 20, 21, 22) or label is None:
            continue
        year = int(str(label).strip())
        out[year] = float(total[col])
    return out


def snb_csv(path: Path, keys: tuple[str, ...]) -> list[tuple[str, float]]:
    """Rows (date, value) of an SNB cube CSV whose dimension columns equal `keys`."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith('"Date"'))
    out = []
    for rec in csv.reader(lines[start + 1:], delimiter=";"):
        if not rec or rec[-1] == "":
            continue
        if tuple(rec[1:-1]) == keys:
            out.append((rec[0], float(rec[-1])))
    return out


def annual_mean(obs: list[tuple[str, float]], full_years_only_from: int | None = None) -> dict[int, float]:
    by_year: dict[int, list[float]] = defaultdict(list)
    for date, val in obs:
        by_year[int(date[:4])].append(val)
    return {y: statistics.fmean(v) for y, v in sorted(by_year.items())
            if full_years_only_from is None or y >= full_years_only_from}


def reference_rate_year_end() -> dict[int, tuple[float, str]]:
    """Mortgage reference rate in force on 31 Dec of each year: (percent, publication date)."""
    page = (RAW / "bwo_reference_rate_2025/page.html").read_text(encoding="utf-8")
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    arr = json.loads(m.group(1))

    def res(x):
        if not isinstance(x, int):
            return x
        v = arr[x]
        if isinstance(v, list):
            if v and isinstance(v[0], str) and v[0] in ("Reactive", "ShallowReactive", "Ref", "ShallowRef"):
                return res(v[1])
            return [res(y) for y in v]
        if isinstance(v, dict):
            return {k: res(y) for k, y in v.items()}
        return v

    def text(o) -> str:
        if isinstance(o, str):
            return o
        if isinstance(o, list):
            return " ".join(text(x) for x in o)
        if isinstance(o, dict):
            return " ".join(text(v) for k, v in o.items() if k in ("text", "cellContent", "content", "children"))
        return ""

    rows = []
    for i, v in enumerate(arr):
        if isinstance(v, dict) and "bodyRows" in v:
            for r in res(i)["bodyRows"]:
                s = html.unescape(re.sub(r"<[^>]+>", "", text(r)))
                mm = re.match(r"\s*([\d,]+) %\s*\*?\s+(\d\d)\.(\d\d)\.(\d{4})", s)
                if mm:
                    rate = float(mm.group(1).replace(",", "."))
                    rows.append((f"{mm.group(4)}-{mm.group(3)}-{mm.group(2)}", rate))
    rows.sort()
    out: dict[int, tuple[float, str]] = {}
    for date, rate in rows:                 # later publications in a year overwrite earlier ones
        out[int(date[:4])] = (rate, date)
    return out


def history_and_long_run(series: str, values: dict[int, float], source_id: str, quality: str,
                         hist_note: str, first: int, lr_note: str, long_run_source: dict[int, float] | None = None,
                         lr_source_id: str | None = None) -> list[dict]:
    rows = []
    for year in range(first, LAST_YEAR + 1):
        if year in values:
            rows.append(dict(series=series, metric="annual_rate", stat="value", value=round(values[year] / 100, 8),
                             unit="fraction/year", period=str(year), source_id=source_id, quality=quality,
                             notes=hist_note))
    lr_values = long_run_source if long_run_source is not None else values
    window = [lr_values[y] / 100 for y in range(first, LAST_YEAR + 1) if y in lr_values]
    years = [y for y in range(first, LAST_YEAR + 1) if y in lr_values]
    win = f"history window {years[0]}-{years[-1]} ({len(years)} yearly values); {lr_note}"
    for stat, val in (("mean", statistics.fmean(window)), ("sd", statistics.stdev(window))):
        rows.append(dict(series=series, metric="annual_rate", stat=stat, value=round(val, 8),
                         unit="fraction/year", period="long_run", source_id=lr_source_id or source_id,
                         quality="official_derived",
                         notes=f"{stat} of yearly values ({'sample sd, ddof=1' if stat == 'sd' else 'arithmetic'}); {win}"))
    return rows


# Pictet Table 1 (nominal, 1926-2024), transcribed by hand; main() checks the figures against the PDF text.
PICTET = dict(window="1926-2024", mean_shares=0.095, mean_bonds=0.041, sd_shares=0.199, sd_bonds=0.039,
              corr=0.280)
PORTFOLIOS = {"portfolio_return_low": 0.25, "portfolio_return_medium": 0.50, "portfolio_return_high": 0.80}


def check_pictet() -> None:
    import pypdf
    text = " ".join(p.extract_text() for p in pypdf.PdfReader(PICTET_PDF).pages[2:3])
    text = re.sub(r"\s+", " ", text)
    for needle in ("Arithmetic average 9.5% 4.1% 7.4% 2.2%", "Standard deviation 19.9% 3.9% 19.6% 5.2%",
                   "Correlation 28.0% 29.0%", "1926-2024"):
        assert needle in text, f"Pictet figure not found: {needle}"


def portfolio_rows() -> list[dict]:
    check_pictet()
    P = PICTET
    rows = []
    for series, w in PORTFOLIOS.items():
        mean = w * P["mean_shares"] + (1 - w) * P["mean_bonds"]
        var = ((w * P["sd_shares"]) ** 2 + ((1 - w) * P["sd_bonds"]) ** 2
               + 2 * w * (1 - w) * P["corr"] * P["sd_shares"] * P["sd_bonds"])
        mix = f"{round(w * 100)}% Swiss equities / {round((1 - w) * 100)}% Swiss bonds, rebalanced annually (assumption)"
        base = (f"Pictet Wealth Management 'The long-term performance of Swiss equities and bonds (1926-2024)', Table 1, "
                f"nominal returns in CHF, window {P['window']} (99 years), published Feb 2025; inputs: arithmetic mean "
                f"shares {P['mean_shares']:.1%} bonds {P['mean_bonds']:.1%}, standard deviation shares {P['sd_shares']:.1%} "
                f"bonds {P['sd_bonds']:.1%}, correlation (nominal) {P['corr']:.1%}; portfolio {mix}; gross of fees and taxes; "
                f"past performance, one historical window")
        rows.append(dict(series=series, metric="annual_rate", stat="mean", value=round(mean, 8), unit="fraction/year",
                         period="long_run", source_id="pictet_swiss_shares_bonds_2025", quality="estimate",
                         notes=f"mean = w*mean_shares + (1-w)*mean_bonds with w={w}; {base}"))
        rows.append(dict(series=series, metric="annual_rate", stat="sd", value=round(math.sqrt(var), 8),
                         unit="fraction/year", period="long_run", source_id="pictet_swiss_shares_bonds_2025",
                         quality="estimate",
                         notes=(f"sd = sqrt(w^2 sd_s^2 + (1-w)^2 sd_b^2 + 2 w (1-w) rho sd_s sd_b) with w={w}; {base}")))
    return rows


def build() -> list[dict]:
    rows: list[dict] = []
    rows += history_and_long_run(
        "cpi_inflation", cpi_yearly(), "fso_cpi_2025", "official",
        "FSO cc-d-05.02.08 sheet Index_y column '%' (average annual inflation, change of annual average CPI)",
        FIRST_YEAR, "source FSO cc-d-05.02.08 sheet Index_y")
    rows += history_and_long_run(
        "nominal_wage_growth", wage_yearly(), "fso_wage_index_2025", "official",
        "FSO je-d-03.04.03.00.04 sheet T1.93 nominal wage index TOTAL, change in % vs previous year "
        "(NOGA02 to 2010, NOGA08 from 2011)",
        FIRST_YEAR, "source FSO je-d-03.04.03.00.04 sheet T1.93 TOTAL")

    policy = annual_mean(snb_csv(RAW / "snb_policy_rate_2025/snbgwdzid.csv", ("LZ",)), full_years_only_from=2020)
    saron = annual_mean(snb_csv(RAW / "snb_money_market_2025/zimoma.csv", ("SARON",)))
    rows += history_and_long_run(
        "snb_policy_rate", policy, "snb_policy_rate_2025", "official_derived",
        "annual mean of the daily SNB policy rate (cube snbgwdzid item LZ); policy rate exists since 2019-06-13, "
        "first full year 2020",
        FIRST_YEAR,
        "PROXY: annual mean of the 12 monthly SARON values (SNB cube zimoma item SARON) because the policy "
        "rate exists only since 2019-06 (before 2019 the SNB targeted 3M CHF Libor); SARON tracks the policy rate",
        long_run_source={y: v for y, v in saron.items() if y <= LAST_YEAR}, lr_source_id="snb_money_market_2025")

    ref = reference_rate_year_end()
    rows += history_and_long_run(
        "mortgage_reference_rate", {y: r for y, (r, _) in ref.items()}, "bwo_reference_rate_2025", "official",
        "BWO table 'Entwicklung Referenzzinssatz': rate in force on 31 Dec (last publication of the year); "
        "published since 2008-09-10",
        FIRST_YEAR, "source BWO reference-rate table; window starts with first full year after introduction",
        long_run_source={y: r for y, (r, _) in ref.items() if y >= 2009})
    # notes per history row: add the publication date
    for r in rows:
        if r["series"] == "mortgage_reference_rate" and r["stat"] == "value":
            r["notes"] += f"; in force since {ref[int(r['period'])][1]}"

    savings = annual_mean(snb_csv(RAW / "snb_product_rates_2025/zikrepro.csv", ("M", "S1")))
    rows += history_and_long_run(
        "savings_deposit_rate", savings, "snb_product_rates_2025", "official_derived",
        "annual mean of the 12 monthly values, SNB cube zikrepro D0=M (mean value) D1=S1 (private clients, "
        "savings deposits)",
        FIRST_YEAR, "source SNB cube zikrepro M/S1")
    rows += portfolio_rows()
    return rows


def main() -> None:
    if "--download" in sys.argv:
        download()
    rows = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main()
