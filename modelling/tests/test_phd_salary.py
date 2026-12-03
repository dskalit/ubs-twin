"""Plan 07 A: a PhD is paid doctoral employment (published salary scale, fixed term, no job loss)."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import codes, compile_tree, employed_profile, event, make_request, node, student_profile

from fintwin.engine.run import run_request
from fintwin.reference.lookup import lookup


def phd_tree(institution="epfl", *, semesters=8, job_at=None, **params):
    events = [event("st", "start_studies", 3, institution_id=institution, level="phd",
                    field_id="natural_sciences", duration_semesters=semesters, **params)]
    if job_at is not None:
        events.append(event("j", "start_job", job_at, occupation_id="graduate"))
    return node("root", events)


def compiled(profile, tree, horizon=84):
    return compile_tree(profile, tree, horizon=horizon)[0]


@pytest.fixture(scope="module")
def student():
    return student_profile()


def test_phd_at_epfl_is_paid_with_the_published_scale(student):
    tl = compiled(student, phd_tree())
    item = tl.items["salary:st"]
    assert item.active[3:51].all() and not item.active[:3].any() and not item.active[51:].any()
    assert item.salary.known and item.salary.fixed_term and (item.salary.sigma_ln == 0).all()
    # gross steps up every 12 months from the start: the scale of EPFL for years 1..4, uprated to the start month
    scale = [lookup("doctoral_salaries", "gross_annual_salary", "value",
                    {"geo": "epfl", "year_of_phd": str(y)}).value for y in (1, 2, 3, 4)]
    assert scale == [55225, 56225, 57225, 58225]
    gross = np.exp(item.salary.mu_ln)
    ratios = [gross[3 + 12 * k] / scale[k] for k in range(4)]
    assert ratios == pytest.approx([ratios[0]] * 4) and 0.99 < ratios[0] < 1.05
    assert gross[14] == gross[3] and gross[15] > gross[14]
    ctx = [tl.contexts[t] for t in (2, 3, 50, 51)]
    assert [c.employment_mode for c in ctx] == ["student", "doctoral", "doctoral", "not_working"]
    assert tl.contexts[51].education_completed == "phd"


def test_net_pay_is_positive_and_the_trace_cites_the_scale(student):
    out = run_request(make_request(student, phd_tree(), horizon=60, n_paths=200), student)
    o = out.outcomes[1]
    line = next(li for li in o.expected.line_items if li.item_id == "salary:st")
    assert line.values[:3].tolist() == [0.0, 0.0, 0.0]
    assert (line.values[3:51] > 3000).all()  # net of social contributions and tax, in CHF/month
    assert (line.values[51:] == 0).all()
    seg = line.segments[0]
    assert "year 1 of the PhD" in seg.formula and "published salary scale" in seg.formula
    scale_inputs = [i for i in seg.inputs if i.source_id == "epfl_doctoral_salaries_2026"]
    assert scale_inputs and scale_inputs[0].value == 55225 and scale_inputs[0].origin == "reference"
    assert scale_inputs[0].source_note and "Doctoral Assistants" in scale_inputs[0].source_note
    later = [s for s in line.segments if "year 3 of the PhD" in s.formula][0]
    assert next(i for i in later.inputs if i.source_id == "epfl_doctoral_salaries_2026").value == 57225
    assert any(i.name.startswith("AHV") for i in seg.inputs)  # the usual net-pay inputs


def test_no_job_loss_during_the_phd_and_no_benefit_item(student):
    tl = compiled(student, phd_tree())
    group = next(g for g in tl.groups if g.salary_item == "salary:st")
    assert group.fixed_term and (group.hazard == 0).all()
    assert "benefit:job1" not in tl.items
    out = run_request(make_request(student, phd_tree(), horizon=48, n_paths=300), student)
    assert out.outcomes[1].run.tallies["job_loss_occurred"].max() == 0.0


def test_job_loss_still_applies_to_the_graduate_job_after_the_phd(student):
    tl = compiled(student, phd_tree(job_at=51))
    jobs = [g for g in tl.groups if not g.fixed_term]
    assert [g.group_id for g in jobs] == ["job2"] and jobs[0].hazard[51:].max() > 0
    assert "NO_JOB_AFTER_STUDIES" not in codes(tl)


def test_graduate_job_after_phd_uses_the_phd_graduate_salaries(student):
    tl = compiled(student, phd_tree(job_at=51))
    assert tl.contexts[51].education_completed == "phd" and tl.contexts[51].employment_mode == "employed"
    job = tl.items["salary:j"]
    seg = job.trace_segments()[0]
    degree = next(i for i in seg.inputs if i.name == "degree")
    assert degree.value == "phd (completed)"
    ref = lookup("salaries_graduates", "gross_annual_salary_fte", "median",
                 {"degree_level": "phd", "field_id": "natural_sciences", "years_after": "1"})
    assert any(i.source_id == ref.source_id for i in seg.inputs)
    assert job.salary.slot == "job2" and not job.salary.known


def test_institution_without_a_scale_falls_back_to_the_national_one(student):
    tl = compiled(student, phd_tree("unibe"))
    item = tl.items["salary:st"]
    assert np.exp(item.salary.mu_ln[3]) == pytest.approx(50000, rel=0.05)
    seg = item.trace_segments()[0]
    scale = next(i for i in seg.inputs if i.source_id == "snsf_annex12_salary_bands_2026")
    assert scale.value == 50000 and scale.fallback_level == "country"
    assert any(c == "REFERENCE_FALLBACK" and "unibe" in m for c, m in tl.warnings)
    # one warning for the whole PhD, not one per year of the scale
    assert sum(c == "REFERENCE_FALLBACK" and "doctoral_salaries" in m for c, m in tl.warnings) == 1
    later = [s for s in item.trace_segments() if "year 4 of the PhD" in s.formula][0]
    assert next(i for i in later.inputs if i.source_id == "snsf_annex12_salary_bands_2026").fallback_level == "country"


def test_phd_without_a_duration_lasts_8_semesters_and_says_so(student):
    tree = node("root", [event("st", "start_studies", 3, institution_id="epfl", level="phd",
                               field_id="natural_sciences")])
    tl = compiled(student, tree)
    assert tl.items["salary:st"].active[3:51].all() and not tl.items["salary:st"].active[51:].any()
    a = next(x for x in tl.assumptions if "duration of the PhD" in x.name)
    assert a.value == 8 and a.source_id == "snsf_annex12_salary_bands_2026" and a.source_note


def test_side_income_defaults_to_none_for_a_phd_and_can_be_kept():
    profile = employed_profile(status="employed", income=4_000.0)
    none = compiled(profile, phd_tree())
    assert not none.items["income_main"].active[3:51].any() and none.items["income_main"].active[0]
    kept = compiled(profile, phd_tree(side_income_mode="keep_current"))
    assert kept.items["income_main"].active[3:51].all() and kept.items["salary:st"].active[10]
    fixed = compiled(profile, phd_tree(side_income_mode="fixed", side_income_monthly_chf=500))
    assert fixed.items["side_income:st"].amounts[10] == 500


def test_tuition_is_still_charged_where_a_doctoral_fee_is_published():
    tl = compiled(student_profile(), phd_tree("uzh"))
    fee = tl.items["tuition:st"]
    assert np.flatnonzero(fee.amounts).tolist() == [3, 9, 15, 21, 27, 33, 39, 45]
    assert tl.items["salary:st"].trace_segments()[0].inputs[0].source_id == "uzh_doctoral_rates_2026"


def test_master_is_unchanged(student):
    tl = compiled(student, node("root", [event("st", "start_studies", 3, institution_id="epfl", level="master",
                                               field_id="business_economics")]))
    assert not any(i.kind == "salary" for i in tl.items.values()) and tl.groups == []
    assert tl.contexts[10].employment_mode == "student" and tl.contexts[10].workload_pct == 0.0
    assert tl.items["income_main"].active.all()  # keep_current is still the default of a master
