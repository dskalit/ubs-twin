"""``start_studies`` (plan 03 §4.1): tuition, income modes, relocation, degree at the end."""

from __future__ import annotations

import numpy as np
import pytest
from engine_helpers import codes, compile_tree, employed_profile, event, node, student_profile

from fintwin.reference.lookup import lookup, value_at


def studies(profile, offset=8, **params):
    base = {"institution_id": "unil", "level": "master", "field_id": "business_economics"}
    base.update(params)
    tree = node("root", [event("st", "start_studies", offset, **base)])
    return compile_tree(profile, tree, horizon=84)[0]


@pytest.fixture(scope="module")
def student():
    return student_profile()


def test_default_duration_and_tuition_schedule(student):
    tl = studies(student)  # unil master: 4 semesters
    assert [(e.event_id, e.start_t, e.end_t) for e in tl.events] == [("st", 8, 32)]
    tuition = tl.items["tuition:st"]
    fee = value_at(lookup("tuition", "fee_per_semester", "value",
                          {"institution_id": "unil", "level": "master", "student_origin": "resident"}),
                   "2027-01", "cpi").value
    assert np.flatnonzero(tuition.amounts).tolist() == [8, 14, 20, 26]
    assert tuition.amounts[8] == pytest.approx(fee) and tuition.index == "price"
    assert tuition.active[8:32].all() and not tuition.active[:8].any() and not tuition.active[32:].any()
    seg = tuition.trace_segments()[0]
    assert any(i.source_id == "unil_tuition_2026" for i in seg.inputs)


def test_explicit_duration_and_foreign_fee(student):
    tl = studies(student, duration_semesters=2, student_origin="foreign", institution_id="eth_zurich")
    assert tl.events[0].end_t == 20 and np.flatnonzero(tl.items["tuition:st"].amounts).tolist() == [8, 14]
    assert tl.items["tuition:st"].amounts[8] > 2000  # ETH foreign fee CHF 2,190 (2025) uprated


def test_context_during_and_after_studies(student):
    tl = studies(student)
    during, after = tl.contexts[20], tl.contexts[32]
    assert (during.employment_mode, during.education_in_progress, during.education_completed) == (
        "student", "master_uni", "matura")
    assert (after.employment_mode, after.education_in_progress, after.education_completed, after.field_id) == (
        "not_working", None, "master_uni", "business_economics")
    assert "NO_JOB_AFTER_STUDIES" in codes(tl)
    assert tl.items["income_main"].active.all()  # side income continues (keep_current)


def test_job_after_studies_removes_the_warning_and_sets_the_mode():
    tree = node("root", [event("st", "start_studies", 8, institution_id="unil", level="master",
                               field_id="business_economics"),
                         event("j", "start_job", 32, occupation_id="graduate")])
    tl = compile_tree(student_profile(), tree, horizon=84)[0]
    assert "NO_JOB_AFTER_STUDIES" not in codes(tl)
    assert tl.contexts[31].employment_mode == "student" and tl.contexts[32].employment_mode == "employed"
    assert tl.contexts[32].education_completed == "master_uni"


def test_uas_and_phd_degree_keys(student):
    assert studies(student, institution_id="zhaw", level="bachelor", field_id="engineering",
                   duration_semesters=6).contexts[60].education_completed == "bachelor_uas"
    assert studies(student, institution_id="uzh", level="phd", field_id="natural_sciences",
                   duration_semesters=6).contexts[60].education_completed == "phd"


def test_relocation_defaults(student):
    stay = studies(student)  # UNIL is in Lausanne, the person lives there
    assert stay.contexts[8].city_id == "lausanne" and "moving_cost:st" not in stay.items
    move = studies(student, institution_id="eth_zurich", field_id="computer_science")
    assert move.contexts[8].city_id == "zurich" and move.contexts[8].housing_rooms == "room_in_shared_flat"
    assert "moving_cost:st" in move.items
    no_move = studies(student, institution_id="eth_zurich", field_id="computer_science", relocate=False)
    assert no_move.contexts[8].city_id == "lausanne"
    rooms = studies(student, institution_id="eth_zurich", field_id="computer_science", housing_rooms="2")
    assert rooms.contexts[8].housing_rooms == "2"


def test_income_modes(student):
    none = studies(student, side_income_mode="none")
    assert none.items["income_main"].active[:8].all() and not none.items["income_main"].active[8:].any()
    fixed = studies(student, side_income_mode="fixed", side_income_monthly_chf=800)
    side = fixed.items["side_income:st"]
    assert not fixed.items["income_main"].active[8:].any() and side.active[8:32].all() and not side.active[32:].any()
    assert side.amounts[10] == 800 and side.index == "wage" and side.direction == "in"


def test_study_costs_switch_off_and_job_streams_end():
    worker = employed_profile()
    tree = node("root", [event("j", "start_job", 2, occupation_id="cook"),
                         event("st", "start_studies", 12, institution_id="unil", level="master",
                               field_id="law", side_income_mode="none")])
    tl = compile_tree(worker, tree, horizon=60)[0]
    assert tl.items["salary:j"].active[2:12].all() and not tl.items["salary:j"].active[12:].any()
    job = next(g for g in tl.groups if g.group_id == "job1")
    assert job.active[2:12].all() and not job.active[12:].any()  # job-loss process off while studying
    plain = compile_tree(student_profile(), node("root", [event("st", "start_studies", 3, institution_id="unil",
                                                                 level="master", field_id="law")]), horizon=60)[0]
    assert not plain.items["study_costs"].active[3:].any() and plain.items["study_costs"].active[:3].all()


def test_current_job_of_an_employee_pauses_while_studying():
    tl = studies(employed_profile(), side_income_mode="keep_current")
    current = next(g for g in tl.groups if g.group_id == "current")
    assert current.active[:8].all() and not current.active[8:].any()  # mode 'student': no job-loss process


def test_study_materials_not_included_is_an_assumption(student):
    tl = studies(student)
    assert [a.name for a in tl.assumptions] == ["study materials not included"]


def test_studies_beyond_the_horizon_have_no_end_effects(student):
    tree = node("root", [event("st", "start_studies", 20, institution_id="unil", level="master",
                               field_id="law", duration_semesters=14)])
    tl = compile_tree(student, tree, horizon=60)[0]
    assert tl.contexts[59].employment_mode == "student" and "NO_JOB_AFTER_STUDIES" not in codes(tl)


def test_job_during_the_studies_also_removes_the_warning_but_one_before_does_not():
    during = node("root", [event("st", "start_studies", 8, institution_id="unil", level="master",
                                 field_id="business_economics"),
                           event("j", "start_job", 14, occupation_id="cook")])
    assert "NO_JOB_AFTER_STUDIES" not in codes(compile_tree(student_profile(), during, horizon=84)[0])
    before = node("root", [event("j", "start_job", 2, occupation_id="cook"),
                           event("st", "start_studies", 8, institution_id="unil", level="master",
                                 field_id="business_economics")])
    assert "NO_JOB_AFTER_STUDIES" in codes(compile_tree(student_profile(), before, horizon=84)[0])
