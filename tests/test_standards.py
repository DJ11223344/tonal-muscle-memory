"""Per-lift Strength Level by-bodyweight standards for Relative score."""
from __future__ import annotations

import pytest

from toneget import metrics as m
from toneget.standards import STANDARDS, TEST_STANDARDS, TIERS


def test_standards_cover_every_test_lift():
    assert set(m.TEST_LIFTS) == set(TEST_STANDARDS)
    assert "Calves" not in TEST_STANDARDS
    for muscle, (key, handles, score_tier) in TEST_STANDARDS.items():
        assert key in STANDARDS
        assert handles in (1, 2)
        assert score_tier in TIERS
        assert "male" in STANDARDS[key] and "female" in STANDARDS[key]


def test_hamstrings_uses_hex_bar_and_obliques_novice():
    assert m.TEST_LIFTS["Hamstrings"] == "Neutral Grip Deadlift"
    assert TEST_STANDARDS["Hamstrings"][0] == "hex_bar_deadlift"
    assert TEST_STANDARDS["Obliques"] == ("cable_woodchopper", 1, "novice")


def test_interpolate_row_exact_and_between():
    rows = STANDARDS["bench_press"]["male"]
    assert m.interpolate_row(rows, 230.0) == pytest.approx((169, 218, 275, 339, 406))
    # Midway 200→210: beg 144→153
    mid = m.interpolate_row(rows, 205.0)
    assert mid[0] == pytest.approx(148.5)


def test_interpolate_row_clamps_outside_range():
    rows = STANDARDS["bench_press"]["male"]
    assert m.interpolate_row(rows, 50.0) == pytest.approx((60, 90, 128, 172, 221))
    assert m.interpolate_row(rows, 400.0) == pytest.approx((229, 285, 351, 422, 497))
    assert m.bodyweight_clamped("Chest", 50.0, "male") is True
    assert m.bodyweight_clamped("Chest", 230.0, "male") is False


def test_tier_references_apply_handles_and_difficulty():
    # Chest male 230: beginner total 169 → /2 /1.23
    refs = m.tier_references("Chest", 230.0, "male")
    assert refs["beginner"] == pytest.approx(169 / 2 / 1.23)
    assert refs["elite"] == pytest.approx(406 / 2 / 1.23)
    # Obliques: single handle, Novice is score-100 tier
    obl = m.tier_references("Obliques", 230.0, "male")
    assert obl["beginner"] == pytest.approx(24 / 1 / 1.23)
    assert obl["novice"] == pytest.approx(53 / 1 / 1.23)


def test_default_reference_uses_score_tier():
    chest = m.default_reference("Chest", 230.0, "male")
    assert chest == pytest.approx(169 / 2 / 1.23)
    obl = m.default_reference("Obliques", 230.0, "male")
    assert obl == pytest.approx(53 / 1 / 1.23)  # novice, not beginner


def test_female_references_differ_from_male():
    male = m.default_reference("Chest", 150.0, "male")
    female = m.default_reference("Chest", 150.0, "female")
    assert female != pytest.approx(male)
    # Female beginner bench @150 = 48 total → /2 /1.23
    assert female == pytest.approx(48 / 2 / 1.23)


def test_tier_reached_boundaries():
    refs = m.tier_references("Chest", 230.0, "male")
    beg = refs["beginner"]
    assert m.tier_reached(beg * 0.99, refs) == "below Beginner"
    assert m.tier_reached(beg, refs) == "Beginner"
    assert m.tier_reached(refs["novice"], refs) == "Novice"
    assert m.tier_reached(refs["intermediate"], refs) == "Intermediate"
    assert m.tier_reached(refs["advanced"], refs) == "Advanced"
    assert m.tier_reached(refs["elite"], refs) == "Elite"
    assert m.tier_reached(refs["elite"] * 2, refs) == "Elite"


def test_default_bodyweight_by_sex():
    assert m.DEFAULT_BODYWEIGHT["male"] == 200.0
    assert m.DEFAULT_BODYWEIGHT["female"] == 150.0
    assert m.effective_bodyweight(None, "male") == 200.0
    assert m.effective_bodyweight(None, "female") == 150.0
    assert m.effective_bodyweight(230.0, "male") == 230.0


def test_acceptance_chest_and_hamstrings_at_230():
    # Owner e1RMs from earlier sanity check
    chest_ref = m.default_reference("Chest", 230.0, "male")
    ham_ref = m.default_reference("Hamstrings", 230.0, "male")
    assert 68.0 / chest_ref * 100 == pytest.approx(99, abs=1.5)
    assert 125.0 / ham_ref * 100 == pytest.approx(109, abs=1.5)
