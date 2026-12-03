"""Build reference-data/tables/property_prices.csv (plan 02 §5.11): owner-occupied price per m2 of living area.

Official levels exist only for two geographies (research 2026-12-03); everything else falls back to CH.
  stzh_stwe_preise_od5157_2025  Statistik Stadt Zuerich, condominiums (Stockwerkeigentum), city of Zurich, median
                                CHF/m2 living area, 2025 (CSV, CC0)               -> geo city/zurich, apartment, official
  ocstat_ppe_prix_m2_2025       OCSTAT Geneva, condominiums (PPE), canton level, 2025: median and quartiles of the
                                FREE MARKET (price-controlled flats are a restricted segment); the median of all
                                apartments (10,120) is quoted in notes  -> geo canton/GE, apartment, official
  neho_lookmove_preise_2026     private national figures, hand-entered, median CHF/m2 apartments and houses
                                -> geo country/CH, quality estimate (methodology not stated)
Not available (left out, not estimated): houses for every city/canton (no official CHF per m2 of living area exists:
the Zurich house series is per m2 of PLOT), Basel-Stadt (official medians exist per quarter only, via a WMS service
with no stated licence and no city-wide figure), and all other cities/cantons. The loader falls back to CH.

Usage:  .venv/bin/python -I reference-data/scripts/build_property_prices.py [--download]
"""

from __future__ import annotations

import csv
import sys
import urllib.request
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "property_prices.csv"
ZH, GE, NEHO = "stzh_stwe_preise_od5157_2025", "ocstat_ppe_prix_m2_2025", "neho_lookmove_preise_2026"
ZH_FILE, GE_FILE = RAW / ZH / "BAU515OD5157.csv", RAW / GE / "T_05_05_1_4_01.xlsx"
DOWNLOADS = {
    ZH_FILE: "https://data.stadt-zuerich.ch/dataset/bau_hae_preis_stockwerkeigentum_stadtquartier_od5157/download/BAU515OD5157.csv",
    GE_FILE: "https://statistique.ge.ch/statistique/tel/domaines/05/05_05/T_05_05_1_4_01.xlsx",
}
COLUMNS = ["geo_level", "geo_code", "property_type", "metric", "stat", "value", "unit", "period", "source_id", "quality",
           "notes"]
GE_ROW = 52
GE_COLS = {"p25": "M", "median": "N", "p75": "O"}  # free market, all apartments (new and existing)
GE_ALL_MEDIAN, GE_ALL_N = "X", "V"
#: hand-entered private CH figures (neho.ch page, medians CHF/m2)
NEHO_VALUES = {"apartment": 8083.0, "house": 7300.0}
NEHO_MEANS = {"apartment": 9156.0, "house": 8080.0}


def download() -> None:
    for dest, url in DOWNLOADS.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "reference-data-build/1.0"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            dest.write_bytes(resp.read())


def zurich() -> list[list[str]]:
    rows = list(csv.DictReader(ZH_FILE.open(encoding="utf-8-sig")))
    year = max(r["Stichtagdatjahr"] for r in rows if r["DatenstandCd"] == "D" and r["RaumLang"] == "Ganze Stadt")
    sel = [r for r in rows if r["RaumLang"] == "Ganze Stadt" and r["Stichtagdatjahr"] == year and r["HASTWECd"] == "J"]
    assert len(sel) == 1, sel
    r = sel[0]
    note = (f"Statistik Stadt Zuerich od5157 (BAU515OD5157.csv), RaumLang 'Ganze Stadt', Stichtagdatjahr {year}, "
            f"HASTWECd J (Stockwerkeigentum), HAPreisWohnflaeche = median sale price per m2 of living area; "
            f"{r['AnzHA']} sales, DatenstandCd {r['DatenstandCd']}; free-market sales (Freihandkaeufe) by year of "
            f"transfer; whole city, Quartier medians are in the same file; no house series per m2 of living area")
    return [["city", "zurich", "apartment", "price_per_m2", "median", r["HAPreisWohnflaeche"], "CHF", year, ZH, "official",
             note]]


def geneva() -> list[list[str]]:
    ws = openpyxl.load_workbook(GE_FILE, data_only=True)["prix par m2"]
    year = str(ws[f"A{GE_ROW}"].value)
    out = []
    for stat, col in GE_COLS.items():
        v = ws[f"{col}{GE_ROW}"].value
        n = ws[f"L{GE_ROW}"].value
        out.append(["canton", "GE", "apartment", "price_per_m2", stat, str(int(v)), "CHF", year, GE, "official",
                    f"OCSTAT T 05.05.1.4.01 sheet 'prix par m2', cell {col}{GE_ROW} (row {year}): free-market "
                    f"condominium apartments (PPE), new and existing, {stat} price per m2 (n = {n}); canton level "
                    f"(no city figure); median of ALL apartments incl. price-controlled ones is "
                    f"{ws[f'{GE_ALL_MEDIAN}{GE_ROW}'].value} (cell {GE_ALL_MEDIAN}{GE_ROW}, n = "
                    f"{ws[f'{GE_ALL_N}{GE_ROW}'].value}); surface = living area plus 50 % of annex areas"])
    return out


def neho() -> list[list[str]]:
    out = []
    for ptype in ("apartment", "house"):
        note = (f"PRIVATE estimate: neho.ch/Lookmove national median price per m2 ({ptype}), page updated "
                f"2026-10-31; methodology not stated (probably listing prices); the national mean on the same page is "
                f"{NEHO_MEANS[ptype]:,.0f}; 'house' = all house types, not only single-family; fallback level for all "
                f"cities and cantons without an official figure")
        out.append(["country", "CH", ptype, "price_per_m2", "median", f"{NEHO_VALUES[ptype]:.0f}", "CHF", "2026", NEHO,
                    "estimate", note])
    return out


def main() -> None:
    if "--download" in sys.argv:
        download()
    rows = zurich() + geneva() + neho()
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(rows)
    print(f"{len(rows)} rows -> {OUT}")


if __name__ == "__main__":
    main()
