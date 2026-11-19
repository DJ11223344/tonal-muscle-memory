from datetime import date

from toneget import db, queries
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

def tag(conn):
    with conn:
        db.upsert_movement(conn, "m-bench", None, "Chest")
        db.upsert_movement(conn, "m-row", None, "Back")
        db.upsert_movement(conn, "m-squat", None, "Quads")


def _settings(conn):
    return {s.muscle: s for s in queries.score_settings(conn)}


def test_score_settings_defaults(seeded):
    tag(seeded)
    settings = _settings(seeded)
    assert list(settings) == ["Chest"]  # Back/Quads have no counting sets
    chest = settings["Chest"]
    assert chest.anchors == ("m-bench",) and chest.modifier == 1.0
    assert chest.is_default and chest.note is None and chest.region == "upper"
    assert chest.options == [("m-bench", "Bench Press", 1)]


def test_saved_prefs_used(seeded):
    tag(seeded)
    db.save_score_prefs(seeded, "Chest", "m-bench", None, 0.8)
    chest = _settings(seeded)["Chest"]
    assert chest.modifier == 0.8 and not chest.is_default


def test_saved_anchor_now_excluded_falls_back(seeded):
    tag(seeded)
    with seeded:
        db.upsert_workout(seeded, {"id": "w-fly", "beginTime": "2026-03-10T15:00:00Z", "workoutSetActivity": [
            {"id": "s-fly", "movementId": "m-fly", "avgWeight": 50, "repCount": 10, "oneRepMax": 60}]})
        db.upsert_movement(seeded, "m-fly", "Chest Fly", "Chest")
    db.save_score_prefs(seeded, "Chest", "m-fly", None, 1.0)
    assert _settings(seeded)["Chest"].anchors == ("m-fly",)
    db.set_movement_prefs(seeded, "m-fly", None, True)
    chest = _settings(seeded)["Chest"]
    assert chest.anchors == ("m-bench",) and chest.is_default
    assert "no longer" in chest.note
    assert [o[0] for o in chest.options] == ["m-bench"]


def test_saved_second_anchor_now_excluded_is_noted(seeded):
    tag(seeded)
    with seeded:
        db.upsert_workout(seeded, {"id": "w-fly", "beginTime": "2026-03-10T15:00:00Z", "workoutSetActivity": [
            {"id": "s-fly", "movementId": "m-fly", "avgWeight": 50, "repCount": 10, "oneRepMax": 60}]})
        db.upsert_movement(seeded, "m-fly", "Chest Fly", "Chest")
    db.save_score_prefs(seeded, "Chest", "m-bench", "m-fly", 1.0)
    assert _settings(seeded)["Chest"].anchors == ("m-bench", "m-fly")
    db.set_movement_prefs(seeded, "m-fly", None, True)
    chest = _settings(seeded)["Chest"]
    assert chest.anchors == ("m-bench",) and not chest.is_default
    assert "Chest Fly" in chest.note and "second anchor" in chest.note


def test_load_my_scores(seeded):
    tag(seeded)
    scores, settings = queries.load_my_scores(seeded, date(2026, 3, 31))
    chest = scores.muscles["Chest"]
    assert chest[0].day == date(2026, 3, 1)
    assert chest[-1].day == date(2026, 3, 31) and chest[-1].value == 145.0 and chest[-1].stale
    assert scores.regions["overall"][-1].value == 145.0
    assert [s.muscle for s in settings] == ["Chest"]


def test_load_my_scores_starts_at_data_start(seeded):
    tag(seeded)
    db.set_data_start(seeded, date(2026, 2, 20))
    scores, _ = queries.load_my_scores(seeded, date(2026, 3, 31))
    first = scores.muscles["Chest"][0]
    assert first.day == date(2026, 2, 20) and first.estimated


def test_load_my_scores_no_sets(tmp_path):
    conn = db.connect(tmp_path / "e.db")
    scores, settings = queries.load_my_scores(conn, date(2026, 3, 31))
    assert scores.muscles == {} and scores.regions == {} and settings == []
