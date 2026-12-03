"""Build reference-data/tables/spending_elasticities.csv (plan 02 §5.11; used by plan 03 §7.4).

Source (row in reference-data/sources.csv): fso_habe_detailed_2015_2019 = FSO Household Budget Survey (HABE),
'Detaillierte Haushaltsausgaben (saemtliche Tabellen der Jahre 2015-2019)', je-d-20.02.01.02_2015-19, sheets
  22 (T20.02.01.02.22)  single-person households under 65 years by income class        -> used for the value
  12 (T20.02.01.02.12)  all households by income class                                   -> cross-check in notes
Income classes are the five quintiles of gross household income (HABE footnote [8]); the table publishes mean
monthly CHF per household and class. The income-class tables cover the pooled years 2015-2017 (period 2016 =
midpoint of the pooling window, stated in notes, as for the pooled rents).

Derivation (one number per model category):
  x_c = mean monthly net income of class c = gross income (row 'Bruttoeinkommen') minus social insurance
        contributions (code 310) minus taxes (code 320). This matches the twin's net pay (gross - social
        contributions - tax; basic health premiums are a separate item of the twin).
  y_c = mean monthly spending of class c on the HABE expenditure codes mapped to the model category (CODE_MAP).
  income_elasticity = slope of OLS  ln y_c = a + e * ln x_c  over the five classes (scipy linregress), stat
  `value`; stat `sd` = standard error of that slope (5 points, ignores sampling error of the class means, so
  it understates the true uncertainty). A class with a suppressed cell '( )' is dropped; fewer than 4 classes
  -> category left out.
Why singles: the twin starts with young people living alone. In the all-household table higher classes also
have more persons per household (1.x to 3), which inflates the elasticity; that value is quoted in notes.
Caveat (notes): cross-sectional elasticity between income classes mixes permanent and transitory income and
household composition; it is an estimate for how spending follows a lasting income change.

Model categories without a clean HABE counterpart (rent, health_insurance, transport are context costs and are
not scaled by the lifestyle rule; income_main, bonus, unexpected_expense, study_costs) get no row; the engine
falls back to `default_income_elasticity` in modelling/config/engine.json.

Usage:  .venv/bin/python -I reference-data/scripts/build_spending_elasticities.py [--download]
"""

from __future__ import annotations

import csv
import math
import re
import sys
import urllib.request
from pathlib import Path

import openpyxl
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
SRC = "fso_habe_detailed_2015_2019"
RAW = ROOT / "raw" / SRC / "habe_detail.xlsx"
URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/20024451/master"
OUT = ROOT / "tables" / "spending_elasticities.csv"
CATEGORY_MAP = ROOT.parent / "modelling" / "config" / "category_map.csv"

COLUMNS = ["model_category", "metric", "stat", "value", "unit", "period", "source_id", "quality", "notes"]
VALUE_COLS = ["J", "M", "P", "S", "V"]  # five income classes (column G = all households is not used)
PRIMARY, CROSS = "22", "12"

#: model_category -> (HABE codes summed, description)
CODE_MAP: dict[str, tuple[list[str], str]] = {
    "groceries": (["51"], "51 Nahrungsmittel und alkoholfreie Getraenke"),
    "restaurants": (["531"], "531 Gaststaetten"),
    "retail": (["56", "58"], "56 Bekleidung und Schuhe + 58 Wohnungseinrichtung und laufende Haushaltsfuehrung"),
    "leisure": (["661", "662", "663", "664"],
                "661 Audiovisuelle-, Foto- und EDV-Ausruestung + 662 Weitere Ausstattung fuer Unterhaltung + "
                "663 Dienstleistungen fuer Sport, Erholung, Kultur + 664 Buecher, Presse, Papeterie"),
    "travel": (["532", "665"], "532 Beherbergungsstaetten + 665 Pauschalreisen"),
    "telecom": (["632"], "632 Apparate und Dienstleistungen fuer Telekommunikation"),
    "utilities": (["5712", "5713"], "5712 Nebenkosten + 5713 Energie des Hauptwohnsitzes"),
    "pharmacy": (["611"], "611 Pharmazeutische Produkte, Sanitaetsmaterial und medizinische Geraete"),
}
CODE_RE = re.compile(r"^(\d+):")


def download() -> None:
    RAW.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(URL, headers={"User-Agent": "reference-data-build/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        RAW.write_bytes(resp.read())


def read_sheet(ws) -> tuple[dict[str, list[float | None]], dict[str, int]]:
    """({HABE code: 5 class values (None = suppressed)}, {code: row}) plus the gross income row under 'GROSS'."""
    rows: dict[str, list[float | None]] = {}
    where: dict[str, int] = {}
    for r in range(11, 600):
        label = next((str(ws.cell(r, c).value) for c in range(1, 6) if ws.cell(r, c).value not in (None, "")), "")
        if label == "Bruttoeinkommen":
            code = "GROSS"
        else:
            m = CODE_RE.match(label)
            if not m:
                continue
            code = m.group(1)
        vals = []
        for col in VALUE_COLS:
            v = ws[f"{col}{r}"].value
            vals.append(float(v) if isinstance(v, (int, float)) else None)
        if code in rows:
            raise ValueError(f"duplicate code {code} (row {r}, first at {where[code]})")
        rows[code], where[code] = vals, r
    return rows, where


def class_labels(ws) -> list[str]:
    """Income class labels from the header (row 9 or 10, label cell is one column right of the value column)."""
    out = []
    for col in VALUE_COLS:
        idx = openpyxl.utils.column_index_from_string(col) + 1
        out.append(next(str(ws.cell(r, idx).value).replace(" ", " ") for r in (10, 9)
                        if ws.cell(r, idx).value not in (None, "")))
    return out


def elasticity(rows: dict[str, list[float | None]], codes: list[str]):
    """(slope, stderr, n_classes) of ln spending on ln net income over the classes where all codes exist."""
    xs, ys = [], []
    for i in range(5):
        parts = [rows[c][i] for c in codes if c in rows]
        net = [rows[k][i] for k in ("GROSS", "310", "320")]
        if len(parts) != len(codes) or None in parts or None in net:
            continue
        xs.append(math.log(net[0] - net[1] - net[2]))
        ys.append(math.log(sum(parts)))
    if len(xs) < 4:
        return None
    res = stats.linregress(xs, ys)
    return res.slope, res.stderr, len(xs)


def main() -> None:
    if "--download" in sys.argv:
        download()
    wb = openpyxl.load_workbook(RAW, data_only=True)
    prim_ws, cross_ws = wb[PRIMARY], wb[CROSS]
    prim, prim_rows = read_sheet(prim_ws)
    cross, _ = read_sheet(cross_ws)
    prim_classes, cross_classes = class_labels(prim_ws), class_labels(cross_ws)
    known = {r["model_category"] for r in csv.DictReader(CATEGORY_MAP.open(encoding="utf-8"))}
    out = []
    for cat, (codes, desc) in CODE_MAP.items():
        assert cat in known, f"{cat} is not a model_category in {CATEGORY_MAP}"
        res = elasticity(prim, codes)
        if res is None:
            print(f"left out (suppressed cells): {cat}")
            continue
        slope, se, n = res
        cross_res = elasticity(cross, codes)
        cross_txt = (f"cross-check all households (sheet {CROSS}, inflated by household size): {cross_res[0]:.2f}"
                     if cross_res else f"cross-check all households (sheet {CROSS}): not available")
        rows_txt = "; ".join(f"code {c} row {prim_rows[c]}" for c in codes)
        notes = (f"HABE T20.02.01.02.{PRIMARY} single-person households under 65, 5 gross-income quintiles "
                 f"({' | '.join(prim_classes)} CHF/month), pooled 2015-2017 (period 2016 = midpoint); spending = "
                 f"{desc} ({rows_txt}, columns J M P S V); x = gross income (row {prim_rows['GROSS']}) "
                 f"minus social contributions (code 310) and taxes (code 320); OLS slope of ln spending on ln net "
                 f"income over {n} classes; {cross_txt}; cross-sectional elasticity, mixes lasting and transitory "
                 f"income differences")
        out.append([cat, "income_elasticity", "value", f"{slope:.3f}", "fraction", "2016", SRC, "official_derived",
                    notes])
        out.append([cat, "income_elasticity", "sd", f"{se:.3f}", "fraction", "2016", SRC, "official_derived",
                    f"standard error of the slope in the `value` row ({n} income classes, OLS); ignores sampling "
                    f"error of the class means, so it understates the true uncertainty"])
    out.sort(key=lambda r: (r[0], r[2] != "value"))
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(out)
    print(f"{len(out)} rows -> {OUT}")
    for r in out:
        if r[2] == "value":
            print(r[0], r[3])


if __name__ == "__main__":
    main()
