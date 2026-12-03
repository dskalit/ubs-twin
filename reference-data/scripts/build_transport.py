"""Build reference-data/tables/transport.csv (plan 02 §5.11) from hand-entered public-transport prices.

All values are typed in below (the sources are web pages and PDFs of fare networks, no structured download exists);
each row records source_id, the wording read and the reading quality in `notes`. Periods: `2026` = price valid until
2026-12-12, `2027` = price valid from 2026-12-13 (Fahrplanwechsel; tariffs then run for the year 2027).

Products: ga_adult_annual, ga_youth_annual, half_fare_annual (national, geo country/CH) and local_monthly (the
standard personal adult monthly pass, 2nd class, covering the city proper; 15 catalogue cities).

Reading quality: `official` = operator figure read from the operator page/PDF by the builder with a verbatim row;
every row marked "HUMAN CHECK" in `notes` (read by a research agent, from search-engine excerpts, from undated pages
or with an unverified zone mapping) is forced to quality `estimate` until a human has checked it against the source. SBB pages (sbb.ch) refuse automated reads (HTTP 403); nothing was read through workarounds.
Not available: new prices from 2026-12-13 for Geneva, Lausanne, Biel, Zug (only "+4 CHF" announced), Chur, Sion.

Usage:  .venv/bin/python -I reference-data/scripts/build_transport.py
"""

from __future__ import annotations

import csv
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "tables" / "transport.csv"
COLUMNS = ["geo_level", "geo_code", "product", "metric", "stat", "value", "unit", "period", "source_id", "quality",
           "notes"]

CH = ("country", "CH")
NATIONAL = [
    # (product, value, unit, period, source, quality, notes)
    ("ga_adult_annual", 3995, "CHF/year", "2026", "admin_ch_preisueberwacher_sbb_2026", "official_derived",
     "GA adult 2nd class, annual payment; price valid until 2026-12-12 = new price 4,095 minus the stated increase of "
     "100 CHF (federal media release 2026-08-04; SRF: 'bisher 3995'); sbb.ch not readable"),
    ("ga_adult_annual", 4095, "CHF/year", "2027", "admin_ch_preisueberwacher_sbb_2026", "official",
     "GA adult 2nd class, annual payment, valid from 2026-12-13: 'Dieses GA kostet neu 4'095 Franken, 100 (statt 200) "
     "Franken mehr als bisher.' (federal media release of the Price Supervisor, 2026-08-04); 1st class 6,770"),
    ("ga_youth_annual", 2780, "CHF/year", "2026", "sbb_ga_halbtax_2026", "estimate",
     "GA Jugend 2nd class (ages 16 to 24.99), annual payment 2,780 (monthly payment 260), read from a search excerpt of "
     "the sbb.ch page, which refuses automated reads; HUMAN CHECK REQUIRED; the federal release states youth prices "
     "rise 'gar nicht oder nur geringfuegig' (SRF), so no 2027 row"),
    ("half_fare_annual", 190, "CHF/year", "2026", "sbb_ga_halbtax_2026", "estimate",
     "Halbtax adult, newly bought, 190 CHF per year (search excerpt of the sbb.ch page and press); HUMAN CHECK REQUIRED; "
     "youth half-fare is not modelled (plan keys have one half_fare_annual)"),
    ("half_fare_annual", 195, "CHF/year", "2027", "srf_oev_preise_2026", "estimate",
     "Halbtax adult from 2026-12-13 = 190 plus the increase of 5 CHF ('Das Halbtax-Abo fuer Erwachsene wird um fuenf "
     "Franken erhoeht', SRF); 195 also reported by a press excerpt; HUMAN CHECK REQUIRED"),
]

LOCAL = [
    # (city_id, period, value, source, quality, notes)
    ("zurich", "2026", 88, "zvv_tarif_2026", "official", "ZVV personal NetzPass adult 2nd class, 1-2 Zonen (city of Zurich = zone 110 needs a 1-2 Zonen pass); row '1-2 Zonen | 88.00 | 144.00 | 813.00 | 1345.00'"),
    ("zurich", "2027", 91, "zvv_tarif_2026", "official", "ZVV 1-2 Zonen adult 2nd class from 2026-12-13: row '1 - 2 Zonen 2 91.- 150.-' of the ZVV price PDF 'Preise ab 13.12.2026'; read by a research agent, HUMAN CHECK"),
    ("winterthur", "2026", 88, "zvv_tarif_2026", "official", "ZVV 1-2 Zonen (Winterthur = zone 120 needs a 1-2 Zonen pass), same price as Zurich; row '1-2 Zonen | 88.00 | ...'"),
    ("winterthur", "2027", 91, "zvv_tarif_2026", "official", "ZVV 1-2 Zonen adult 2nd class from 2026-12-13, same PDF row as Zurich; HUMAN CHECK"),
    ("geneva", "2026", 70, "unireso_titres_2026", "estimate", "Unireso adult monthly pass 2nd class, zone 10 'Tout Geneve': row 'Adulte | 500 CHF | 850 CHF | 70 CHF | 119 CHF'; page undated (Dec 2024 leaflet has the same row), no price from 2026-12-13 found; HUMAN CHECK"),
    ("basel", "2026", 86, "tnw_u_abo_2026", "official", "TNW U-Abo adult 2nd class, domicile in the TNW network (the U-Abo covers the whole network, no city zone pass exists); price table headed 'effective 10.12.2023', still shown in 2026; page read"),
    ("basel", "2027", 88, "tnw_u_abo_2026", "estimate", "TNW U-Abo from 2026-12-13: 'CHF 88 pro Monat (ab 13.12.2026)' from the TNW Jobticket page only, not on the general U-Abo page; HUMAN CHECK"),
    ("lausanne", "2026", 71, "mobilis_t651_22_2024", "estimate", "Mobilis tariff T651.22 (valid from 2024-12-15, may be superseded), adult monthly pass 1 zone 71, 2 zones 78 (tl shop: zones 11+12 from CHF 78); the zone needed for the city of Lausanne is unverified, 1 zone assumed; HUMAN CHECK"),
    ("bern", "2026", 82, "bls_libero_2026", "official", "Libero Monatsabo adult 2nd class zones 1-2 (the page names no zone number for Bern), row '1-2 82.00 136.00 62.00' under 'Preise bis 12.12.2026'; page read"),
    ("bern", "2027", 82, "bls_libero_2026", "official", "Libero Monatsabo zones 1-2 from 2026-12-13: row '1-2 82.00 136.00 62.00' under 'Preise ab 13.12.2026' (unchanged); page read"),
    ("lucerne", "2026", 83, "passepartout_preise_2027", "estimate", "VBL Passepartout adult monthly pass zone 10, row 'Zone 10 | 83.00 | 137.00 | 747.00 | 1233.00 | 53.00' on vbl.ch (page without validity date); HUMAN CHECK"),
    ("lucerne", "2027", 86, "passepartout_preise_2027", "official", "Passepartout price PDF per 2026-12-13, row 'Zone 10 63.00 86.00' (youth, adult): adult monthly 86.00; read by a research agent, HUMAN CHECK"),
    ("st_gallen", "2026", 72, "ostwind_tarif_2026_2027", "official", "Ostwind zone 210 (St. Gallen) 1 Zone adult monthly pass, row '1 Zone 72.- 126.- 54.-' (plan valid from 2025-12-14); read by a research agent, HUMAN CHECK"),
    ("st_gallen", "2027", 73, "ostwind_tarif_2026_2027", "official", "Ostwind Tarifinfo 2027 (valid from 2026-12-13), row '1 Zone 73.- 128.- 55.-'; HUMAN CHECK"),
    ("lugano", "2026", 51, "arcobaleno_tariffe_2026_2027", "estimate", "Arcobaleno adult monthly pass 2nd class 1 zone, row '| 1 zone | 51.00 | 87.00 | 36.00 |' (valid from 2024-12-15); the zone count covering the city of Lugano is not verified (2 zones: 77); HUMAN CHECK"),
    ("lugano", "2027", 53, "arcobaleno_tariffe_2026_2027", "estimate", "Arcobaleno adult monthly pass from 2026-12-13, 1 zone 53 (2 zones 79); zone assumption unverified; HUMAN CHECK"),
    ("biel_bienne", "2026", 78, "bls_libero_2026", "official", "Libero Seeland (Biel, Grenchen) Monatsabo adult 2nd class zones 1-2, row '1-2 78.00 129.00 59.00' under 'Preise bis 12.12.2026'; page read; no Seeland table from 2026-12-13 on the page"),
    ("fribourg", "2026", 71, "bls_frimobil_2026", "official", "Frimobil adult monthly pass 1 zone (the page does not name 'zone 10'), 71.00 under 'bis 12.12.2026'; read by a research agent, HUMAN CHECK"),
    ("fribourg", "2027", 74, "bls_frimobil_2026", "official", "Frimobil adult monthly pass 1 zone from 2026-12-13: 74.00; HUMAN CHECK"),
    ("neuchatel", "2026", 76, "bls_onde_verte_2026", "official", "Onde Verte adult monthly pass zones 1-2, 76.00 per 'jusqu'au 12.12.2026'; read by a research agent, HUMAN CHECK"),
    ("neuchatel", "2027", 79, "bls_onde_verte_2026", "official", "Onde Verte monthly pass zones 1-2 from 2026-12-13, row '1-2 | 79.00 | 135.00 | 59.00'; HUMAN CHECK"),
    ("zug", "2026", 65, "tarifverbund_zug_t651_7_2025", "official", "Tarifverbund Zug T651.7 (from 2025-12-15), Monatsabo 1 Zone adult 2nd class, row '1 Zone 65.00 104.00' (city of Zug = zone 610); the operator announces +4 CHF for adult monthly passes from 2026-12-13, no table published, so no 2027 row; read by a research agent, HUMAN CHECK"),
    ("chur", "2026", 59, "transreno_chur_t651_43_2025", "official", "Transreno tariff T651.43 (from 2025-06-01) Monatsabo 1 Zone adult, row '1 Zone 59.00 98.00 43.00 30.00 51.00'; no price from 2026-12-13 found; read by a research agent, HUMAN CHECK"),
    ("sion", "2026", 60, "bus_sedunois_tarifs_2026", "estimate", "Bus Sedunois tariffs, 'Mensuel / 1 zone 60.00 42.00 -' (timetable edition 2025/26, no explicit validity date); HUMAN CHECK"),
]


def main() -> None:
    rows = []
    for product, value, unit, period, src, quality, notes in NATIONAL:
        rows.append([*CH, product, "price", "value", value, unit, period, src, quality, notes])
    for city, period, value, src, quality, notes in LOCAL:
        if "HUMAN CHECK" in notes:  # plan 02 §8 step 6: LLM-assisted reading counts as official only after a human check
            quality = "estimate"
        rows.append(["city", city, "local_monthly", "price", "value", value, "CHF/month", period, src, quality, notes])
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(rows)
    print(f"{len(rows)} rows -> {OUT}")


if __name__ == "__main__":
    main()
