"""Build reference-data/tables/abroad.csv (plan 02 §5.11) for the 9 catalogue countries plus CH.

Sources (rows in reference-data/sources.csv):
  eurostat_prc_ppp_ind_2024    Eurostat prc_ppp_ind, na_item PLI_EU27_2020 (price level index, EU27 = 100),
                               ppp_cat A01 (actual individual consumption), annual 2022-2024.
                               -> metric price_level_index (unit index). Eurostat code UK = GB.
  oecd_taxing_wages_comp_2025  OECD Taxing Wages, single person without children, 100% of the average wage,
                               latest year (2025): GEBT (gross earnings, national currency), NIAT (net income after
                               taxes, national currency), AV_TW (average tax wedge, % of labour costs).
                               -> metric median_net_earnings_monthly = NIAT / 12 x annual-average FX (CHF/month)
                                  metric tax_wedge_average = AV_TW / 100 (fraction of total labour costs)
  snb_exchange_rates_2026      SNB cubes devkua (annual average) and devkum (monthly average), CHF per unit
                               (SEK is quoted per 100 units and divided by 100).
                               -> metric fx_chf_per_unit (unit CHF): annual 2020-2025 and months of 2026
  rijksoverheid_zorgpremie_2026 (NL) and kff_ehbs_2025 (US): hand-entered inputs to health_insurance_monthly
                               (see HEALTH below); other countries have no row because no separate premium exists
                               (payroll-financed or tax-financed systems: the cost is inside the tax wedge).

IMPORTANT differences from the plan wording, repeated in every row's notes:
  * `median_net_earnings_monthly` holds the OECD *average* (mean) full-time wage of the average worker, stat `mean`,
    not a median: no source gives medians for all 9 countries on a comparable basis (Eurostat has no GB/US).
  * price_level_index is Eurostat's EU27 = 100 index; the engine uses ratios country / CH.

Usage:  .venv/bin/python -I reference-data/scripts/build_abroad.py [--download]
"""

from __future__ import annotations

import csv
import statistics
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "abroad.csv"
COLUMNS = ["country", "metric", "stat", "value", "unit", "period", "source_id", "quality", "notes"]

PPP, OECD, SNB = "eurostat_prc_ppp_ind_2024", "oecd_taxing_wages_comp_2025", "snb_exchange_rates_2026"
NL_SRC, US_SRC = "rijksoverheid_zorgpremie_2026", "kff_ehbs_2025"
COUNTRIES = ["CH", "DE", "FR", "IT", "AT", "ES", "NL", "SE", "GB", "US"]
EUROSTAT_GEO = {"GB": "UK"}                      # Eurostat code differs from ISO
OECD_GEO = {"CH": "CHE", "DE": "DEU", "FR": "FRA", "IT": "ITA", "AT": "AUT", "ES": "ESP", "NL": "NLD",
            "SE": "SWE", "GB": "GBR", "US": "USA"}
CURRENCY = {"DE": "EUR", "FR": "EUR", "IT": "EUR", "AT": "EUR", "ES": "EUR", "NL": "EUR", "SE": "SEK",
            "GB": "GBP", "US": "USD"}
SNB_ITEM = {"EUR": ("EUR1", 1), "GBP": ("GBP1", 1), "USD": ("USD1", 1), "SEK": ("SEK100", 100)}

#: hand-entered health inputs: country -> (amount per month in local currency, currency, source_id, quality, notes)
HEALTH = {
    "NL": (157.0, "EUR", NL_SRC, "official_derived",
           "Rijksoverheid page 'Premie zorgverzekering': average premium paid to the insurer in 2026 EUR 1,884 per "
           "year = EUR 157 per month (basic insurance, adults; children under 18 pay none); converted at the mean "
           "of the 2026 monthly SNB averages; excludes the income-dependent contribution (inkomensafhankelijke "
           "bijdrage, collected via tax/payroll) and the deductible"),
    "US": (1440.0 / 12, "USD", US_SRC, "estimate",
           "KFF Employer Health Benefits Survey 2025: average annual worker contribution to single employer "
           "coverage USD 1,440 (premium USD 9,325) divided by 12 = USD 120 per month, converted at the mean of the "
           "2026 monthly SNB averages; only workers with employer coverage; excludes deductibles and co-payments"),
}

DOWNLOADS = {
    f"{PPP}/prc_ppp_ind.csv": "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/prc_ppp_ind/"
                              "A.PLI_EU27_2020.A01.CH+DE+FR+IT+AT+ES+NL+SE+UK+US?format=SDMX-CSV&startPeriod=2022",
    f"{OECD}/tw_comp.csv": "https://sdmx.oecd.org/public/rest/data/OECD.CTP.TPS,DSD_TAX_WAGES_COMP@DF_TW_COMP,/"
                           "DEU+FRA+ITA+AUT+ESP+NLD+SWE+GBR+USA+CHE...S_C0.AW100..A?lastNObservations=1"
                           "&format=csvfilewithlabels",
    f"{SNB}/devkua.csv": "https://data.snb.ch/api/cube/devkua/data/csv/en",
    f"{SNB}/devkum.csv": "https://data.snb.ch/api/cube/devkum/data/csv/en",
}


def download() -> None:
    for rel, url in DOWNLOADS.items():
        dest = RAW / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "reference-data-build/1.0"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            dest.write_bytes(resp.read())


def snb_series(path: Path, monthly: bool) -> dict[tuple[str, str], float]:
    """{(currency item, period): CHF per quoted unit}; monthly cube keeps D0 = M0 (monthly average) only."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith('"Date"'))
    out = {}
    for rec in csv.reader(lines[start + 1:], delimiter=";"):
        if not rec or rec[-1] == "":
            continue
        if monthly:
            date, d0, item, val = rec
            if d0 != "M0":
                continue
        else:
            date, item, val = rec
        out[(item, date)] = float(val)
    return out


def main() -> None:
    if "--download" in sys.argv:
        download()
    annual = snb_series(RAW / SNB / "devkua.csv", monthly=False)
    monthly = snb_series(RAW / SNB / "devkum.csv", monthly=True)

    def fx(cur: str, period: str) -> float:
        item, unit = SNB_ITEM[cur]
        table = annual if len(period) == 4 else monthly
        return table[(item, period)] / unit

    rows: list[list[str]] = []

    def add(country, metric, stat, value, unit, period, src, quality, notes):
        rows.append([country, metric, stat, f"{value:.6g}" if metric == "fx_chf_per_unit" else f"{value:.4f}".rstrip("0").rstrip("."),
                     unit, period, src, quality, notes])

    # price level index (Eurostat)
    pli = list(csv.DictReader((RAW / PPP / "prc_ppp_ind.csv").open(encoding="utf-8")))
    inv_geo = {EUROSTAT_GEO.get(c, c): c for c in COUNTRIES}
    for r in pli:
        c = inv_geo.get(r["geo"])
        if c is None or r["na_item"] != "PLI_EU27_2020" or r["ppp_cat"] != "A01" or r["OBS_VALUE"] == "":
            continue
        add(c, "price_level_index", "value", float(r["OBS_VALUE"]), "index", r["TIME_PERIOD"], PPP, "official",
            f"Eurostat prc_ppp_ind, na_item PLI_EU27_2020 (price level index, EU27 = 100), ppp_cat A01 (actual "
            f"individual consumption), geo {r['geo']}, {r['TIME_PERIOD']}; the engine uses the ratio country / CH "
            f"(CH = {{ch}}); Eurostat last update {r['LAST UPDATE']}")
    # OECD
    tw = list(csv.DictReader((RAW / OECD / "tw_comp.csv").open(encoding="utf-8-sig")))
    oecd = {}
    for r in tw:
        if r["HOUSEHOLD_TYPE"] == "S_C0" and r["INCOME_PRINCIPAL"] == "AW100" and r["UNIT_MEASURE"] in ("XDC", "PT_COS_LB", "PT_WG_EARN_G"):
            oecd[(r["REF_AREA"], r["MEASURE"])] = (float(r["OBS_VALUE"]), r["TIME_PERIOD"])
    for c in COUNTRIES:
        geo = OECD_GEO[c]
        net, per = oecd[(geo, "NIAT")]
        gross, per_g = oecd[(geo, "GEBT")]
        wedge, per_w = oecd[(geo, "AV_TW")]
        rate_all, _ = oecd[(geo, "AV_RITEESSC")]
        assert per == per_g == per_w
        cur = "CHF" if c == "CH" else CURRENCY[c]
        rate = 1.0 if c == "CH" else fx(cur, per)
        eur = net / 12 * rate
        fx_txt = "no conversion (CHF)" if c == "CH" else f"converted at the SNB annual average {rate:.5f} CHF per {cur}"
        add(c, "median_net_earnings_monthly", "mean", eur, "CHF/month", per, OECD, "official_derived",
            f"NOT A MEDIAN: OECD Taxing Wages average-worker net income after taxes (NIAT, single person without "
            f"children, 100% of the average wage; gross earnings {gross:,.0f} {cur}, net {net:,.0f} {cur} per year) "
            f"divided by 12 and {fx_txt}; net of income tax and employee social security (incl. payroll health "
            f"contributions), before private premiums; metric name from plan 02 kept")
        add(c, "tax_wedge_average", "value", wedge / 100, "fraction", per, OECD, "official",
            f"OECD Taxing Wages AV_TW: income tax plus employee and employer social security contributions less cash "
            f"benefits as a share of total labour costs, single person without children at 100% of the average wage; "
            f"income tax plus employee contributions alone are {rate_all:.1f}% of gross earnings (AV_RITEESSC)")
        if c == "CH":
            continue
        for year in range(2020, int(per) + 1):
            add(c, "fx_chf_per_unit", "mean", fx(cur, str(year)), "CHF", str(year), SNB, "official",
                f"SNB cube devkua, annual average of {SNB_ITEM[cur][0]}"
                + (" divided by 100 (quoted per 100 units)" if SNB_ITEM[cur][1] == 100 else "") + f", CHF per 1 {cur}")
        for (item, period) in sorted(monthly):
            if item == SNB_ITEM[cur][0] and period >= "2026-01":
                add(c, "fx_chf_per_unit", "mean", fx(cur, period), "CHF", period, SNB, "official",
                    f"SNB cube devkum D0 = M0 (monthly average) of {item}"
                    + (" divided by 100 (quoted per 100 units)" if SNB_ITEM[cur][1] == 100 else "") + f", CHF per 1 {cur}")
    # health (hand-entered inputs, converted)
    for c, (amount, cur, src, quality, notes) in HEALTH.items():
        months = sorted(p for (i, p) in monthly if i == SNB_ITEM[cur][0] and p.startswith("2026-"))
        mean_fx = statistics.fmean(fx(cur, p) for p in months)
        add(c, "health_insurance_monthly", "mean", amount * mean_fx, "CHF/month", "2026" if c == "NL" else "2025", src,
            quality, f"{notes}; mean 2026 rate {mean_fx:.5f} CHF per {cur} over {months[0]} to {months[-1]}")
    ch_pli = {r[5]: r[3] for r in rows if r[0] == "CH" and r[1] == "price_level_index"}
    for r in rows:
        if r[1] == "price_level_index":
            r[8] = r[8].replace("{ch}", ch_pli[r[5]])
    rows.sort(key=lambda r: (COUNTRIES.index(r[0]), r[1], r[2], r[5]))
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(rows)
    print(f"{len(rows)} rows -> {OUT}")


if __name__ == "__main__":
    main()
