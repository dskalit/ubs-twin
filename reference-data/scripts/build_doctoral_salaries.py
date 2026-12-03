"""Build reference-data/tables/doctoral_salaries.csv (plan 07 section A): salary scales of doctoral
candidates, who are employed by their university on a fixed-term contract in Switzerland.

Key columns: ``geo`` = institution id (``institutions.csv``) or ``CH`` (national reference: the SNSF
band), ``year_of_phd`` = 1, 2, 3, 4 (4 = fourth year and later). Metrics: ``gross_annual_salary`` (CHF/year,
the gross salary of the scale at the workload the scale states, not scaled further) and ``workload``
(fraction, only where the source states it).

All values are typed in by hand from official pages (each institution publishes its scale in its own
layout); the evidence for every value is in ``notes``. Retrieved 2026-12-03. No value is estimated: an
institution whose scale was not found has no row, and the engine then uses the ``CH`` rows
(``fallback_level = country``).

Institutions without a published scale found on 2026-12-03 (left out on purpose): UNIGE (page answers
HTTP 403), UNIBE and the other universities (pages name the SNSF rates but give no amount).

Usage: .venv/bin/python -I reference-data/scripts/build_doctoral_salaries.py
"""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tables" / "doctoral_salaries.csv"
COLUMNS = ["geo", "year_of_phd", "metric", "stat", "value", "unit", "period", "source_id", "quality", "notes"]

ROWS: list[list] = []


def scale(geo, values, period, source_id, quality, where, note="", workload=None, workload_where=None):
    """One row per year of the PhD (``values`` = years 1..4; year 4 stands for 'fourth year and later')."""
    for year, value in enumerate(values, start=1):
        ROWS.append([geo, year, "gross_annual_salary", "value", f"{value:.2f}".rstrip("0").rstrip("."), "CHF/year", period, source_id,
                     quality, f"{where}, year {year}{' (4 = fourth year and later)' if year == 4 else ''}: "
                              f"CHF {value:,.2f}".replace(".00", "") + (f". {note}" if note else "")])
        if workload is not None:
            ROWS.append([geo, year, "workload", "value", f"{workload:g}", "fraction", period, source_id, quality,
                         f"{workload_where}"])


# SNSF: national reference. https://www.snf.ch/media/de/RXB0uQp1W3Ps1rff/Anhang_XII_Ausfuehrungsreglement_Beitragsreglement.pdf
# "Anhang 12: Lohnbandbreiten, Richtlinien für Mitarbeitende in vom SNF unterstützten Projekten ...",
# Fassung 1.1.2026, section 12.1 (page 1-2): "Doktorierende CHF 50'000.- bis 55'000.-" (Jahresbruttolohn,
# footnote 2: minimum changed by decision of 3 July 2024, in force from 1 January 2026; footnote 3: maximum
# changed by decision of 19 April 2024, retroactive from 1 January 2024). Since 2019 the SNSF publishes a band,
# no steps per year. The band minimum (CHF 50,000) must be paid whatever the workload.
scale("CH", [50000] * 4, "2026", "snsf_annex12_salary_bands_2026", "official_derived",
      "SNSF Annex 12 (version of 1 Jan 2026) section 12.1 'Lohnbandbreite für Doktorierende': annual gross "
      "salary band 'CHF 50'000.- bis 55'000.-'",
      "The SNSF publishes a band, not steps per year; the value used for every year is the lower end of the band, "
      "which every SNSF-funded doctoral position must reach whatever the workload (a lower bound); the upper end "
      "is CHF 55,000")

# ETH Zurich: https://ethz.ch/en/the-eth-zurich/working-teaching-and-research/welcome-center/employment-contract-and-salary/salary.html
# Table "Salary rates as of 1.1.2026 (in CHF)", row "Standard", column "Salary (100%)": 53,500 / 54,700 / 56,100.
# Page text: "No further salary increases are specified from the fourth year onwards." and "it is required to top up
# the salaries of new doctoral students with a scholarship to the lowest salary level (standard rate)".
scale("eth_zurich", [53500, 54700, 56100, 56100], "2026", "eth_salary_rates_2026", "official",
      "ETH Zurich page 'Salary', table 'Salary rates as of 1.1.2026 (in CHF)', row 'Standard' (the lowest of five "
      "rates, the one scholarship holders are topped up to), column 'Salary (100%)'",
      "Year 4 = year 3: the page says no further increases from the fourth year onwards; rates 2-5 (higher) exist "
      "for other cases",
      workload=1.0, workload_where="Same table: column header 'Salary (100%)' (full-time salary)")

# EPFL: https://www.epfl.ch/campus/services/human-resources/basic-starting-salary-of-doctoral-assistants-and-postdocs
# Section "Doctoral Assistants": "2026 Gross Annual Salary (including the 13th salary month)",
# 1st-6th year 55,225 / 56,225 / 57,225 / 58,225 / 58,225 / 58,225 (workload not stated).
scale("epfl", [55225, 56225, 57225, 58225], "2026", "epfl_doctoral_salaries_2026", "official",
      "EPFL page 'Salaries of Other Staff Categories', section 'Doctoral Assistants', table '2026 Gross Annual "
      "Salary (including the 13th salary month)'",
      "The table continues with CHF 58,225 in years 5 and 6, so year 4 stands for year 4 and later; the page does "
      "not state a workload")

# UZH: https://staff.uzh.ch/dam/jcr:24129b10-bddf-4a6a-a693-34d14dc24a1d/ESKAS%20Doktorierende_Merkblatt_DE_20260203.pdf
# "Merkblatt ESKAS-Stipendiat*innen (Anstellung als Doktorierende)", Universität Zürich, Personal, 03.02.2026,
# page 1: "Die SNF Doktorandenansätze betragen (Stand 2026, Beschäftigungsgrad 80 %): 1. Jahr CHF 50'504.40
# (pro Monat = CHF 4'208.70); 2. Jahr CHF 52'114.95 (pro Monat = CHF 4'342.90); Ab 3. Jahr CHF 53'725.05".
scale("uzh", [50504.40, 52114.95, 53725.05, 53725.05], "2026", "uzh_doctoral_rates_2026", "official",
      "UZH Personal 'Merkblatt ESKAS-Stipendiat*innen (Anstellung als Doktorierende)' of 03.02.2026, page 1: "
      "'Die SNF Doktorandenansätze betragen (Stand 2026, Beschäftigungsgrad 80 %)'",
      "SNSF doctoral rates as applied at UZH, from the UZH leaflet for ESKAS scholarship holders employed as "
      "doctoral candidates, at 80 % workload; the page lists 'Ab 3. Jahr' for year 3 and later",
      workload=0.8, workload_where="Same page: 'Beschäftigungsgrad 80 %' (the employment level the rates are "
                                   "stated for; the rates are the salary at this workload)")

# UNIL: https://wiki.unil.ch/recherche/books/instruments-fns/page/nouveau-bareme-salarial-des-doctorantes-fnsfe-a-lunil
# "Nouveau barème salarial des Doctorant·es FNS/FE à l’UNIL" (meeting note SRH - PAT UNIL, 14 July 2025, in force
# 1 August 2025): "Un salaire de base de CHF 55'000 dès la 1ère année" + "indemnité mensuelle de CHF 500 (1ere
# annee), 675 (2ème), 850 (3ème), 1'000 (4ème)"; Q/R 6: "Le salaire est de 55 000 + indemnité mensuelle × 12.
# Par exemple : 55 000 + 6 000 = 61 000".
scale("unil", [55000 + 12 * m for m in (500, 675, 850, 1000)], "2025", "unil_wiki_doctoral_scale_2025",
      "official_derived",
      "UNIL research wiki 'Nouveau barème salarial des Doctorant·es FNS/FE à l’UNIL' (SRH note of 14 July 2025, in "
      "force 1 Aug 2025): base salary CHF 55,000 plus 12 x monthly indemnity (500 / 675 / 850 / 1,000 for years "
      "1-4)",
      "Derived by adding the base salary and 12 monthly indemnities, as the page's own example does (55,000 + "
      "6,000 = 61,000); contract at 100 % (the page: 'CHF 55 000.- par an' for a 100 % contract); year 4 stands "
      "for year 4 and later",
      workload=1.0, workload_where="Same page, Q/R 4: a doctoral candidate on external funds is hired at 100 % "
                                   "('CHF 55 000.- par an')")


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows(ROWS)
    print(f"{len(ROWS)} rows -> {OUT}")


if __name__ == "__main__":
    main()
