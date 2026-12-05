from datetime import date, datetime, timezone

import pytest

from toneget import db


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "sub" / "t.db")
    yield c
    c.close()


def _tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_migration_4_score_ref_overrides(conn):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(score_ref_overrides)")]
    assert cols == ["muscle", "reference_lbs", "note"]
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE name='score_prefs'").fetchone() is None


def test_bodyweight_roundtrip(conn):
    assert db.bodyweight_lbs(conn) is None
    db.set_bodyweight_lbs(conn, 230.0)
    assert db.bodyweight_lbs(conn) == 230.0
    db.set_bodyweight_lbs(conn, None)
    assert db.bodyweight_lbs(conn) is None


def test_sex_roundtrip_defaults_male(conn):
    assert db.sex(conn) == "male"
    db.set_sex(conn, "female")
    assert db.sex(conn) == "female"
    db.set_sex(conn, "male")
    assert db.sex(conn) == "male"
    with pytest.raises(ValueError):
        db.set_sex(conn, "other")


def test_score_ref_override_upsert_and_clear(conn):
    db.save_score_ref_override(conn, "Obliques", 57.5, "SL Novice calibration")
    db.save_score_ref_override(conn, "Obliques", 60.0, "retune")
    row = conn.execute("SELECT * FROM score_ref_overrides WHERE muscle='Obliques'").fetchone()
    assert row["reference_lbs"] == 60.0 and row["note"] == "retune"
    db.clear_score_ref_override(conn, "Obliques")
    assert conn.execute("SELECT 1 FROM score_ref_overrides").fetchone() is None


def test_migrate_idempotent(conn):
    v1 = db.migrate(conn)
    v2 = db.migrate(conn)
    assert v1 == v2 == len(db.MIGRATIONS)
    assert {"workouts", "sets", "movements", "templates", "strength_history",
            "muscle_scores", "markers", "sync_runs", "schema_version"} <= _tables(conn)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_concurrent_first_connect_does_not_race(tmp_path):
    """Sync and web workers opening a brand-new DB at the same moment both succeed."""
    import threading
    for trial in range(8):
        path = tmp_path / f"race{trial}.db"
        errors = []
        barrier = threading.Barrier(5)

        def go():
            barrier.wait()
            try:
                db.connect(path).close()
            except Exception as e:  # pragma: no cover - this is the failure being tested
                errors.append(repr(e))

        threads = [threading.Thread(target=go) for _ in range(5)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert errors == [], errors
        assert db.migrate(db.connect(path)) == len(db.MIGRATIONS)


def test_upsert_workout_new_then_existing(conn, workouts_fixture):
    w = workouts_fixture["workouts"][2]
    with conn:
        assert db.upsert_workout(conn, w) is True
    n = conn.execute("SELECT COUNT(*) FROM sets WHERE workout_id=?", (w["id"],)).fetchone()[0]
    assert n == 3
    with conn:
        assert db.upsert_workout(conn, w) is False
    assert conn.execute("SELECT COUNT(*) FROM sets WHERE workout_id=?", (w["id"],)).fetchone()[0] == n
    row = conn.execute("SELECT * FROM workouts WHERE id=?", (w["id"],)).fetchone()
    assert row["workout_type"] == "Linear" and row["program_id"] == "p-1"
    assert row["duration"] == 2700 and row["total_volume"] == 4250
    assert row["deleted_at"] is None
    assert '"w-0001"' in row["raw_json"]
    assert db.known_workout_ids(conn) == {"w-0001"}


def test_upsert_workout_derives_mode(conn, workouts_fixture):
    with conn:
        db.upsert_workout(conn, workouts_fixture["workouts"][2])
    modes = dict(conn.execute("SELECT set_id, mode FROM sets").fetchall())
    assert modes == {"s-0101": "warmup", "s-0102": "spotter", "s-0103": "chains"}


def test_derive_mode_iso():
    assert db.derive_mode({"isoModeSpeed": 3, "spotterMode": "OFF"}) == "iso"
    assert db.derive_mode({"isoModeSpeed": 0, "spotterMode": "OFF"}) == "off"


def test_upsert_workout_soft_delete(conn, workouts_fixture):
    with conn:
        db.upsert_workout(conn, workouts_fixture["workouts"][0])
    row = conn.execute("SELECT deleted_at FROM workouts WHERE id='w-0003'").fetchone()
    assert row["deleted_at"] is not None


def test_upsert_workout_tolerates_nulls(conn, workouts_fixture):
    with conn:
        assert db.upsert_workout(conn, workouts_fixture["workouts"][1]) is True
    rows = conn.execute("SELECT * FROM sets WHERE workout_id='w-0002' ORDER BY sort_order").fetchall()
    assert len(rows) == 2  # the set with no movementId is skipped
    assert rows[0]["weight"] is None and rows[0]["one_rep_max"] is None
    assert rows[0]["mode"] == "standard"
    assert rows[1]["mode"] == "eccentric"
    no_begin = {"id": "w-x", "workoutType": "Linear", "workoutSetActivity": None}
    with conn:
        assert db.upsert_workout(conn, no_begin) is False
    assert "w-x" not in db.known_workout_ids(conn)
    null_sets = {"id": "w-y", "beginTime": "2026-01-01T00:00:00Z", "workoutSetActivity": None}
    with conn:
        assert db.upsert_workout(conn, null_sets) is True


def test_movement_ids_in_sets(conn, workouts_fixture):
    with conn:
        for w in workouts_fixture["workouts"]:
            db.upsert_workout(conn, w)
    assert db.movement_ids_in_sets(conn) == {"m-bench", "m-squat", "m-row"}


def test_templates(conn):
    with conn:
        db.upsert_template(conn, "t1", "Title", "Linear")
        db.upsert_template(conn, "t1", "Title 2", "Linear")
    assert db.known_template_ids(conn) == {"t1"}
    assert conn.execute("SELECT title FROM templates").fetchone()[0] == "Title 2"


def test_upsert_movement_preserves_prefs(conn):
    with conn:
        db.upsert_movement(conn, "m1", "Bench", "Chest")
    db.set_movement_prefs(conn, "m1", "My Bench", True)
    with conn:
        db.upsert_movement(conn, "m1", "Bench Press", None)
    row = conn.execute("SELECT * FROM movements WHERE id='m1'").fetchone()
    assert row["name"] == "Bench Press"
    assert row["name_override"] == "My Bench"
    assert row["excluded_from_strength"] == 1
    assert db.known_movement_ids(conn) == {"m1"}


def test_replace_strength_history_one_row_per_day(conn, workouts_fixture):
    with conn:
        db.replace_strength_history(conn, workouts_fixture["strengthScoreHistory"])
    rows = conn.execute("SELECT * FROM strength_history ORDER BY date").fetchall()
    assert [r["date"] for r in rows] == ["2026-03-01", "2026-03-02"]
    assert rows[0]["overall"] == 400  # latest entry of that day wins
    with conn:
        db.replace_strength_history(conn, workouts_fixture["strengthScoreHistory"][:1])
    assert conn.execute("SELECT COUNT(*) FROM strength_history").fetchone()[0] == 1


def test_replace_strength_history_skips_bad_rows(conn):
    with conn:
        db.replace_strength_history(conn, [{"overall": 1}, {"activityTime": "garbage", "overall": 2},
                                           {"activityTime": "2026-01-02T12:00:00Z", "overall": 3}])
    assert conn.execute("SELECT date FROM strength_history").fetchall()[0][0] == "2026-01-02"


def test_muscle_snapshot_same_day_overwrites(conn):
    d = date(2026, 3, 2)
    with conn:
        db.save_muscle_snapshot(conn, d, {"Chest": {"score": 500, "region": "Upper Body",
                                                    "updatedAt": "2026-03-01T00:00:00Z"}})
        db.save_muscle_snapshot(conn, d, {"Chest": {"score": 510, "region": "Upper Body",
                                                    "updatedAt": "2026-03-02T00:00:00Z"}})
    rows = conn.execute("SELECT * FROM muscle_scores").fetchall()
    assert len(rows) == 1
    assert rows[0]["score"] == 510 and rows[0]["updated_at"] == "2026-03-02T00:00:00Z"
    assert rows[0]["snapshot_date"] == "2026-03-02"


def test_sync_run_lifecycle(conn):
    r1 = db.start_sync_run(conn)
    db.finish_sync_run(conn, r1, "failed", 0, "ValueError: Invalid email or password")
    assert db.last_successful_sync(conn) is None
    r2 = db.start_sync_run(conn)
    db.finish_sync_run(conn, r2, "ok", 3)
    last = db.last_successful_sync(conn)
    assert last is not None and last.tzinfo is not None
    rows = conn.execute("SELECT status, workouts_added, error FROM sync_runs ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [("failed", 0, "ValueError: Invalid email or password"), ("ok", 3, None)]


def test_interrupted_runs_marked_failed_on_next_start(conn):
    stale = db.start_sync_run(conn)  # never finished: killed by systemd, power cut...
    db.start_sync_run(conn)
    row = conn.execute("SELECT status, error, finished_at FROM sync_runs WHERE id=?", (stale,)).fetchone()
    assert row["status"] == "failed"
    assert "interrupted" in row["error"].lower() and row["finished_at"] is not None


def test_strength_history_day_is_local_like_workouts(conn):
    # 01:00 on 2 Mar at UTC+14 is 11:00 UTC on 1 Mar: 1 Mar for any server between UTC-11 and UTC+12.
    with conn:
        db.replace_strength_history(conn, [{"activityTime": "2026-03-02T01:00:00+14:00", "overall": 5}])
    expected = datetime(2026, 3, 1, 11, 0, tzinfo=timezone.utc).astimezone().date().isoformat()
    assert conn.execute("SELECT date FROM strength_history").fetchone()[0] == expected


def test_markers_crud(conn):
    a = db.add_marker(conn, date(2026, 2, 1), "Calibration", True)
    b = db.add_marker(conn, date(2026, 1, 1), "Start", False, starts_era=True, note="n")
    rows = db.list_markers(conn)
    assert [r["id"] for r in rows] == [b, a]  # sorted by date
    assert rows[1]["is_baseline"] == 1 and rows[0]["starts_era"] == 1
    db.update_marker(conn, a, date(2026, 2, 2), "Recal", False, True, "x")
    r = [m for m in db.list_markers(conn) if m["id"] == a][0]
    assert (r["date"], r["label"], r["is_baseline"], r["starts_era"], r["note"]) == ("2026-02-02", "Recal", 0, 1, "x")
    db.delete_marker(conn, b)
    assert [m["id"] for m in db.list_markers(conn)] == [a]
