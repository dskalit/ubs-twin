"""Build reference-data/tables/salaries_graduates.csv (plan 02 §5.1).

Source: FSO survey of higher-education graduates (EHA, Befragung der Hochschulabsolvent/-innen).
- Earnings 1 year after graduation: cohort 2024, surveyed 2025 (su-d-15.11.03.17).
- Earnings 5 years after graduation: cohort 2020, surveyed 2025 (su-d-15.11.03.27).
- ILO unemployment rate 1 year / 5 years after graduation (su-d-15.11.03.05, su-d-15.11.03.20).

All values are copied from the "Schweiz" columns (work place resp. residence in Switzerland).
FSO cells marked "**" (fewer than 25 cases) or "." (no observation) are left out.

Run from the repository root:  .venv/bin/python -I reference-data/scripts/build_salaries_graduates.py
Downloads go to reference-data/raw/<source_id>/ (git-ignored); the output is deterministic.
"""
from __future__ import annotations

import csv
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "salaries_graduates.csv"
DAM = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/{asset}/master"


@dataclass(frozen=True)
class Source:
    source_id: str
    asset: int          # FSO DAM asset id (pins the exact published version)
    order_no: str       # FSO order number shown on the FSO website
    filename: str


EARN_1Y = Source("fso_graduate_earnings_1y_2025", 36732664, "su-d-15.11.03.17", "earnings_1y.xlsx")
EARN_5Y = Source("fso_graduate_earnings_5y_2025", 36515424, "su-d-15.11.03.27", "earnings_5y.xlsx")
UNEMP_1Y = Source("fso_graduate_unemployment_1y_2025", 36732617, "su-d-15.11.03.05", "unemployment_1y.xlsx")
UNEMP_5Y = Source("fso_graduate_unemployment_5y_2025", 36515403, "su-d-15.11.03.20", "unemployment_5y.xlsx")

PERIOD = "2025"  # survey year of both waves used (income and labour-market status refer to 2025)
COHORT = {"1": "2024", "5": "2020"}

# FSO field group (universities, UH) -> plan 02 §4.2 field ids. Hierarchy checked against the FSO
# SHIS subject list (px-x-1503040100_101): e.g. Informatik is in "Exakte Wissenschaften",
# Pflegewissenschaften in "Medizin und Pharmazie", Erziehungswissenschaften, Kunstgeschichte and
# Musikwissenschaft in "Geistes- und Sozialwissenschaften", Agrar-/Forstwirtschaft in "Technische
# Wissenschaften" (Ökologie is in "Interdisziplinäre und Andere").
UH_FIELDS: dict[str, list[str]] = {
    "Total": ["all"],
    "Geistes- und Sozialwissenschaften": ["humanities", "social_sciences", "education_teaching",
                                          "arts_design_music"],
    "Wirtschaftswissenschaften": ["business_economics"],
    "Recht": ["law"],
    "Exakte und Naturwissenschaften": ["natural_sciences", "mathematics_statistics", "computer_science"],
    "Medizin und Pharmazie": ["medicine_pharmacy", "health_nursing"],
    "Technische Wissenschaften": ["engineering", "architecture_construction", "agriculture_environment"],
    "Interdisziplinäre und Andere": ["interdisciplinary_other"],
}
# FSO field (universities of applied sciences, FH) -> field ids. FH fields without a one-to-one
# counterpart (Design, Musik/Theater, Sport, Angewandte Linguistik, Soziale Arbeit, Angewandte
# Psychologie) are not mapped; those field ids fall back to field_id = all.
FH_FIELDS: dict[str, list[str]] = {
    "Total": ["all"],
    "Architektur, Bau- und Planungswesen": ["architecture_construction"],
    "Technik und IT": ["engineering", "computer_science"],
    "Chemie und Life Sciences": ["natural_sciences"],
    "Land- und Forstwirtschaft": ["agriculture_environment"],
    "Wirtschaft und Dienstleistungen": ["business_economics"],
    "Gesundheit": ["health_nursing"],
}
# Universities of teacher education (PH): FSO pools all PH degrees as "Lehrdiplome". The plan's
# degree levels have no PH level, so the PH value is attached to bachelor_uas and master_uas for
# field education_teaching only (stated in notes).
PH_FIELDS: dict[str, list[str]] = {"Lehrkräfteausbildung": ["education_teaching"]}

UH_DEGREES = {"Bachelor": ["bachelor_uni"], "Master": ["master_uni"], "Doktorat": ["phd"]}
FH_DEGREES = {"Bachelor": ["bachelor_uas"], "Master": ["master_uas"]}
PH_DEGREES = {"Lehrdiplome": ["bachelor_uas", "master_uas"]}

STAT_LABELS = {"1. Quartil": "p25", "Median": "median", "3. Quartil": "p75"}
COLUMNS = ["degree_level", "field_id", "years_after", "metric", "stat", "value", "unit", "period",
           "source_id", "quality", "notes"]


def download(src: Source) -> Path:
    path = RAW / src.source_id / src.filename
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(DAM.format(asset=src.asset), timeout=60) as resp:
            path.write_bytes(resp.read())
    return path


def clean(cell: object) -> object:
    """Normalise FSO text cells (non-breaking spaces, surrounding blanks)."""
    if isinstance(cell, str):
        return " ".join(cell.replace("\xa0", " ").split())
    return cell


def sheet_rows(path: Path, sheet: str) -> list[list[object]]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = [[clean(c) for c in r] for r in wb[sheet].iter_rows(values_only=True)]
    wb.close()
    return rows


def first_block(rows: list[list[object]]) -> list[list[object]]:
    """Rows of the first table block (sheets of the 5-year file hold a 5-year and a 1-year block)."""
    out: list[list[object]] = []
    for i, row in enumerate(rows):
        if i > 3 and isinstance(row[0], str) and row[0].startswith(("1Brutto", "©", "Hinweis")):
            break
        out.append(row)
    return out


def number(cell: object) -> float | None:
    if isinstance(cell, (int, float)):
        return float(cell)
    return None


def fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else repr(round(value, 6))


def mapping(kind: str, degree: str, field: str) -> tuple[list[str], list[str]]:
    if kind == "UH":
        return UH_DEGREES.get(degree, []), UH_FIELDS.get(field, [])
    if kind == "FH":
        return FH_DEGREES.get(degree, []), FH_FIELDS.get(field, [])
    if kind == "PH":
        return PH_DEGREES.get(degree, []), PH_FIELDS.get(field, [])
    return [], []


def quality_of(degrees: list[str], field_ids: list[str]) -> str:
    """`official` for a one-to-one copy; `official_derived` when one FSO value feeds several ids."""
    return "official" if len(degrees) == 1 and len(field_ids) == 1 else "official_derived"


def field_note(kind: str, field: str, field_ids: list[str]) -> str:
    note = f"FSO field '{field}'" if field != "Total" else f"FSO {kind} total (all fields)"
    if len(field_ids) > 1:
        note += f" (one FSO field covers field_ids {'/'.join(field_ids)})"
    return note


def earnings_rows(src: Source, sheet: str, kind: str, years_after: str, block: bool) -> list[dict]:
    rows = sheet_rows(download(src), sheet)
    if block:
        rows = first_block(rows)
    ch = rows[3].index("Schweiz")                      # first column of the "Schweiz" group
    labels = rows[5]
    n_label = 2 if kind == "UH" else 3
    out: list[dict] = []
    carry = [None] * n_label
    for row in rows[6:]:
        lab = [row[j] if row[j] not in (None, "") else carry[j] for j in range(n_label)]
        carry = lab
        if not any(isinstance(row[j], (int, float, str)) and row[j] not in ("", None)
                   for j in range(ch, ch + 6)):
            continue
        if kind == "UH":
            row_kind, degree, field = "UH", str(lab[0]), str(lab[1])
        else:
            row_kind, degree, field = str(lab[0]), str(lab[1]), str(lab[2])
        degrees, field_ids = mapping(row_kind, degree, field)
        for k in range(ch, ch + 6, 2):
            stat = STAT_LABELS[str(labels[k]).strip()]
            value, cv = number(row[k]), number(row[k + 1])
            if value is None:
                continue
            for d in degrees:
                for f in field_ids:
                    note = (f"FSO EHA {src.order_no} sheet {sheet}"
                            f"{' (5-year block)' if block else ''}: {row_kind} {degree}, "
                            f"{field_note(row_kind, field, field_ids)}, work place Switzerland, "
                            f"column '{labels[k]}'; CV {fmt(cv) if cv is not None else 'n/a'}%; "
                            f"cohort {COHORT[years_after]} surveyed 2025; standardised to full time")
                    if row_kind == "PH":
                        note += "; PH teaching diplomas (all PH degrees pooled) attached to this UAS level"
                    if block:
                        note += "; FSO labels the series 'real': values at 2025 prices"
                    if d == "bachelor_uni" and years_after == "1" and value / 12 < 4500:
                        note += ("; caveat: most university bachelor graduates continue to a master, so this "
                                 "1-year cell is a small, unrepresentative group")
                    out.append({"degree_level": d, "field_id": f, "years_after": years_after,
                                "metric": "gross_annual_salary_fte", "stat": stat, "value": fmt(value),
                                "unit": "CHF/year", "period": PERIOD, "source_id": src.source_id,
                                "quality": quality_of(degrees, field_ids), "notes": note})
    return out


def unemployment_rows(src: Source, sheet: str, kind: str, years_after: str, block: bool) -> list[dict]:
    rows = sheet_rows(download(src), sheet)
    if block:
        rows = first_block(rows)
    ch = rows[3].index("Schweiz")
    degree_hdr = rows[4]
    n_label = 1 if kind == "UH" else 2
    out: list[dict] = []
    carry = [None] * n_label
    for row in rows[6:]:
        lab = [row[j] if row[j] not in (None, "") else carry[j] for j in range(n_label)]
        carry = lab
        if row[ch] is None and (len(row) <= ch + 2 or row[ch + 2] is None):
            continue
        row_kind, field = ("UH", str(lab[0])) if kind == "UH" else (str(lab[0]), str(lab[1]))
        for k in range(ch, len(degree_hdr), 2):
            degree = degree_hdr[k]
            if degree is None:
                continue
            value, ci = number(row[k]), number(row[k + 1])
            if value is None:
                continue
            degrees, field_ids = mapping(row_kind, str(degree), field)
            for d in degrees:
                for f in field_ids:
                    note = (f"FSO EHA {src.order_no} sheet {sheet}"
                            f"{' (5-year block)' if block else ''}: {row_kind} {degree}, "
                            f"{field_note(row_kind, field, field_ids)}, residence Switzerland; "
                            f"{fmt(value)}% +/- {fmt(ci) if ci is not None else 'n/a'} pp; "
                            f"cohort {COHORT[years_after]} surveyed 2025")
                    if row_kind == "PH":
                        note += "; PH teaching diplomas (all PH degrees pooled) attached to this UAS level"
                    if value == 0:
                        note += "; caveat: 0.0 comes from a small sample"
                    out.append({"degree_level": d, "field_id": f, "years_after": years_after,
                                "metric": "unemployment_rate_ilo", "stat": "rate",
                                "value": fmt(value / 100.0), "unit": "fraction", "period": PERIOD,
                                "source_id": src.source_id, "quality": quality_of(degrees, field_ids),
                                "notes": note})
    return out


def build() -> list[dict]:
    rows: list[dict] = []
    rows += earnings_rows(EARN_1Y, "TA3E61-2", "UH", "1", block=False)
    rows += earnings_rows(EARN_1Y, "TA3E61-3", "FHPH", "1", block=False)
    rows += earnings_rows(EARN_5Y, "TA3Z61-2", "UH", "5", block=True)
    rows += earnings_rows(EARN_5Y, "TA3Z61-3", "FHPH", "5", block=True)
    rows += unemployment_rows(UNEMP_1Y, "TA2E02-2", "UH", "1", block=False)
    rows += unemployment_rows(UNEMP_1Y, "TA2E02-3", "FHPH", "1", block=False)
    rows += unemployment_rows(UNEMP_5Y, "TA2Z02-2", "UH", "5", block=True)
    rows += unemployment_rows(UNEMP_5Y, "TA2Z02-3", "FHPH", "5", block=True)
    stat_order = {"p25": 0, "median": 1, "p75": 2, "rate": 3}
    rows.sort(key=lambda r: (r["degree_level"], r["field_id"], r["years_after"], r["metric"],
                             stat_order[r["stat"]]))
    keys = [(r["degree_level"], r["field_id"], r["years_after"], r["metric"], r["stat"], r["period"])
            for r in rows]
    if len(keys) != len(set(keys)):
        sys.exit("duplicate keys in salaries_graduates")
    return rows


def main() -> None:
    rows = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT.relative_to(ROOT.parent)}")


if __name__ == "__main__":
    main()
