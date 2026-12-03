"""Build the FSO rows of reference-data/tables/rents.csv (plan 02 §5.5).

Sources (rows in reference-data/sources.csv):
  fso_rents_by_rooms_canton_2024       FSO T 09.03.03.01 (je-d-09.03.03.01), sheet 2024: average monthly net rent
                                       by number of rooms and canton (structural survey SE + GWS)
  fso_rents_by_rooms_cities_2022_2024  FSO T 09.03.03.42 (je-d-09.03.03.42_2022-2024): average monthly net rent
                                       by number of rooms for the 10 largest cities, 2022-2024 pooled
  fso_ssee_2024                        FSO survey on the social and economic situation of students (SSEE) 2024,
                                       online annex su-d-15.02.05.03, table TA 3.9: accommodation expenses of
                                       students living in a shared flat (Wohngemeinschaft), median and mean

Usage:  .venv/bin/python -I reference-data/scripts/build_rents.py [--download]
Rows with any other source_id (hand-entered rows, e.g. room_in_shared_flat from student housing foundations)
are kept unchanged; the FSO rows are regenerated. Output sorted deterministically.

Mapping decisions (see notes column):
  - FSO room classes 1, 2, 3, 4 map to rooms 1, 2, 3, 4. FSO publishes 5 and 6+ separately; plan 02 key
    `5_plus` is filled with the FSO 5-room average (6+ rooms is not blended in because the tables give no
    rental-dwelling counts to weight them). This understates the average for 6+ room dwellings.
  - 'X' (fewer than 5 observations, suppressed) -> row left out. Values in parentheses (< 50 observations)
    are kept and flagged in notes.
  - City table is pooled over 2022-2024; period = 2023 (midpoint of the pooling window), stated in notes.
"""

from __future__ import annotations

import csv
import sys
import urllib.request
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "rents.csv"

CANTON_SRC = "fso_rents_by_rooms_canton_2024"
CITY_SRC = "fso_rents_by_rooms_cities_2022_2024"
SSEE_SRC = "fso_ssee_2024"
DOWNLOADS = {
    f"{CANTON_SRC}/je-d-09.03.03.01.xlsx": "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36398431/master",
    f"{CITY_SRC}/je-d-09.03.03.42.xlsx": "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36506661/master",
    f"{SSEE_SRC}/su-d-15.02.05.03.xlsx": "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36283886/master",
}

COLUMNS = ["geo_level", "geo_code", "rooms", "metric", "stat", "value", "unit", "period", "source_id", "quality",
           "notes"]

CANTONS = {
    "Zürich": "ZH", "Bern": "BE", "Luzern": "LU", "Uri": "UR", "Schwyz": "SZ", "Obwalden": "OW",
    "Nidwalden": "NW", "Glarus": "GL", "Zug": "ZG", "Freiburg": "FR", "Solothurn": "SO", "Basel-Stadt": "BS",
    "Basel-Landschaft": "BL", "Schaffhausen": "SH", "Appenzell A.Rh.": "AR", "Appenzell I.Rh.": "AI",
    "St.Gallen": "SG", "Graubünden": "GR", "Aargau": "AG", "Thurgau": "TG", "Tessin": "TI", "Waadt": "VD",
    "Wallis": "VS", "Neuenburg": "NE", "Genf": "GE", "Jura": "JU",
}
CITIES = {
    "Zürich": "zurich", "Genf": "geneva", "Basel": "basel", "Lausanne": "lausanne", "Bern": "bern",
    "Winterthur": "winterthur", "Luzern": "lucerne", "St.Gallen": "st_gallen", "Lugano": "lugano",
    "Biel": "biel_bienne",
}
# (column index of mean, column index of +/- CI, our rooms key, FSO label)
ROOM_COLS = [(3, 4, "1", "1"), (5, 6, "2", "2"), (7, 8, "3", "3"), (9, 10, "4", "4"), (11, 12, "5_plus", "5")]


def download() -> None:
    for rel, url in DOWNLOADS.items():
        dest = RAW / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "reference-data-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            dest.write_bytes(resp.read())


def parse_cell(v) -> tuple[float | None, bool]:
    """(value, few_observations). None if suppressed."""
    if isinstance(v, (int, float)):
        return float(v), False
    s = str(v).strip() if v is not None else ""
    if s.startswith("(") and s.endswith(")"):
        return float(s[1:-1].replace("'", "").strip()), True
    return None, False


def read_sheet(path: Path, sheet: str, names: dict[str, tuple[str, str]], source_id: str, period: str,
               table_ref: str) -> list[dict]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = []
    for r, row in enumerate(wb[sheet].iter_rows(values_only=True), start=1):
        label = str(row[0]).strip() if row[0] is not None else ""
        if label not in names:
            continue
        geo_level, geo_code = names[label]
        for col, ci_col, rooms, fso_rooms in ROOM_COLS:
            value, few = parse_cell(row[col])
            if value is None:
                continue
            ci = row[ci_col]
            note = (f"{table_ref}, row '{label}' (sheet row {r}), column '{fso_rooms} Zimmer'; average monthly net "
                    f"rent excl. ancillary and heating costs, tenant and cooperative dwellings, existing leases; "
                    f"95% CI +/- {str(ci).strip()} CHF")
            if rooms == "5_plus":
                note += "; FSO 5-room average used for 5+ (6+ rooms published separately, not blended)"
            if few:
                note += "; FEWER THAN 50 OBSERVATIONS (FSO: interpret with great caution)"
            rows.append(dict(geo_level=geo_level, geo_code=geo_code, rooms=rooms, metric="net_rent_monthly",
                             stat="mean", value=value, unit="CHF/month", period=period, source_id=source_id,
                             quality="official_derived" if rooms == "5_plus" else "official", notes=note))
    return rows


def build_fso_rows() -> list[dict]:
    cantons = {k: ("canton", v) for k, v in CANTONS.items()}
    cantons["Schweiz"] = ("country", "CH")
    rows = read_sheet(RAW / f"{CANTON_SRC}/je-d-09.03.03.01.xlsx", "2024", cantons, CANTON_SRC, "2024",
                      "FSO T 09.03.03.01 sheet 2024")
    cities = {k: ("city", v) for k, v in CITIES.items()}
    city_rows = read_sheet(RAW / f"{CITY_SRC}/je-d-09.03.03.42.xlsx", "2022-2024", cities, CITY_SRC, "2023",
                           "FSO T 09.03.03.42 sheet 2022-2024")
    for r in city_rows:
        r["notes"] += "; pooled 2022-2024 (three structural surveys), period set to 2023 = midpoint of the pooling window"
    return rows + city_rows + shared_room_rows()


def shared_room_rows() -> list[dict]:
    """CH-level accommodation expenses of students in shared flats (SSEE 2024, TA 3.9, columns 'Unterkunft')."""
    wb = openpyxl.load_workbook(RAW / f"{SSEE_SRC}/su-d-15.02.05.03.xlsx", read_only=True, data_only=True)
    rows = list(wb["TA 3.9"].iter_rows(values_only=True))
    assert str(rows[2][6]).strip() == "Unterkunft" and rows[3][6] == "Median" and rows[3][8] == "Mittelwert"
    year, out = None, []
    for r, row in enumerate(rows, start=1):
        if isinstance(row[0], int):
            year = row[0]
        if year != 2024 or row[1] != "Wohngemeinschaft":
            continue
        for col, stat, label in ((6, "median", "Median"), (8, "mean", "Mittelwert")):
            out.append(dict(
                geo_level="country", geo_code="CH", rooms="room_in_shared_flat", metric="net_rent_monthly",
                stat=stat, value=float(row[col]), unit="CHF/month", period="2024", source_id=SSEE_SRC,
                quality="official",
                notes=(f"FSO SSEE 2024 online annex su-d-15.02.05.03, table TA 3.9, row 2024 'Wohngemeinschaft' "
                       f"(sheet row {r}), column 'Unterkunft' / '{label}' +/- {row[col + 1]} CHF; monthly "
                       f"accommodation expenses reported by students living in a shared flat during the semester, "
                       f"all Swiss higher-education students; FSO does not state whether ancillary costs are "
                       f"included (expense survey, so likely gross); not split by city")))
    assert len(out) == 2, out
    return out


def main() -> None:
    if "--download" in sys.argv:
        download()
    keep: list[dict] = []
    if OUT.exists():
        with OUT.open(encoding="utf-8", newline="") as f:
            keep = [r for r in csv.DictReader(f) if r["source_id"] not in (CANTON_SRC, CITY_SRC, SSEE_SRC)]
    rows = build_fso_rows() + keep
    level_order = {"city": 0, "canton": 1, "region": 2, "country": 3}
    room_order = {"room_in_shared_flat": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5_plus": 5}
    rows.sort(key=lambda r: (level_order[r["geo_level"]], r["geo_code"], room_order[r["rooms"]], r["metric"],
                             r["stat"], r["period"]))
    for r in rows:
        v = float(r["value"])
        r["value"] = int(v) if v.is_integer() else v
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT} ({len(keep)} hand-entered rows kept)")


if __name__ == "__main__":
    main()
