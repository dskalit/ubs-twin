"""Build reference-data/tables/income_tax.csv from the ESTV publication
"Steuerbelastung in den Kantonshauptorten 2018" (raw/estv_tax_burden_kh_2018/kh2018.xlsx).

Run from anywhere with the isolated interpreter:  .venv/bin/python -I reference-data/scripts/build_income_tax.py

For every household the workbook has a block "Steuerbelastung in Franken" with one row per cantonal
capital (canton + commune + church + personal tax) and one row "Direkte Bundessteuer" (federal tax),
both over the gross-income grid. Effective rate = (cantonal block + federal row) / gross income.
Deterministic; reads only the xlsx.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw" / "estv_tax_burden_kh_2018" / "kh2018.xlsx"
OUT = ROOT / "tables" / "income_tax.csv"
SOURCE_ID = "estv_tax_burden_kh_2018"

# household -> (sheet, printed pages in the ESTV publication, description)
HOUSEHOLDS = {
    "single": ("Seiten 10-11", "pp. 10-11", "Lediger (single, employed, own household)"),
    "married_no_children": ("Seite 14-15", "pp. 14-15", "Verheirateter ohne Kinder (married, one earner, no children)"),
    "married_2_children": ("Seite 20-21", "pp. 20-21", "Verheirateter mit 2 Kindern (married, one earner, 2 children)"),
}

# capital name as printed in the workbook -> (canton code, capital named in notes)
CAPITALS = {
    "Zürich": ("ZH", "Zürich"), "Bern": ("BE", "Bern"), "Luzern": ("LU", "Luzern"), "Altdorf": ("UR", "Altdorf"),
    "Schwyz": ("SZ", "Schwyz"), "Sarnen": ("OW", "Sarnen"), "Stans": ("NW", "Stans"), "Glarus": ("GL", "Glarus"),
    "Zug": ("ZG", "Zug"), "Freiburg": ("FR", "Fribourg"), "Solothurn": ("SO", "Solothurn"), "Basel": ("BS", "Basel"),
    "Liestal": ("BL", "Liestal"), "Schaffhausen": ("SH", "Schaffhausen"), "Herisau": ("AR", "Herisau"),
    "Appenzell": ("AI", "Appenzell"), "St. Gallen": ("SG", "St. Gallen"), "Chur": ("GR", "Chur"),
    "Aarau": ("AG", "Aarau"), "Frauenfeld": ("TG", "Frauenfeld"), "Bellinzona": ("TI", "Bellinzona"),
    "Lausanne": ("VD", "Lausanne"), "Sitten": ("VS", "Sion"), "Neuenburg": ("NE", "Neuchâtel"),
    "Genf": ("GE", "Genève"), "Delsberg": ("JU", "Delémont"),
}

HEADER = ["geo_level", "geo_code", "household", "gross_income_chf_year", "metric", "stat", "value", "unit",
          "period", "source_id", "quality", "notes"]


def read_block(ws) -> tuple[list[float], dict[str, list[float]], list[float]]:
    rows = list(ws.iter_rows(values_only=True))
    # income grid: first row whose first cell is 'Bund' and that holds numbers
    grid_i = next(i for i, r in enumerate(rows) if r[0] == "Bund" and isinstance(r[1], (int, float)))
    grid = [float(c) for c in rows[grid_i][1:] if isinstance(c, (int, float))]
    n = len(grid)
    # CHF block starts at the first row containing 'Steuerbelastung in Franken' after the grid
    chf_i = next(i for i in range(grid_i, len(rows)) if str(rows[i][1]).startswith("Steuerbelastung in Franken"))
    cantonal: dict[str, list[float]] = {}
    federal: list[float] | None = None
    for r in rows[chf_i + 1:]:
        name = (r[0] or "").strip() if isinstance(r[0], str) else ""
        if name == "Direkte Bundessteuer":
            federal = [float(c) for c in r[1:1 + n]]
            break
        if name in CAPITALS:
            vals = r[1:1 + n]
            if not all(isinstance(v, (int, float)) for v in vals):
                raise ValueError(f"non-numeric cell in row {name}")
            cantonal[name] = [float(v) for v in vals]
    if federal is None or len(cantonal) != 26:
        raise ValueError(f"unexpected block: {len(cantonal)} capitals, federal={federal is not None}")
    return grid, cantonal, federal


def main() -> int:
    wb = openpyxl.load_workbook(RAW, data_only=True)
    out_rows = []
    for household, (sheet, pages, desc) in HOUSEHOLDS.items():
        grid, cantonal, federal = read_block(wb[sheet])
        for cap, (canton, cap_name) in CAPITALS.items():
            for x, c, f in zip(grid, cantonal[cap], federal):
                rate = round((c + f) / x, 6)
                notes = (f"Capital: {cap_name}. Tax year 2018. {desc}. Total = (cantonal+communal+church+personal tax "
                         f"CHF {c:g} + direct federal tax CHF {f:g}) / gross income. Workbook kh2018.xlsx sheet '{sheet}' "
                         f"({pages} of the ESTV publication), block 'Steuerbelastung in Franken', row '{cap}' and row "
                         "'Direkte Bundessteuer'. Church tax of the largest parish confession in the capital included. "
                         "Only deductions without proof; no wealth tax; ESTV 2018 assumptions (fixed 5% BVG, health-premium "
                         "deduction net of premium reduction); AHV/IV/EO deducted at the 2018 rate of 5.125% (2026: 5.3%). Grid starts at "
                         "CHF 12,500: the lookup interpolates to 0 below it, a slight understatement for UR, SZ, AI, ZG where tax starts earlier.")
                out_rows.append([
                    "canton", canton, household, f"{x:g}", "effective_tax_rate", "rate", f"{rate:.6f}".rstrip("0").rstrip(".") or "0",
                    "fraction", "2018", SOURCE_ID, "official_derived", notes])
    out_rows.sort(key=lambda r: (r[1], ["single", "married_no_children", "married_2_children"].index(r[2]), float(r[3])))
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(out_rows)
    print(f"wrote {len(out_rows)} rows to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
