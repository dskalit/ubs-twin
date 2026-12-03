"""Build reference-data/tables/salaries_occupations.csv (plan 02 §5.2).

Source: FSO Swiss Earnings Structure Survey (LSE), PC-Axis cube px-x-0304010000_205
"Monthly gross wage by great region, occupational group, age and sex", year 2024
(source_id fso_lse_monthly_wage_2024). Wage = standardised monthly wage (full-time equivalent,
4 1/3 weeks x 40 h), private and public sector together, gross incl. employee social-insurance
contributions, 1/12 of the 13th monthly salary and 1/12 of annual special payments.

Mapping (documented, owner may revise): each plan 02 §4.3 occupation is assigned to the CH-ISCO-19
2-digit occupation group (ISCO-08 sub-major group) that contains its ISCO-08 unit group. The LSE cube
only publishes 2-digit groups, so the value is the group median/quartile, not the occupation's own.

Not collected, with reasons:
- age_band: the cube splits age into <=29, 30-49, >=50, which matches none of the plan bands
  (18-25, 26-35, 36-50, 51-65); only age_band = all is written (see report to the owner).
- sex: not a key of the table; the "Total" sex is used.
- apprentice_monthly_wage (optional, P2): not in the LSE cube.
- p10 / p90: available in the cube but the plan lists only p25, median, p75.
Cells without data in the cube ("...", "....") are left out.

Run from the repository root:  .venv/bin/python -I reference-data/scripts/build_salaries_occupations.py
The cube is downloaded to reference-data/raw/<source_id>/ (git-ignored); output is deterministic.
"""
from __future__ import annotations

import csv
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "fso_lse_monthly_wage_2024"
RAW = ROOT / "raw" / SOURCE_ID / "px-x-0304010000_205.px"
OUT = ROOT / "tables" / "salaries_occupations.csv"
URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/36518696/master"
YEAR = "2024"

# plan 02 §4.3 occupation -> (CH-ISCO-19 2-digit group, ISCO-08 unit group it stands for, one-line rationale)
OCCUPATIONS: dict[str, tuple[str, str, str]] = {
    "software_developer": ("25", "2512",
                             "ISCO 2512 software developers sit in sub-major 25 (ICT professionals)"),
    "data_analyst": ("25", "2511/2521",
                             "ICT group chosen as closest; data analysts are also classed in 24 or 21, so this is a judgement call"),
    "mechanical_engineer": ("21", "2144",
                             "ISCO 2144 is an engineering professional, sub-major 21"),
    "civil_engineer": ("21", "2142",
                             "ISCO 2142 is an engineering professional, sub-major 21"),
    "electrician": ("74", "7411",
                             "ISCO 7411 building electricians; LSE group 74 is electricians and electronics fitters"),
    "polymechanic": ("72", "7223/7222",
                             "LSE group 72 names Polymechaniker explicitly (metal workers and mechanics)"),
    "carpenter": ("71", "7115",
                             "ISCO 7115 carpenters belong to building trades, group 71"),
    "commercial_employee": ("41", "4110/4311",
                            "Kaufmann/-frau EFZ is clerical support (ISCO 4110/4311), group 41; group 33 would be higher"),
    "accountant": ("24", "2411",
                             "ISCO 2411 accountants are business professionals, group 24"),
    "bank_relationship_manager": ("24", "2412",
                             "ISCO 2412 financial and investment advisers are business professionals, group 24"),
    "marketing_specialist": ("24", "2431",
                             "ISCO 2431 advertising and marketing professionals, group 24"),
    "project_manager": ("24", "2421",
                             "ISCO 2421 management and organisation analysts, group 24; line managers (groups 12-13) would be higher"),
    "administrative_assistant": ("41", "4110",
                             "ISCO 4110 general office clerks, group 41"),
    "customer_service_agent": ("42", "4222",
                             "ISCO 4222 contact centre information clerks, group 42 (clerks with customer contact)"),
    "retail_sales_assistant": ("52", "5223",
                             "ISCO 5223 shop sales assistants, group 52"),
    "cook": ("51", "5120",
                             "ISCO 5120 cooks are personal service workers, group 51"),
    "hospitality_staff": ("51", "5131",
                             "ISCO 5131 waiters are personal service workers, group 51"),
    "logistics_worker": ("43", "4321",
                             "ISCO 4321 warehouse/stock clerks, group 43 (materials management); elementary group 93 would be lower"),
    "nurse": ("22", "2221",
                             "ISCO 2221 nursing professionals, health professionals group 22"),
    "physician_resident": ("22", "2211",
                             "ISCO 2211 physicians, group 22; the group pools physicians, nurses and other health professionals, so it understates physicians"),
    "pharmacy_assistant": ("32", "3213",
                             "ISCO 3213 pharmaceutical technicians and assistants, group 32 (health associate professionals)"),
    "social_worker": ("26", "2635",
                             "ISCO 2635 social work professionals, group 26"),
    "childcare_worker": ("53", "5311",
                             "ISCO 5311 child care workers, group 53 (care workers)"),
    "primary_teacher": ("23", "2341",
                             "ISCO 2341 primary school teachers, group 23"),
    "secondary_teacher": ("23", "2330",
                             "ISCO 2330 secondary education teachers, group 23"),
    "police_officer": ("54", "5412",
                             "ISCO 5412 police officers, group 54 (protective services)"),
    "laboratory_technician": ("31", "3111",
                             "ISCO 3111 chemical and physical science technicians, group 31; medical laboratory technicians (3212) would be in group 32"),
    "architect": ("21", "2161",
                             "ISCO 2161 building architects; ISCO-08 sub-major 21 contains architects, planners and designers"),
    "graphic_designer": ("21", "2166",
                             "ISCO 2166 graphic and multimedia designers; ISCO-08 sub-major 21 contains architects, planners and designers"),
    "lawyer_junior": ("26", "2611",
                             "ISCO 2611 lawyers, group 26; the group pools lawyers, social scientists and cultural occupations"),
}

POOLED = {"graphic_designer", "nurse", "lawyer_junior", "social_worker"}

# cube dimension "Grossregion" (codes -1,1..7) -> plan geography keys; 1..7 = FSO NUTS-2 CH01..CH07
GEO = {"-1": ("country", "CH", "Switzerland")}
for _i, _name in enumerate(["Lake Geneva region", "Espace Mittelland", "Northwestern Switzerland", "Zurich",
                            "Eastern Switzerland", "Central Switzerland", "Ticino"], start=1):
    GEO[str(_i)] = ("region", f"CH0{_i}", _name)

STATS = {"Zentralwert": "median", "P25": "p25", "P75": "p75"}
STAT_ORDER = ["p25", "median", "p75"]
COLUMNS = ["occupation_id", "geo_level", "geo_code", "age_band", "metric", "stat", "value", "unit",
           "period", "source_id", "quality", "notes"]


def download() -> Path:
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(URL, timeout=120) as resp:
            RAW.write_bytes(resp.read())
    return RAW


def parse_px(path: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Return ({dimension code list or label list}, flat data values) of a PC-Axis file."""
    text = path.read_bytes().decode("utf-8-sig")
    head, data = text.split("DATA=", 1)
    keys: dict[str, list[str]] = {}
    for key, body in re.findall(r'^((?:VALUES|CODES)\("[^"]+"\))=(.*?);\s*$', head, flags=re.M | re.S):
        keys[key] = re.findall(r'"([^"]*)"', body)
    stub = re.findall(r'"([^"]*)"', re.search(r"^STUB=(.*?);", head, flags=re.M | re.S).group(1))
    heading = re.findall(r'"([^"]*)"', re.search(r"^HEADING=(.*?);", head, flags=re.M | re.S).group(1))
    values = data.strip().rstrip(";").split()
    return {"stub": stub, "heading": heading, **keys}, values


def build() -> list[dict[str, str]]:
    meta, flat = parse_px(download())
    stub, heading = meta["stub"], meta["heading"]
    labels = {d: meta[f'VALUES("{d}")'] for d in stub + heading}
    codes = {d: meta[f'CODES("{d}")'] for d in stub}
    dims = stub + heading
    shape = [len(labels[d]) for d in dims]
    total = 1
    for n in shape:
        total *= n
    if len(flat) != total:
        raise SystemExit(f"PX data length {len(flat)} != expected {total}")

    def index(**sel: int) -> int:
        idx = 0
        for d, n in zip(dims, shape):
            idx = idx * n + sel[d]
        return idx

    year_i = labels["Jahr"].index(YEAR)
    age_i = labels["Lebensalter"].index("Lebensalter - Total")
    sex_i = labels["Geschlecht"].index("Geschlecht - Total")
    stat_dim = heading[0]
    stat_idx = {STATS[v]: i for i, v in enumerate(labels[stat_dim]) if v in STATS}
    occ_idx = {c: i for i, c in enumerate(codes["Berufsgruppe"])}
    geo_idx = {c: i for i, c in enumerate(codes["Grossregion"])}

    rows: list[dict[str, str]] = []
    for occ_id, (group, isco, remark) in OCCUPATIONS.items():
        for geo_code in sorted(GEO, key=lambda c: (c != "-1", int(c))):
            level, code, geo_name = GEO[geo_code]
            for stat in STAT_ORDER:
                raw = flat[index(**{"Jahr": year_i, "Grossregion": geo_idx[geo_code],
                                    "Berufsgruppe": occ_idx[group], "Lebensalter": age_i,
                                    "Geschlecht": sex_i, stat_dim: stat_idx[stat]})]
                if not re.fullmatch(r"\d+(\.\d+)?", raw.strip('"')):
                    continue                                    # "...." = no data / too few cases
                note = (f"FSO LSE 2024 cube px-x-0304010000_205: great region '{labels['Grossregion'][geo_idx[geo_code]]}'"
                        f" ({geo_name}), age total, sex total, occupation group CH-ISCO-19 '"
                        f"{labels['Berufsgruppe'][occ_idx[group]].lstrip('> ')}' (2-digit group {group}), "
                        f"statistic '{[k for k, v in STATS.items() if v == stat][0]}'; "
                        f"occupation mapped to this group via ISCO-08 {isco}: {remark}; value is the group's, not the occupation's own; "
                        "standardised monthly wage, full-time equivalent, private+public sector, "
                        "includes 1/12 of the 13th salary and of annual special payments; survey month Oct 2024; "
                        "cube age bands (<=29, 30-49, >=50) do not match plan bands, so age_band = all"
                        + ("; group median pools higher-paid occupations and all experience levels; "
                           "entry pay is lower" if occ_id in POOLED else ""))
                rows.append({"occupation_id": occ_id, "geo_level": level, "geo_code": code, "age_band": "all",
                             "metric": "gross_monthly_salary_fte", "stat": stat, "value": raw,
                             "unit": "CHF/month", "period": YEAR, "source_id": SOURCE_ID,
                             "quality": "official_derived", "notes": note})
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
