"""Build reference-data/tables/health_insurance.csv from the FOPH/BAG premium PDFs (plan 02 §5.6).

Reads (git-ignored, untrusted data; run with `python -I`):
  raw/bag_premiums_regional_2026/regional_pg2026.pdf
  raw/bag_premiums_regional_2027/regional_pg2027.pdf
  raw/bag_premiums_cantonal_age_2027/kantonal_altersklasse_pg2027.pdf
Writes tables/health_insurance.csv (deterministic).

Usage: .venv/bin/python -I reference-data/scripts/build_health_insurance.py
"""
import csv
from pathlib import Path

import pypdf

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "health_insurance.csv"

CANTONS = ("AG AI AR BE BL BS FR GE GL GR JU LU NE NW OW SG SH SO SZ TG TI UR VD VS ZG ZH").split()
COLUMNS = ["canton", "premium_region", "age_group", "deductible_chf", "insurance_model", "metric", "stat",
           "value", "unit", "period", "source_id", "quality", "notes"]


def page_lines(pdf: Path) -> list[str]:
    reader = pypdf.PdfReader(pdf)
    assert len(reader.pages) == 1, pdf
    return [ln.strip() for ln in reader.pages[0].extract_text().splitlines() if ln.strip()]


def row(canton, region, age, ded, model, value, period, source_id, notes):
    return [canton, region, age, ded, model, "premium_monthly", "mean", f"{value:.1f}", "CHF/month", period,
            source_id, "official", notes]


def regional(year: int) -> list[list]:
    sid = f"bag_premiums_regional_{year}"
    lines = page_lines(RAW / sid / f"regional_pg{year}.pdf")
    head = ("BAG regional monthly average premiums %d (PDF 'regionale monatliche durchschnittliche Prämie PG%d'), "
            "row '%s', column '%s'; heading: adults with franchise 300 (children franchise 0), accident cover included; "
            "adult column labelled 'Standardprämie' (franchise 300, accident, no restriction of provider choice = "
            "standard model); %s; BAG: all figures rounded")
    out, seen = [], set()
    for ln in lines:
        t = ln.split()
        if not t or t[0] not in CANTONS or t[-1] != t[0]:
            continue
        canton = t[0]
        if t[1] == "-":
            region, nums, label = "0", t[2:6], f"{canton} -"
            extra = "canton has a single premium region (stored as premium_region 0, as in geo.csv)"
        elif t[1] == "Alle":
            region, nums, label = "all", t[3:7], f"{canton} Alle Regionen"
            extra = "row 'Alle Regionen' = whole canton"
        else:
            region, nums, label = t[1], t[2:6], f"{canton} {t[1]}"
            extra = f"premium region {t[1]}"
        assert region in ("0", "all", "1", "2", "3") and len(nums) == 4, ln
        adult, young, child, _all_ages = (float(x) for x in nums)
        assert 0 < child < young < adult < 1000, ln
        key = (canton, region)
        assert key not in seen, key
        seen.add(key)
        young_child = ("; column assumed to follow the adult definition (franchise 300 for young adults, 0 for "
                       "children, standard model): the heading does not repeat it for this age group")
        out += [
            row(canton, region, "adult_26_plus", "300", "standard", adult, str(year), sid,
                head % (year, year, label, "Erwachsene (ab 26 Jahre); Standardprämie", extra)),
            row(canton, region, "young_adult_19_25", "300", "standard", young, str(year), sid,
                head % (year, year, label, "Junge Erwachsene (19-25 Jahre)", extra) + young_child),
            row(canton, region, "child_0_18", "0", "standard", child, str(year), sid,
                head % (year, year, label, "Kinder (0-18 Jahre)", extra) + young_child),
        ]
    assert {c for c, _ in seen} == set(CANTONS), set(CANTONS) - {c for c, _ in seen}
    return out


def cantonal_mean() -> list[list]:
    sid = "bag_premiums_cantonal_age_2027"
    lines = page_lines(RAW / sid / "kantonal_altersklasse_pg2027.pdf")
    base = ("BAG cantonal mean monthly premiums 2026/2027 incl. optional franchises and models (PDF 'kantonale "
            "monatliche mittlere Prämie pro Altersklasse PG2027'), row '%s', column '%s' %s; mean over all "
            "insured of the canton and age group (all franchises, all insurance models, accident cover as insured); "
            "BAG: all figures rounded")
    groups = [("adult_26_plus", "Erwachsene (ab 26 Jahre)"), ("young_adult_19_25", "Junge Erwachsene (19-25 Jahre)"),
              ("child_0_18", "Kinder (0-18 Jahre)")]
    out, seen = [], set()
    for ln in lines:
        t = ln.split()
        if len(t) != 14 or t[0] != t[-1] or (t[0] not in CANTONS and t[0] != "CH"):
            continue
        name = t[0]
        canton = "all" if name == "CH" else name
        extra = " (Switzerland total; stored with canton = all)" if name == "CH" else ""
        nums = [float(x) for x in t[1:13]]
        seen.add(name)
        for gi, (age, label) in enumerate(groups):
            v26, v27 = nums[4 * gi], nums[4 * gi + 1]
            assert abs((v27 - v26) - nums[4 * gi + 2]) < 0.15, ln  # change column consistent with rounding
            for yr, v, colhead in ((2026, v26, "2026"), (2027, v27, "2027")):
                out.append(row(canton, "all", age, "all", "all", v, str(yr), sid,
                               base % (name, f"{label}, sub-column {colhead}", extra)))
    assert seen == set(CANTONS) | {"CH"}, set(CANTONS) | {"CH"} - seen
    return out


def main() -> None:
    rows = regional(2026) + regional(2027) + cantonal_mean()
    keys = [tuple(r[:5]) + (r[9],) for r in rows]
    assert len(keys) == len(set(keys)), "duplicate key"
    rows.sort(key=lambda r: (r[9], r[4] == "all", r[0] == "all", r[0], r[1], r[2]))
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main()
