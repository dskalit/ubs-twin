"""Build reference-data/tables/tuition.csv (plan 02 §5.7) from the institutions' own fee pages.

The amounts are entered by hand below, because every institution publishes them in its own page layout.
For reproducibility each component carries an `evidence` snippet; the script re-reads the downloaded page or
PDF in raw/<source_id>/ (git-ignored, untrusted data: run with `python -I`) and stops if the snippet is not
found there. Download URLs are in sources.csv.

Definition of `fee_per_semester` (CHF/semester): the tuition fee for the student origin plus the fixed
semester fees that the same page lists as charged with it per semester (exam flat fee, social/sport/
administration fees). Student-association memberships, optional contributions, one-off fees (application,
registration, diploma), equipment and material costs are excluded and named in `notes`.
`student_origin`: `resident` = the lower tariff (Swiss or resident at admission, as the institution defines
it), `foreign` = the highest non-resident tariff of the page; the definition is in `notes`.

Usage: .venv/bin/python -I reference-data/scripts/build_tuition.py
"""
import csv
import html
import re
from pathlib import Path

import pypdf

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "raw"
OUT = ROOT / "tables" / "tuition.csv"
COLUMNS = ["institution_id", "level", "student_origin", "metric", "stat", "value", "unit", "period",
           "source_id", "quality", "notes"]


def norm(text: str) -> str:
    text = html.unescape(text).replace("’", "'").replace("‘", "'")
    text = re.sub(r"[   ]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_cache: dict[Path, str] = {}


def page_text(path: Path) -> str:
    if path not in _cache:
        if path.suffix == ".pdf":
            text = "\n".join(p.extract_text() for p in pypdf.PdfReader(path).pages)
        else:
            raw = path.read_text(encoding="utf-8", errors="replace")
            raw = re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", raw)
            text = re.sub(r"<[^>]+>", " ", raw)
        _cache[path] = norm(text)
    return _cache[path]


class C:
    """One component of a fee: label, amount (CHF/semester), raw file, evidence snippet."""

    def __init__(self, label, amount, source_id, file, evidence):
        self.label, self.amount, self.source_id, self.file, self.evidence = label, amount, source_id, file, evidence
        path = RAW / source_id / file
        assert norm(evidence) in page_text(path), f"evidence not found in {path}: {evidence!r}"

    def text(self):
        return f"{self.label} CHF {self.amount:g} ('{self.evidence}')"


ROWS: list[list] = []


def fee(inst, levels, origin, comps, period, source_id, where, note, divisor=1.0, derived=False):
    value = sum(c.amount for c in comps) / divisor
    parts = " + ".join(c.text() for c in comps)
    single = len(comps) == 1 and divisor == 1.0 and not derived
    quality = "official" if single else "official_derived"
    how = "" if single else (f"; sum of components{'' if divisor == 1 else f' divided by {divisor:g}'} = CHF {value:g}")
    for level in levels:
        ROWS.append([inst, level, origin, "fee_per_semester", "value", f"{value:g}", "CHF/semester", period,
                     source_id, quality, f"{where}: {parts}{how}. {note}"])


def duration(inst, level, value, source_id, quality, note):
    ROWS.append([inst, level, "all", "typical_duration", "value", f"{value:g}", "semesters", "long_run",
                 source_id, quality, note])


# ---------------------------------------------------------------- ETH Zurich
S = "eth_zurich_tuition_2026"; F = "tuition-fees.html"
W = "ETH Zurich 'Tuition fees' page (ethz.ch/students/en/studies/financial/tuition-fees.html, updated 2025-11-19)"
N = ("Page states that the study fees include the tuition and the semester fees. Resident = fee group 1 'simple "
     "tuition fee' (Swiss or Liechtenstein citizens, or resident in CH/FL when obtaining the university entrance "
     "qualification, or EU/EFTA with permit, etc.); foreign = fee group 2 'threefold tuition fee' (all students not "
     "meeting the group 1 criteria), in force since autumn semester 2025; transitional rule for students enrolled "
     "before. Doctoral fee not stated on this page")
fee("eth_zurich", ["bachelor", "master"], "resident", [C("simple tuition fee", 730, S, F, "Simple tuition fee: CHF 730 / semester")], "2025", S, W, N)
fee("eth_zurich", ["bachelor", "master"], "foreign", [C("threefold tuition fee", 2190, S, F, "Threefold tuition fee: CHF 2190 / semester")], "2025", S, W, N)

# ---------------------------------------------------------------- EPFL
S = "epfl_tuition_2026"; F = "fees.html"
W = "EPFL 'Tuition fee and other fees' page (epfl.ch/education/studies/en/rules-and-procedures/study-taxes/tuition-fee-other-fees/)"
N = ("Invoice per semester is CHF 780 (CHF 2240 for foreigners) incl. CHF 25 AGEPoly membership, which students may "
     "have refunded and which is excluded here. Foreign = foreigners who take up residence in Switzerland for study "
     "purposes (tripled tuition fee from autumn semester 2025; foreigners resident in CH for work, family or "
     "protection reasons and Swiss nationals are exempt); transitional rule for students enrolled before. "
     "Doctoral fee not stated on this page")
resident = [C("tuition fee", 730, S, F, "CHF 730 in tuition fee"), C("sports facilities", 16, S, F, "CHF 16 in contribution to the sports facilities"), C("social fund", 9, S, F, "CHF 9 in contribution to the social fund")]
foreign = [C("tuition fee (tripled)", 2190, S, F, "it is thus raised to CHF 2190 per semester"), C("sports facilities", 16, S, F, "CHF 16 in contribution to the sports facilities"), C("social fund", 9, S, F, "CHF 9 in contribution to the social fund")]
fee("epfl", ["bachelor", "master"], "resident", resident, "2025", S, W, N)
fee("epfl", ["bachelor", "master"], "foreign", foreign, "2025", S, W, N)

# ---------------------------------------------------------------- UZH
S = "uzh_tuition_2026"; F = "fees.html"
W = "UZH 'Fees and Contributions' page (uzh.ch/en/studies/application/fees.html), table 'Tuition Fee per Semester' and 'Mandatory Semester Contributions'"
N = ("Voluntary contributions (student body loan foundation, solidarity fund, VSUZH membership) excluded. Foreign = "
     "'foreign students' as classified by UZH (the page names the surcharge but does not define the group here). "
     "PhD rows assume the mandatory semester contributions also apply to PhD students (the page lists them without "
     "restriction)")
mand = C("mandatory semester contributions", 59, S, F, "Total Mandatory Semester Contributions 59.—")
fee("uzh", ["bachelor", "master"], "resident", [C("tuition fee", 720, S, F, "Students 720.—"), mand], "2026", S, W, N)
fee("uzh", ["bachelor"], "foreign", [C("tuition fee", 720, S, F, "Students 720.—"), C("surcharge foreign students Bachelor", 500, S, F, "Surcharge for foreign students at Bachelor level 500.—"), mand], "2026", S, W, N)
fee("uzh", ["master"], "foreign", [C("tuition fee", 720, S, F, "Students 720.—"), C("surcharge foreign students Master/PhD", 100, S, F, "Surcharge for foreign students at Master, PhD level or in Teacher training 100.—"), mand], "2026", S, W, N)
fee("uzh", ["phd"], "resident", [C("tuition fee PhD", 150, S, F, "PhD students 150.—"), mand], "2026", S, W, N)
fee("uzh", ["phd"], "foreign", [C("tuition fee PhD", 150, S, F, "PhD students 150.—"), C("surcharge foreign students Master/PhD", 100, S, F, "Surcharge for foreign students at Master, PhD level or in Teacher training 100.—"), mand], "2026", S, W, N)

# ---------------------------------------------------------------- UNIGE
S = "unige_tuition_2026"; F = "semestre.html"
W = "UNIGE 'Semester fees' page (vie-de-campus.unige.ch/campus-life/administrative-procedures/taxes/semestre)"
N = ("Single amount for all students; the page lists no foreign surcharge (a cantonal bill PL 13411 proposing CHF 1500 "
     "for most foreign students is not adopted law as far as found). Statutory exemptions apply to PhD students except "
     "in the first and last semester, so no PhD row. Erasmus/exchange students pay only the CHF 65")
c = [C("semester fees (CHF 65 fixed administrative + CHF 435 tutoring)", 500, S, F, "Fees amount to CHF 500 per semester (CHF 65 in fixed administrative fees and CHF 435 in tutoring fees).")]
for o in ("resident", "foreign"):
    fee("unige", ["bachelor", "master"], o, c, "2026", S, W, N)

# ---------------------------------------------------------------- UNIL
S = "unil_tuition_2026"; F = "dir3-2-taxes-delais.pdf"
W = "UNIL Directive de la Direction 3.2 'taxes et délais' (last modification 2025-12-02), art. 3, 4 and 9"
N = ("No difference by origin in the directive. Doctoral candidates additionally pay a one-off CHF 200 matriculation "
     "fee (first semester) and CHF 500 thesis-defence fee, not included")
base = [C("semester course registration fee, exam fees included (art. 3)", 500, S, F, "d’une taxe semestrielle d’inscription aux cours de CHF 500.-"), C("semester fees (art. 4)", 80, S, F, "Le montant des taxes semestrielles est de CHF 80.–")]
for o in ("resident", "foreign"):
    fee("unil", ["bachelor", "master"], o, base, "2026", S, W, N)
    fee("unil", ["phd"], o, [C("semester fees (art. 4, via art. 9)", 80, S, F, "Le montant des taxes semestrielles est de CHF 80.–")], "2026", S, W, N)

# ---------------------------------------------------------------- UniBE
S = "unibe_tuition_2026"; F = "fees.html"
W = "University of Bern 'Tuition and Semester Fees' page (unibe.ch/studies/organizational_matters/renewal_of_semester_registration/fees), fees from fall semester 2026, Art. 39 and 40 UniV"
N = ("Foreign = non-Swiss students who did not have civil-law residence in CH/FL when obtaining the entrance "
     "qualification to a bachelor's programme; transitional arrangement (previous additional CHF 200) for non-Swiss "
     "students enrolled before fall 2026; hardship waiver possible. Optional CHF 25 Student Union (SUB) membership "
     "excluded. Doctoral fee not stated on this page")
reg = [C("regular tuition fee", 850, S, F, "CHF 850 per semester"), C("regular semester fee", 34, S, F, "CHF 34.- pro Semester")]
fee("unibe", ["bachelor", "master"], "resident", reg, "2026", S, W, N)
fee("unibe", ["bachelor", "master"], "foreign", reg + [C("additional fee non-Swiss students", 1700, S, F, "CHF 1,700 per semester, in addition to the regular tuition fee")], "2026", S, W, N)

# ---------------------------------------------------------------- UniBas
S = "unibas_tuition_2026"; F = "gebuehrenordnung_442_600.pdf"
W = "Universität Basel Gebührenordnung 442.600, § 5 Semestergebühren"
N = ("Same fee for all origins (the ordinance has no foreign surcharge). The higher fee CHF 1700 for bachelor "
     "students beyond the 12th semester (§ 5bis) is not included. Reduced fees for students on leave not included")
for o in ("resident", "foreign"):
    fee("unibas", ["bachelor", "master"], o, [C("Semestergebühr", 850, S, F, "Semestergebühr in der Höhe von Fr. 850.–")], "2026", S, W, N)
    fee("unibas", ["phd"], o, [C("Gebühr Doktorierende", 350, S, F, "Für Doktorierende wird eine Gebühr von Fr. 350.– je Semester erhoben")], "2026", S, W, N)

# ---------------------------------------------------------------- UniFR
S = "unifr_tuition_2026"; F = "fees.html"
W = "UniFR 'Taxes universitaires' page (unifr.ch/studies/fr/organisation/prestations-admin-etudiants/taxes-universitaires/), table 'Finance d'inscription semestrielle (total)'"
N = ("Basic fees CHF 115 (general costs 28, library 12, AGEF 20, social fund 30, sports 15, copyright 5, campus card 5) "
     "plus registration fee. Resident = Swiss or Liechtenstein students and foreign students with legal domicile in CH/FL "
     "when obtaining the entrance certificate; foreign = foreign students. Doctoral row identical for both origins "
     "(page lists one doctoral amount)")
fee("unifr", ["bachelor", "master"], "resident", [C("semester fee total (CHF 115 basic + CHF 720 registration)", 835, S, F, "CHF 835.-")], "2026", S, W, N)
fee("unifr", ["bachelor", "master"], "foreign", [C("semester fee total (CHF 115 basic + CHF 870 registration)", 985, S, F, "CHF 985.-")], "2026", S, W, N)
for o in ("resident", "foreign"):
    fee("unifr", ["phd"], o, [C("semester fee total doctoral students (CHF 115 + CHF 180)", 295, S, F, "CHF 295.-")], "2026", S, W, N)

# ---------------------------------------------------------------- UniNE
S = "unine_tuition_2026"; F = "rsn_416_101_1.pdf"
W = "Canton of Neuchâtel, Arrêté concernant le montant de la finance d'inscription (RSN 416.101.1, state 2025-05-27), art. 2, 3, 5"
N = ("The order fixes ANNUAL amounts: fixed fee 120 + course and laboratory fee (850 resident / 1400 foreign) + exam fee 30; "
     "semester value = annual sum / 2 (own division, not a published figure). Resident = Swiss nationality or parents "
     "domiciled in Switzerland; foreign = foreign nationality with parents domiciled abroad. Art. 3(2): the course fees also "
     "apply to post-grade and 3rd-cycle diplomas; fixed fee due from all regular students and doctoral candidates")
fx = [C("fixed fee (annual)", 120, S, F, "Les taxes fixes se montent à 120 francs"), C("exam fee (annual)", 30, S, F, "Les taxes d'examens se montent annuellement à 30 francs")]
fee("unine", ["bachelor", "master", "phd"], "resident", fx + [C("course and laboratory fee, resident (annual)", 850, S, F, "850 francs pour les étudiants de nationalité suisse, ou dont les parents sont domiciliés en Suisse")], "2025", S, W, N, divisor=2.0)
fee("unine", ["bachelor", "master", "phd"], "foreign", fx + [C("course and laboratory fee, foreign (annual)", 1400, S, F, "1400 francs pour les étudiants de nationalité étrangère dont les parents sont domiciliés à l'étranger")], "2025", S, W, N, divisor=2.0)

# ---------------------------------------------------------------- UniLU
S = "unilu_tuition_2026"; F = "info_gebuehren_engl_23.04.2024.pdf"
W = "University of Lucerne fee sheet 'Fees' (Info_Gebuehren_engl_23.04.2024.pdf, dated 2024-04-15, linked as the current fee overview from unilu.ch/en/study/application-and-admission/)"
N = ("Components: semester fee 725 + exam fee 70 + SOL contribution 20 (bachelor/master); the fee sheet shows the totals. "
     "Foreign = 'educational foreigners': foreign nationality AND legal residence abroad when obtaining the university "
     "admission certificate, who pay an extra CHF 300 (bachelor/master/diploma) or CHF 100 (doctoral). Doctoral exam "
     "fees are charged at the end of the doctorate and are not included. Document dates from 2024: check for a newer sheet")
fee("unilu", ["bachelor", "master"], "resident", [C("total per semester (725 + 70 + 20)", 815, S, F, "CHF 815.00")], "2024", S, W, N)
fee("unilu", ["bachelor", "master"], "foreign", [C("total per semester (725 + 300 + 70 + 20)", 1115, S, F, "CHF 1‘115.00")], "2024", S, W, N)
fee("unilu", ["phd"], "resident", [C("total per semester doctoral (225 + 15)", 240, S, F, "CHF 240.00")], "2024", S, W, N)
fee("unilu", ["phd"], "foreign", [C("total per semester doctoral (225 + 100 + 15)", 340, S, F, "CHF 340.00")], "2024", S, W, N)

# ---------------------------------------------------------------- HSG
S = "unisg_tuition_2026"; F = "costs.html"
W = "University of St.Gallen 'Costs of an HSG degree' page (unisg.ch/en/studying/studying-at-hsg/costs-of-an-hsg-degree/), section 'Tuition fees starting in autumn semester 2026'"
N = ("Page distinguishes 'Swiss nationals' (resident) and 'foreign nationals' (foreign); the page does not define "
     "residence-based exceptions. Joint Medical Master and long-term-student fees not included")
fee("unisg", ["bachelor"], "resident", [C("Bachelor, Swiss nationals", 1310.5, S, F, "Bachelor CHF 1,310.50 / semester")], "2026", S, W, N)
fee("unisg", ["master"], "resident", [C("Master, Swiss nationals", 1524.5, S, F, "Master CHF 1,524.50 / semester")], "2026", S, W, N)
fee("unisg", ["phd"], "resident", [C("Ph.D., Swiss nationals", 668.5, S, F, "Ph.D. CHF 668.50 / semester")], "2026", S, W, N)
fee("unisg", ["bachelor"], "foreign", [C("Bachelor, foreign nationals", 3343.5, S, F, "Bachelor CHF 3,343.50 / semester")], "2026", S, W, N)
fee("unisg", ["master"], "foreign", [C("Master, foreign nationals", 3557.5, S, F, "Master CHF 3,557.50 / semester")], "2026", S, W, N)
fee("unisg", ["phd"], "foreign", [C("Ph.D., foreign nationals", 1150.5, S, F, "Ph.D. CHF 1,150.50 / semester")], "2026", S, W, N)

# ---------------------------------------------------------------- USI
S = "usi_tuition_2026"; F = "provisions.pdf"
W = "USI 'Provisions on university fees' of 2026-08-17 (courtesy translation), art. 5, 6, 14, 21"
N6 = ("Resident = reduced fee categories of art. 6: Swiss nationals; foreigners legally resident in CH/FL when obtaining the "
      "entrance qualification; admitted 'sur dossier' and resident at admission; asylum sector; Campione d'Italia. "
      "Faculty of Theology (affiliated) has separate fees")
fee("usi", ["bachelor", "master"], "resident", [C("reduced tuition fee (art. 6)", 2000, S, F, "The tuition fee is reduced to CHF 2,000.- in the following cases")], "2027", S, W, "New fee for students enrolling from academic year 2027/28 (art. 21(1)). " + N6)
fee("usi", ["bachelor", "master"], "foreign", [C("tuition fee (art. 5)", 5000, S, F, "The tuition fee is CHF 5,000.- per semester")], "2027", S, W, "New fee for students enrolling from academic year 2027/28 (art. 21(1)). " + N6)
fee("usi", ["bachelor", "master"], "resident", [C("previous tuition fee, resident (art. 21(2))", 2000, S, F, "CHF 2,000 .- or CHF 4,000 .-, as applicable")], "2026", S, W, "Previous regulation, still applying to students enrolled before 2027/28 (art. 21(2): CHF 2,000 or CHF 4,000 'as applicable'; assignment of 2,000 to resident and 4,000 to foreign by the same ratio as art. 6). " + N6, derived=True)
fee("usi", ["bachelor", "master"], "foreign", [C("previous tuition fee, non-resident (art. 21(2))", 4000, S, F, "CHF 2,000 .- or CHF 4,000 .-, as applicable")], "2026", S, W, "Previous regulation, still applying to students enrolled before 2027/28 (art. 21(2): CHF 2,000 or CHF 4,000 'as applicable'; assignment of 2,000 to resident and 4,000 to foreign by the same ratio as art. 6). " + N6, derived=True)
for o in ("resident", "foreign"):
    fee("usi", ["phd"], o, [C("tuition fee doctoral studies (art. 14)", 2000, S, F, "The tuition fee for doctoral studies is CHF 2,000.- per semester")], "2026", S, W, "Same amount for all origins; many PhD students are exempt (art. 15, e.g. when employed by USI). " + N6)

# ---------------------------------------------------------------- ZHAW
S = "zhaw_tuition_2026"; F = "master_kosten.html"
W = "ZHAW 'Masterstudium Kosten' page (zhaw.ch/de/sml/studium/master/kosten), cost table; same amounts on the Engineering bachelor page"
N = ("CHF 720 is the study fee for bachelor and master incl. flat exam fee (Engineering page); ASVZ (35) and student-"
     "association (25) memberships excluded. Foreign = all students without Swiss residence (foreigners without Swiss "
     "passport who come to Switzerland for studies; surcharge for the whole study duration)")
fee("zhaw", ["bachelor", "master"], "resident", [C("Studiengebühr", 720, S, F, "Studiengebühr für das Bachelor- und Masterstudium [3] pro Semester CHF 720.–")], "2026", S, W, N)
fee("zhaw", ["bachelor", "master"], "foreign", [C("Studiengebühr", 720, S, F, "Studiengebühr für das Bachelor- und Masterstudium [3] pro Semester CHF 720.–"), C("additional fee students without Swiss residence", 500, S, F, "Zusätzliche Studiengebühr für alle Studierenden ohne Schweizer Wohnsitz [5] pro Semester CHF 500.–")], "2026", S, W, N)

# ---------------------------------------------------------------- HES-SO
S = "hes_so_tuition_2026"; F = "hesge_cout.html"
W = "HES-SO Genève 'Coût des études' page (hesge.ch/geneve/cout-des-etudes), tuition fee valid for students matriculated at HES-SO"
N = ("Tuition fee increased from CHF 500 at the start of academic year 2025/26. Resident = 'considérés comme suisses' (incl. "
     "tax domicile in CH or cross-border commuter status); foreign = 'considérés comme étrangers'. A possible 'contribution aux "
     "frais d'études' set by each school (art. 7 and 10 RRT) is not included; page is by one school (HES-SO Genève) and states "
     "the HES-SO tuition fee")
fee("hes_so", ["bachelor", "master"], "resident", [C("taxe d'études", 700, S, F, "taxe d'études de CHF 700.-")], "2025", S, W, N)
fee("hes_so", ["bachelor", "master"], "foreign", [C("taxe d'études", 1050, S, F, "CHF 1050.- (pour les étudiant-e-s considéré-e-s comme étrangers)")], "2025", S, W, N)

# ---------------------------------------------------------------- FHNW
S = "fhnw_tuition_2026"; F = "gebuehren.html"
W = "FHNW 'Studiengebühren der FHNW' page (fhnw.ch/de/studium/unterstuetzung-rechtliches/gebuehren) and Gebührenordnung Ausbildung (valid from academic year 2025/26)"
N = ("Fees 'zu entrichten pro Semester': study fee 750 (CH residents) + materials and licences 100; CHF 10 students.fhnw "
     "membership excluded. Resident = Swiss nationals and students with civil-law residence in Switzerland at start of "
     "studies. Foreign = civil-law residence outside EU/EFTA: 'mindestens CHF 5 000' (minimum; CHF 1 250 at the Basel art "
     "and music universities); EU/EFTA residents abroad pay CHF 1 000 + 100 = CHF 1 100 instead")
fee("fhnw", ["bachelor", "master"], "resident", [C("study fee", 750, S, F, "Studiengebühr für Schweizer Studierende und Studierende mit zivilrechtlichem Wohnsitz in der Schweiz CHF 750"), C("materials and licences", 100, S, F, "Gebühren für Materialien und Lizenzen CHF 100")], "2025", S, W, N)
fee("fhnw", ["bachelor", "master"], "foreign", [C("study fee, residence outside EU/EFTA (minimum)", 5000, S, F, "Studierende mit zivilrechtlichem Wohnsitz ausserhalb der EU oder EFTA: mindestens CHF 5 000"), C("materials and licences", 100, S, F, "Gebühren für Materialien und Lizenzen CHF 100")], "2025", S, W, N)

# ---------------------------------------------------------------- BFH
S = "bfh_tuition_2026"; F = "merkblatt_2026_de.pdf"
W = "BFH 'Merkblatt Gebühren für Studierende an der BFH' (02/2026, valid from autumn semester 2026/27)"
N = ("Study fee 850 + flat exam fee 80 + social/cultural/sport fee 24 per semester; VSBFH student-association contribution "
     "(15), equipment flat rate (max 150) and one-off fees excluded. Foreign = foreign nationality, came to CH/FL for studies "
     "(+ CHF 1700 supplement; waived if a canton pays or the student lived in CH/FL when obtaining the entrance qualification); "
     "foreign students enrolled before autumn 2026 pay CHF 1050 study fee until completion")
common = [C("exam fee", 80, S, F, "Prüfungsgebühr pro Semester CHF 80"), C("social, cultural and sport fee", 24, S, F, "Gebühr für soziale und kulturelle Einrichtungen sowie für Sport pro Semester CHF 24")]
fee("bfh", ["bachelor", "master"], "resident", [C("study fee", 850, S, F, "Standardtarif Bachelor- / Masterstudium CHF 850")] + common, "2026", S, W, N)
fee("bfh", ["bachelor", "master"], "foreign", [C("study fee foreign nationality (850 + 1700 supplement)", 2550, S, F, "für Studierende mit ausländischer Staatsangehörigkeit* CHF 2'550")] + common, "2026", S, W, N)

# ---------------------------------------------------------------- HSLU
S = "hslu_tuition_2026"; F = "gebuehrenverordnung_520e.pdf"
W = "Gebührenverordnung HSLU (SRL 520e, state 2025-03-01), art. 4 and 6"
N = ("Study fee 800 + flat exam fee 150 per semester (art. 6: bachelor and master exams CHF 150 per semester, "
     "capped in total). Foreign = foreign students; the surcharge of CHF 500 does not apply to foreign students whose "
     "canton of residence pays FHV contributions. Cost of materials and study trips charged additionally")
fee("hslu", ["bachelor", "master"], "resident", [C("study fee", 800, S, F, "für immatrikulierte Studierende pro Semester Fr. 800.–"), C("exam fee", 150, S, F, "Bachelorprüfungen, pro Semester Fr. 150.–")], "2025", S, W, N)
fee("hslu", ["bachelor", "master"], "foreign", [C("study fee", 800, S, F, "für immatrikulierte Studierende pro Semester Fr. 800.–"), C("additional study fee foreign students", 500, S, F, "Studiengebühr von Fr. 500.– pro Semester zu entrichten"), C("exam fee", 150, S, F, "Bachelorprüfungen, pro Semester Fr. 150.–")], "2025", S, W, N)

# ---------------------------------------------------------------- SUPSI
S = "supsi_tuition_2026"; F = "usi_supsi_press_release_en.html"
W = "USI and SUPSI joint press release 'USI and SUPSI increase semester tuition fees' (usi.ch/en/feeds/35941, 2026-08-24)"
N = ("Fees from academic year 2027/28 for all students in SUPSI's four departments (not the affiliated schools); current "
     "(2026/27) SUPSI fee not found on an official page, so no earlier row. Resident / non-resident as defined by SUPSI. "
     "A flat-rate teaching contribution per programme is charged in addition (see each programme page) and is not included. "
     "The statement is published on the USI website; no SUPSI-hosted page with the figures was found")
fee("supsi", ["bachelor", "master"], "resident", [C("semester fee resident students", 1000, S, F, "CHF 1,000 for resident students;")], "2027", S, W, N)
fee("supsi", ["bachelor", "master"], "foreign", [C("semester fee non-resident students", 2000, S, F, "CHF 2,000 for non-resident students;")], "2027", S, W, N)

# ---------------------------------------------------------------- OST
S = "ost_tuition_2026"; F = "fees.html"
W = "OST fee page (ost.ch/en/degree-programs/management/bachelor-management-und-recht/fees-and-registration) and Gebührenordnung der OST (state 2025-05-22), annex 1.4.1"
N = ("Annex 1.4.1 applies to bachelor programmes and consecutive master programmes. Resident = domestic or equivalent students "
     "(residence in CH/FL when obtaining the vocational baccalaureate or equivalent); foreign = all students without Swiss "
     "residence. Cooperation programmes (e.g. business informatics: 800 / 1300) and long-term students (1500) differ")
fee("ost", ["bachelor", "master"], "resident", [C("semester fee", 1000, S, F, "Semester fee (per semester): CHF 1'000.-")], "2025", S, W, N)
fee("ost", ["bachelor", "master"], "foreign", [C("semester fee students without Swiss residence", 1500, S, F, "Semester fee for all students without Swiss residence (per semester): CHF 1'500.-")], "2025", S, W, N)

# ---------------------------------------------------------------- typical durations
INSTITUTIONS = ["eth_zurich", "epfl", "uzh", "unige", "unil", "unibe", "unibas", "unifr", "unine", "unilu", "unisg",
                "usi", "zhaw", "hes_so", "fhnw", "bfh", "hslu", "supsi", "ost"]
SD = "eurydice_switzerland_study_structure_2023"
assert norm("In the three-year Bachelor degree programme (full-time study) 180 ECTS points must be completed") in page_text(RAW / SD / "bachelor.html")
assert norm("Master programmes lasting one-and-a-half to two years (full-time study)") in page_text(RAW / SD / "second_cycle.html")
for inst in INSTITUTIONS:
    duration(inst, "bachelor", 6, SD, "official_derived",
             "Eurydice Switzerland, 'Bachelor': 'In the three-year Bachelor degree programme (full-time study) 180 ECTS points must "
             "be completed'; 3 years x 2 semesters = 6. National standard, not read from this institution's own regulation; "
             "exceptions (e.g. human medicine 180 ECTS Master, some arts programmes) are not modelled, the user can override the duration")
    duration(inst, "master", 4, SD, "estimate",
             "Eurydice Switzerland, 'Second cycle programmes': Master programmes last 'one-and-a-half to two years (full-time study)', "
             "90 to 120 ECTS = 3 to 4 semesters; 4 (the upper end) is chosen as the typical value, an estimate; programmes of 90 ECTS "
             "take 3 semesters (USI art. 22: '3 or 4 semesters'); the user can override the duration")

ROWS.sort(key=lambda r: (INSTITUTIONS.index(r[0]), r[3], r[1], r[2], r[7]))
keys = [(r[0], r[1], r[2], r[3], r[4], r[7]) for r in ROWS]
assert len(keys) == len(set(keys)), "duplicate key"
with OUT.open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(COLUMNS)
    w.writerows(ROWS)
print(f"wrote {len(ROWS)} rows to {OUT}")
