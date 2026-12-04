"""``start_job`` (plan 03 §4.2): salary distributions, regional wage factor, what the job ends and starts."""

from __future__ import annotations

import math

import numpy as np
import pytest
from engine_helpers import codes, compile_tree, employed_profile, event, node, student_profile

from fintwin.reference.catalog import GeoKey, ReferenceMissing
from fintwin.reference.lookup import distribution, lookup, value_at


def job_tl(profile, offset=6, **params):
    tree = node("root", [event("j", "start_job", offset, **params)])
    return compile_tree(profile, tree, horizon=120)[0]


@pytest.fixture(scope="module")
def worker():
    return employed_profile()


@pytest.fixture(scope="module")
def student():
    return student_profile()


def test_occupation_salary_uses_the_job_region_and_uprates_to_start_month(worker):
    tl = job_tl(worker, occupation_id="commercial_employee", city_id="lausanne")
    spec = tl.items["salary:j"].salary
    dist = distribution("salaries_occupations", "gross_monthly_salary_fte",
                        {"occupation_id": "commercial_employee", "age_band": "all"}, geo=GeoKey("city", "lausanne"))
    up = value_at(dist.refs[0], "2027-01", "wage").uprating_factor
    assert spec.mu_ln[6] == pytest.approx(dist.mu + math.log(12) + math.log(up))
    assert spec.sigma_ln[6] == pytest.approx(dist.sigma) and dist.spread_sourced
    assert spec.workload[6] == 1.0 and spec.slot == "job1" and not spec.known
    seg = tl.items["salary:j"].trace_segments()[0]
    assert "net pay of the occupation" in seg.formula
    assert any(i.fallback_level == "region" and i.source_id for i in seg.inputs)  # city -> great region


def test_other_region_other_salary(worker):
    zh = job_tl(worker, occupation_id="commercial_employee", city_id="zurich").items["salary:j"].salary
    vd = job_tl(worker, occupation_id="commercial_employee", city_id="lausanne").items["salary:j"].salary
    assert zh.mu_ln[6] != vd.mu_ln[6]


def test_workload_scales_gross_but_not_a_known_offer(worker):
    part = job_tl(worker, occupation_id="cook", workload_pct=60).items["salary:j"].salary
    assert part.workload[6] == pytest.approx(0.6)
    known = job_tl(worker, occupation_id="cook", workload_pct=60,
                   known_gross_annual_salary_chf=90_000).items["salary:j"].salary
    assert known.known and known.sigma_ln.max() == 0.0 and known.mu_ln[6] == pytest.approx(math.log(90_000))
    assert known.workload[6] == 1.0 and known.anchor_t == 6


def test_known_graduate_offer_keeps_the_reference_pay_progression(student):
    ref = job_tl(student, occupation_id="graduate").items["salary:j"].salary
    # an offer exactly at the reference median (z = 0) follows the reference median path
    median = float(np.exp(ref.mu_ln[6]))
    at = job_tl(student, occupation_id="graduate", known_gross_annual_salary_chf=median).items["salary:j"]
    assert at.salary.sigma_ln.max() == 0.0
    assert at.salary.mu_ln[6:] == pytest.approx(ref.mu_ln[6:])
    assert at.salary.mu_ln[6 + 48] > at.salary.mu_ln[6]  # 1 -> 5 years after graduation
    # a higher offer starts higher and still grows; growth uses the same z as the engine's draw
    hi = job_tl(student, occupation_id="graduate", known_gross_annual_salary_chf=median * 1.3).items["salary:j"].salary
    z = math.log(1.3) / ref.sigma_ln[6]
    assert hi.mu_ln[6] == pytest.approx(math.log(median * 1.3))
    assert hi.mu_ln[100] == pytest.approx(ref.mu_ln[100] + ref.sigma_ln[100] * z)
    seg = at.trace_segments()[0]
    assert "pay progression" in seg.formula and any(i.origin == "user" for i in seg.inputs)
    assert any(i.source_id for i in seg.inputs)  # the reference behind the progression is cited


def test_known_offer_for_an_occupation_is_flat_without_age_bands(worker):
    known = job_tl(worker, occupation_id="cook", known_gross_annual_salary_chf=90_000).items["salary:j"].salary
    assert known.mu_ln[6:] == pytest.approx(math.log(90_000))


def test_job_ends_current_income_unless_kept(worker):
    tl = job_tl(worker, occupation_id="cook")
    assert tl.items["income_main"].active[:6].all() and not tl.items["income_main"].active[6:].any()
    assert not tl.items["bonus"].active[6:].any()
    assert not tl.items["salary:j"].active[:6].any() and tl.items["salary:j"].active[6:].all()
    kept = job_tl(worker, occupation_id="cook", keep_current_income=True)
    assert kept.items["income_main"].active.all()


def test_job_switches_employment_mode_and_ends_study_costs():
    student = student_profile()
    tl = job_tl(student, occupation_id="cook")
    assert tl.contexts[5].employment_mode == "student" and tl.contexts[6].employment_mode == "employed"
    assert tl.contexts[6].workload_pct == 100
    assert tl.items["study_costs"].active[:6].all() and not tl.items["study_costs"].active[6:].any()


def test_second_job_replaces_the_first_and_gets_its_own_slot(worker):
    tree = node("root", [event("a", "start_job", 3, occupation_id="cook"),
                         event("b", "start_job", 20, occupation_id="software_developer")])
    tl = compile_tree(worker, tree, horizon=60)[0]
    a, b = tl.items["salary:a"], tl.items["salary:b"]
    assert a.active[3:20].all() and not a.active[20:].any() and b.active[20:].all()
    assert (a.salary.slot, b.salary.slot) == ("job1", "job2") and tl.job_slots == ["job1", "job2"]
    assert {g.group_id for g in tl.groups} == {"current", "job1", "job2"}


def test_relocate_applies_a_move(worker):
    tl = job_tl(worker, occupation_id="software_developer", city_id="zurich", relocate=True)
    assert tl.contexts[6].city_id == "zurich" and "moving_cost:j" in tl.items
    no_move = job_tl(worker, occupation_id="software_developer", city_id="zurich")
    assert no_move.contexts[6].city_id == "lausanne" and "moving_cost:j" not in no_move.items
    # the salary still comes from the job's region, tax from the residence canton
    assert no_move.items["salary:j"].salary.mu_ln[6] != job_tl(worker, occupation_id="software_developer"
                                                              ).items["salary:j"].salary.mu_ln[6]


def test_netpay_functions_follow_the_context(worker):
    tree = node("root", [event("j", "start_job", 3, occupation_id="software_developer"),
                         event("mv", "move", 30, city_id="zurich")])
    tl = compile_tree(worker, tree, horizon=60)[0]
    spec = tl.items["salary:j"].salary
    cantons = {tl.contexts[t].canton for t in range(3, 60)}
    assert cantons == {"VD", "ZH"} and {p.canton for p in spec.netpays} == {"VD", "ZH"}
    assert spec.netpays[spec.netpay_idx[10]].canton == "VD" and spec.netpays[spec.netpay_idx[40]].canton == "ZH"
    assert spec.netpays[spec.netpay_idx[10]].year == 2027 and spec.netpays[spec.netpay_idx[40]].year == 2030


def elasticity(category):
    return lookup("spending_elasticities", "income_elasticity", ("value", "mean"), {"model_category": category})


def test_lifestyle_change_and_job_group(worker):
    tl = job_tl(worker, occupation_id="cook")
    assert [(lc.from_t, lc.salary_item, lc.keep_current) for lc in tl.lifestyle] == [(6, "salary:j", False)]
    assert set(tl.elasticities) >= {"groceries", "restaurants"}
    for category in ("groceries", "restaurants"):  # real HABE-derived values, not the 0.4 default
        assert tl.elasticities[category] == elasticity(category).value != 0.4
    assert "REFERENCE_MISSING" not in codes(tl)
    layer = [s for s in tl.items["groceries"].trace_segments() if "lifestyle factor" in s.formula]
    assert layer and any(i.origin == "reference" and i.source_id == elasticity("groceries").source_id
                         for i in layer[0].inputs)
    job = next(g for g in tl.groups if g.group_id == "job1")
    assert job.active[6:].all() and not job.active[:6].any() and (job.hazard[6:] > 0).all()
    assert job.salary_item == "salary:j" and "benefit:job1" in tl.items


def test_lifestyle_uses_default_elasticity_when_the_table_is_missing(worker, monkeypatch):
    import fintwin.reference.lookup as lookup_module
    real = lookup_module.lookup

    def no_elasticities(table, *args, **kwargs):
        if table == "spending_elasticities":
            raise ReferenceMissing("no spending_elasticities (test)")
        return real(table, *args, **kwargs)

    monkeypatch.setattr(lookup_module, "lookup", no_elasticities)
    tl = job_tl(worker, occupation_id="cook")
    assert set(tl.elasticities) >= {"groceries", "restaurants"} and tl.elasticities["groceries"] == 0.4
    assert "REFERENCE_MISSING" in codes(tl)
    layer = [s for s in tl.items["groceries"].trace_segments() if "lifestyle factor" in s.formula]
    assert layer and any(i.origin == "config" and i.quality == "placeholder" for i in layer[0].inputs)


class TestGraduate:
    def dist(self, level, field, years):
        return distribution("salaries_graduates", "gross_annual_salary_fte",
                            {"degree_level": level, "field_id": field, "years_after": str(years)})

    def test_completed_degree_and_ramp_between_year_1_and_5(self, worker):
        tl = job_tl(worker, occupation_id="graduate", city_id="lausanne")
        spec = tl.items["salary:j"].salary
        d1, d5 = self.dist("master_uni", "business_economics", 1), self.dist("master_uni", "business_economics", 5)
        ramp = spec.mu_ln[6 + 48] - spec.mu_ln[6]
        assert ramp > 0 and spec.mu_ln[6 + 24] == pytest.approx((spec.mu_ln[6] + spec.mu_ln[6 + 48]) / 2)
        assert spec.mu_ln[6 + 48] == spec.mu_ln[6 + 100]  # constant after 48 months
        assert spec.sigma_ln[6] == pytest.approx(d1.sigma) and spec.sigma_ln[6 + 48] == pytest.approx(d5.sigma)
        assert ramp == pytest.approx(d5.mu - d1.mu + math.log(
            value_at(d5.refs[0], "2027-01", "wage").uprating_factor / value_at(d1.refs[0], "2027-01", "wage"
                                                                              ).uprating_factor))

    def test_regional_wage_factor_is_in_the_trace_and_the_level(self, worker):
        zh = job_tl(worker, occupation_id="graduate", city_id="zurich").items["salary:j"]
        ge = job_tl(worker, occupation_id="graduate", city_id="geneva").items["salary:j"]
        for item in (zh, ge):
            seg = item.trace_segments()[0]
            names = [i.name for i in seg.inputs]
            assert any(n.startswith("wage level in region") for n in names)
        f_zh = next(i.value for i in zh.trace_segments()[0].inputs if i.name.startswith("wage level in region"))
        f_ge = next(i.value for i in ge.trace_segments()[0].inputs if i.name.startswith("wage level in region"))
        assert f_zh != f_ge and 0.8 < f_zh < 1.3 and 0.8 < f_ge < 1.3
        assert zh.salary.mu_ln[6] - ge.salary.mu_ln[6] == pytest.approx(math.log(f_zh / f_ge))

    def test_degree_in_progress_is_assumed_completed(self):
        tl = job_tl(student_profile(), occupation_id="graduate")
        seg = tl.items["salary:j"].trace_segments()[0]
        assert any("bachelor_uni (in progress" in str(i.value) for i in seg.inputs)
        assert "DEGREE_ASSUMED" not in codes(tl)

    def test_unknown_degree_is_assumed_with_a_warning(self):
        profile = employed_profile(education=("matura", None, None))
        tl = job_tl(profile, occupation_id="graduate")
        assert "DEGREE_ASSUMED" in codes(tl)
        seg = tl.items["salary:j"].trace_segments()[0]
        assert any("assumed" in str(i.value) for i in seg.inputs)

    def test_degree_after_studies_earlier_in_the_branch(self):
        tree = node("root", [event("msc", "start_studies", 3, institution_id="unil", level="master",
                                   field_id="law", duration_semesters=2),
                             event("j", "start_job", 15, occupation_id="graduate")])
        tl = compile_tree(student_profile(), tree, horizon=60)[0]
        seg = tl.items["salary:j"].trace_segments()[0]
        assert any("master_uni (completed)" in str(i.value) for i in seg.inputs)
        assert tl.contexts[15].field_id == "law"
