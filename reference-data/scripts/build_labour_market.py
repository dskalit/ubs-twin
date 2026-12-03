"""Build reference-data/tables/labour_market.csv (plan 02 §5.9).

Sources (all 2025, annual average of monthly values):
- seco_unemployment_canton_2025: FSO/SECO table T 3.3.2.3 (je-d-03.03.02.03), registered unemployed
  and unemployment rate by canton and great region (xlsx, sheet "ab 2014", columns 2025).
- seco_unemployment_report_2025: SECO report "Arbeitslosigkeit in der Schweiz 2025" (PDF), read from
  the text layer with pypdf (extra dependency of this script only: `.venv/bin/pip install pypdf`):
    * rate by age band 15-24 / 25-49 / 50-64 (PDF p. 18, one decimal as published),
    * mean elapsed duration of unemployment in days, total (PDF p. 12, table "F. Alter"; notes only),
    * monthly average inflow into unemployment (PDF p. 9-10, "33 100", rounded to 100 as published).

Rows written
- unemployment_rate: country CH x {all, 15-24, 25-49, 50-64}; 26 cantons and 7 great regions x all.
  Canton x age band is not published by SECO in any table found, so it is left out (fallback: the
  CH row of the age band; plan 02 §6).
- mean_unemployment_duration (months, stat mean, official_derived): CH x all only.
  Little's law: mean completed spell = average registered unemployed / mean monthly inflow.
  SECO's published elapsed duration (188.3 days = 6.2 months, a stock measure) is only quoted in notes.
  Inflows by age band are not published, so no age-band rows.
- monthly_job_loss_hazard (fraction/month, official_derived): CH x all only.
  = monthly inflow into unemployment / employed persons, with employed = labour force - registered
  unemployed and labour force = registered unemployed / unemployment rate (all from the files above).
  Inflows are all new registrations as unemployed (job losses, but also labour-market entrants,
  returns after programmes), so this is an upper bound of the job-loss hazard. By canton or age band
  the inflows are not published in the files used; left out.

Run from the repository root:  .venv/bin/python -I reference-data/scripts/build_labour_market.py
Downloads go to reference-data/raw/<source_id>/ (git-ignored); the output is deterministic.
"""
from __future__ import annotations

import csv
import re
import urllib.request
from pathlib import Path

import openpyxl
import pypdf

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "labour_market.csv"
CANTON_ID = "seco_unemployment_canton_2025"
REPORT_ID = "seco_unemployment_report_2025"
CANTON_URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36341046/master"
REPORT_URL = ("https://www.arbeit.swiss/api/media/fileservice/sdweb-docs-prod-arbeitswiss-files/files/2026/11/"
              "26/e00cf2fa-6044-4e7a-9657-05d0b8cdfd0d.pdf")
PERIOD = "2025"
DAYS_PER_MONTH = 365.25 / 12
AGE_BANDS = ["15-24", "25-49", "50-64"]
COLUMNS = ["geo_level", "geo_code", "age_band", "metric", "stat", "value", "unit", "period", "source_id",
           "quality", "notes"]

# T 3.3.2.3 row label -> (geo_level, geo_code)
GEO = {
    "Total": ("country", "CH"),
    "Genferseeregion": ("region", "CH01"), "Espace Mittelland": ("region", "CH02"),
    "Nordwestschweiz": ("region", "CH03"), "Zürich": ("region", "CH04"), "Ostschweiz": ("region", "CH05"),
    "Zentralschweiz": ("region", "CH06"), "Tessin": ("region", "CH07"),
}
CANTONS = {
    "Waadt": "VD", "Wallis": "VS", "Genf": "GE", "Bern": "BE", "Freiburg": "FR", "Solothurn": "SO",
    "Neuenburg": "NE", "Jura": "JU", "Basel-Stadt": "BS", "Basel-Landschaft": "BL", "Aargau": "AG",
    "Zürich": "ZH", "Glarus": "GL", "Schaffhausen": "SH", "Appenzell A. Rh.": "AR",
    "Appenzell I. Rh.": "AI", "St. Gallen": "SG", "Graubünden": "GR", "Thurgau": "TG", "Luzern": "LU",
    "Uri": "UR", "Schwyz": "SZ", "Obwalden": "OW", "Nidwalden": "NW", "Zug": "ZG", "Tessin": "TI",
}


def download(url: str, source_id: str, name: str) -> Path:
    path = RAW / source_id / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as resp:
            path.write_bytes(resp.read())
    return path


def fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else repr(round(x, 8))


def read_cantons() -> dict[str, tuple[float, float]]:
    """{row label: (annual average unemployed 2025, rate in %)} from sheet 'ab 2014' of T 3.3.2.3."""
    wb = openpyxl.load_workbook(download(CANTON_URL, CANTON_ID, "unemployed_by_canton.xlsx"),
                                read_only=True, data_only=True)
    rows = list(wb["ab 2014"].iter_rows(values_only=True))
    wb.close()
    years = rows[1]
    col = max(i for i, y in enumerate(years) if y == 2025) - 1     # year label sits above "Quote"
    assert rows[2][col].strip() == "Anzahl" and rows[2][col + 1].strip() == "Quote"
    out: dict[str, tuple[float, float]] = {}
    for r in rows[3:]:
        label = r[0]
        if not isinstance(label, str) or not isinstance(r[col], (int, float)):
            continue
        out[" ".join(label.split())] = (float(r[col]), float(r[col + 1]))
    return out


def read_report() -> dict[str, object]:
    path = download(REPORT_URL, REPORT_ID, "arbeitslosigkeit_in_der_schweiz_2025.pdf")
    pages = [(p.extract_text() or "") for p in pypdf.PdfReader(path).pages]
    # the PDF font maps dashes and brackets to private-use code points: drop them ("15-24" reads "1524")
    flat = lambda i: " ".join(re.sub("[\ue000-\uf8ff]", "", pages[i - 1]).split())   # noqa: E731  (1-based page)
    num = r"(\d+(?:,\d+)?)"
    # p. 12: table "F. Alter": "1524 Jahre 99,6 121,8 2549 Jahre 177,1 225,3 5064 Jahre 243,2 321,9"
    p12 = flat(12)
    dur = {}
    for band in AGE_BANDS:
        m = re.search(band.replace("-", "") + rf" Jahre {num} {num}", p12)
        dur[band] = float(m.group(1).replace(",", "."))
    m = re.search(rf"A\. Total Total {num} {num}", p12)
    dur["all"] = float(m.group(1).replace(",", "."))
    # p. 18: "15 bis 24Jährigen eine durchschnittliche Quote von 2,8% ..., 25 bis 49Jährigen bei 3,1% ..., 50 bis 64Jährigen bei 2,5%"
    p18 = flat(18)
    rate = {}
    for band in AGE_BANDS:
        a, b = band.split("-")
        m = re.search(rf"{a} bis {b}\s?Jährigen (?:eine durchschnittliche Quote von|bei) {num}%", p18)
        rate[band] = float(m.group(1).replace(",", ".")) / 100
    # p. 9-10: "monatlichen Durchschnitte der Zugänge und der Abgänge auf 33 100 respek- tive 31 700"
    m = re.search(r"Zugänge und der Abgänge auf (\d+ \d{3}) respek-", flat(9))
    inflow = int(m.group(1).replace(" ", ""))
    return {"duration_days": dur, "rate": rate, "inflow": inflow}


def build() -> list[dict[str, str]]:
    cantons = read_cantons()
    rep = read_report()
    rows: list[dict[str, str]] = []

    def add(level: str, code: str, age: str, metric: str, stat: str, value: float, unit: str,
            source: str, quality: str, notes: str) -> None:
        rows.append({"geo_level": level, "geo_code": code, "age_band": age, "metric": metric, "stat": stat,
                     "value": fmt(value), "unit": unit, "period": PERIOD, "source_id": source,
                     "quality": quality, "notes": notes})

    # unemployment rate by canton / region / CH, all ages
    seen: set[tuple[str, str]] = set()
    for label, (n, r) in cantons.items():
        targets = []
        if label in GEO:
            targets.append(GEO[label])
        if label in CANTONS:
            targets.append(("canton", CANTONS[label]))
        for level, code in targets:
            if (level, code) in seen:
                continue
            seen.add((level, code))
            what = {"country": "Switzerland total", "region": f"great region '{label}'",
                    "canton": f"canton '{label}'"}[level]
            if label == "Zürich" and level == "region":
                what += " (identical to canton ZH)"
            add(level, code, "all", "unemployment_rate", "rate", r / 100, "fraction", CANTON_ID, "official",
                f"SECO/FSO table T 3.3.2.3 (je-d-03.03.02.03) sheet 'ab 2014', {what}, column 'Quote' 2025: "
                f"registered unemployed / labour force (pooled structural survey 2021-2023), annual average "
                f"of monthly values; {r:.4f}% (average unemployed {n:,.0f})")
    expected = {("country", "CH")} | {("region", f"CH0{i}") for i in range(1, 8)} | \
               {("canton", c) for c in CANTONS.values()}
    assert seen == expected, expected ^ seen

    # age bands, CH only
    p_pdf = {"rate": 18}
    for band in AGE_BANDS:
        add("country", "CH", band, "unemployment_rate", "rate", rep["rate"][band], "fraction", REPORT_ID,
            "official", f"SECO report 'Arbeitslosigkeit in der Schweiz 2025', PDF p. {p_pdf['rate']} text: "
            f"rate of the {band} year olds, annual average 2025, published rounded to 0.1 pp "
            f"({rep['rate'][band] * 100:.1f}%); canton x age band not published")
    n, r = cantons["Total"]
    inflow = rep["inflow"]
    elapsed = rep["duration_days"]["all"] / DAYS_PER_MONTH
    add("country", "CH", "all", "mean_unemployment_duration", "mean", n / inflow, "months", REPORT_ID,
        "official_derived",
        f"Little's law (steady state): mean completed spell = stock / monthly inflow = average registered "
        f"unemployed {n:,.0f} (T 3.3.2.3, 2025) / mean monthly inflow into unemployment {inflow:,} "
        f"(SECO report 2025, PDF p. 9-10, rounded to 100). For comparison SECO's published mean elapsed "
        f"duration of the stock is {rep['duration_days']['all']} days = {elapsed:.2f} months (PDF p. 12), "
        "which is not the length of a completed spell; inflows by age band or canton are not published, "
        "so no age-band rows")

    # job-loss hazard CH
    labour_force = n / (r / 100)
    employed = labour_force - n
    hazard = rep["inflow"] / employed
    add("country", "CH", "all", "monthly_job_loss_hazard", "rate", hazard, "fraction/month", REPORT_ID,
        "official_derived",
        f"monthly inflow into unemployment {rep['inflow']:,} (SECO report 2025, PDF p. 9-10, mean of monthly "
        f"inflows 2025, rounded to 100) / employed persons {employed:,.0f} = labour force {labour_force:,.0f} "
        f"(= average registered unemployed {n:,.0f} / rate {r:.4f}%, T 3.3.2.3) minus registered unemployed; "
        "inflows include all new registrations (entrants, returns after programmes), so this is an upper "
        "bound of the job-loss hazard; canton and age band not published")
    return rows


def main() -> None:
    rows = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main()
