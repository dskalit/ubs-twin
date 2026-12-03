"""Plan 04 §9: sentence templates render with example numbers; formatting rules of §7.3."""

from __future__ import annotations

import pytest

from fintwin.explain import text
from fintwin.explain.templates import DISCLAIMER, GROUP_LABELS


@pytest.mark.parametrize("value,expected", [
    (12_345, "CHF 12,300"), (9_996, "CHF 10,000"), (10_049, "CHF 10,000"), (4_321, "CHF 4,320"),
    (4, "CHF 0"), (-103_969, "CHF -104,000"), (-3, "CHF 0"), (-4_321.4, "CHF -4,320"), (1_234_567, "CHF 1,234,600"),
])
def test_chf_formatting(value, expected):
    assert text.chf(value) == expected


@pytest.mark.parametrize("p,expected", [(0.0, "<1"), (0.004, "<1"), (0.424, "42"), (0.425, "43"), (0.997, ">99"),
                                        (1.0, ">99")])
def test_percent_is_never_exactly_zero_or_hundred(p, expected):
    assert text.pct(p) == expected


def test_sentences():
    assert text.headline("2031-12", 12_300, -4_000, 50_000) == (
        "Median net worth in 2031-12: CHF 12,300 (90 % of simulated futures between CHF -4,000 and CHF 50,000).")
    assert text.goal_line("Emergency savings", "2029-12", 0.31, True) == (
        "Chance of reaching 'Emergency savings' by 2029-12: 31 %.")
    assert text.goal_line("X", "2032-12", None, False) == "'X' (2032-12) is after the end of this simulation."
    assert text.goal_line("X", "2020-12", None, False, True) == "'X' (2020-12) is before the start of this simulation."
    assert text.comparison(5_432, 0.714) == ("Compared with changing nothing: median difference CHF 5,430; "
                                             "better in 71 % of futures.")
    assert text.uncertainty(GROUP_LABELS["habits"], 0.62) == (
        "Largest source of uncertainty: what we don't know yet about your spending and income habits (62 %).")
    assert "funding gap" in text.funding_gap_sentence(0.25, 4_680)
    assert DISCLAIMER == "Simulations under stated assumptions, not forecasts or financial advice."
