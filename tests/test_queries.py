from datetime import date

import pytest

from toneget import db, metrics as m, queries
from toneget.metrics import DateRange

ALL = DateRange(None, date(2026, 12, 31), "all")


def test_load_sets_excludes_deleted(seeded):
    sets = queries.load_sets(seeded, ALL)
    assert {s.workout_id for s in sets} == {"w-0001", "w-0002"}
    bench = [s for s in sets if s.movement_id == "m-bench"]
    assert {(s.weight, s.reps, s.tonal_1rm, s.mode) for s in bench} == {
        (40, 12, 60, "warmup"), (110, 10, 145, "spotter")}
    assert all(isinstance(s.day, date) for s in sets)


def test_load_sets_respects_range(seeded):
    rng = DateRange(date(2026, 3, 2), date(2026, 3, 31), "custom")
    assert {s.workout_id for s in queries.load_sets(seeded, rng)} == {"w-0002"}


def test_load_workouts(seeded):
    ws = {w.id: w for w in queries.load_workouts(seeded, ALL)}
    assert set(ws) == {"w-0001", "w-0002"}
    w1 = ws["w-0001"]
    assert (w1.volume, w1.reps, w1.minutes, w1.sets, w1.in_program, w1.workout_type) == \
        (4250, 37, 45.0, 3, True, "Linear")


def test_region_history_and_baseline(seeded):
    h = queries.load_region_history(seeded, ALL)
    assert h["overall"] == [(date(2026, 3, 1), 400), (date(2026, 3, 2), 410)]
    assert h["core"] == [(date(2026, 3, 1), 300), (date(2026, 3, 2), 300)]
    assert queries.latest_baseline(seeded) is None
    db.add_marker(seeded, date(2026, 1, 1), "Old", True)
    db.add_marker(seeded, date(2026, 2, 1), "Calibration", True)
    db.add_marker(seeded, date(2026, 2, 5), "Not baseline", False)
    assert queries.latest_baseline(seeded) == date(2026, 2, 1)
    assert [mk.label for mk in queries.load_markers(seeded)] == ["Old", "Calibration", "Not baseline"]


def test_movement_names_and_exclusions(seeded):
    db.set_movement_prefs(seeded, "m-row", "My Row", True)
    with seeded:
        seeded.execute("INSERT INTO sets (workout_id, movement_id) VALUES ('w-0001', 'm-mystery')")
    names = queries.movement_names(seeded)
    assert names["m-bench"] == "Bench Press" and names["m-row"] == "My Row"
    assert queries.movement_name(seeded, "m-mystery") == "m-mystery"
    assert queries.excluded_movements(seeded) == {"m-row"}


# --------------------------------------------------------------------------
# My strength score
# --------------------------------------------------------------------------

def _settings(conn):
    return {s.muscle: s for s in queries.score_settings(conn)}


def test_load_my_scores_defaults_bodyweight_when_unset(seeded):
    scores, settings, bw, bw_default = queries.load_my_scores(seeded, date(2026, 3, 31))
    assert bw_default and bw == m.DEFAULT_BODYWEIGHT["male"]
    assert {s.muscle for s in settings} == set(m.TEST_LIFTS)
    assert "Chest" in scores.muscles


def test_load_my_scores_with_bodyweight(seeded):
    db.set_bodyweight_lbs(seeded, 200.0)
    scores, settings, bw, bw_default = queries.load_my_scores(seeded, date(2026, 3, 31))
    assert bw == 200.0 and not bw_default
    chest = next(s for s in settings if s.muscle == "Chest")
    assert chest.test_lift_name == "Bench Press"
    assert chest.test_lift_id == "m-bench"
    ref = m.default_reference("Chest", 200.0, "male")
    assert chest.reference == pytest.approx(ref)
    assert not chest.is_override
    assert "beginner" in chest.tiers
    chest_pts = scores.muscles["Chest"]
    assert chest_pts[0].day == date(2026, 3, 1)
    assert chest_pts[-1].day == date(2026, 3, 31)
    assert chest_pts[-1].value == pytest.approx(145.0 / ref * 100.0)
    assert chest_pts[-1].stale


def test_load_my_scores_female_default_bodyweight(seeded):
    db.set_sex(seeded, "female")
    _, settings, bw, bw_default = queries.load_my_scores(seeded, date(2026, 3, 31))
    assert bw_default and bw == 150.0
    chest = next(s for s in settings if s.muscle == "Chest")
    assert chest.reference == pytest.approx(m.default_reference("Chest", 150.0, "female"))


def test_reference_override_wins(seeded):
    db.set_bodyweight_lbs(seeded, 200.0)
    db.save_score_ref_override(seeded, "Chest", 50.0, "calibration")
    _, settings, _, _ = queries.load_my_scores(seeded, date(2026, 3, 31))
    chest = next(s for s in settings if s.muscle == "Chest")
    assert chest.reference == 50.0 and chest.is_override and "calibration" in (chest.note or "")


def test_excluded_test_lift_is_noted(seeded):
    db.set_bodyweight_lbs(seeded, 200.0)
    db.set_movement_prefs(seeded, "m-bench", None, True)
    chest = _settings(seeded)["Chest"]
    assert chest.test_lift_id is None and chest.note is not None
    scores, _, _, _ = queries.load_my_scores(seeded, date(2026, 3, 31))
    assert "Chest" not in scores.muscles


def test_load_my_scores_starts_at_data_start(seeded):
    db.set_bodyweight_lbs(seeded, 200.0)
    db.set_data_start(seeded, date(2026, 2, 20))
    scores, _, _, _ = queries.load_my_scores(seeded, date(2026, 3, 31))
    first = scores.muscles["Chest"][0]
    assert first.day == date(2026, 2, 20) and first.estimated


def test_load_my_scores_no_sets(tmp_path):
    conn = db.connect(tmp_path / "e.db")
    db.set_bodyweight_lbs(conn, 200.0)
    scores, settings, bw, bw_default = queries.load_my_scores(conn, date(2026, 3, 31))
    assert bw == 200.0 and not bw_default and scores == m.MyScores({}, {})
    assert {s.muscle for s in settings} == set(m.TEST_LIFTS)
    assert all(s.test_lift_id is None for s in settings)
