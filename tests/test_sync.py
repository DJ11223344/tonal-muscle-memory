import sqlite3
from datetime import datetime

import pytest

from toneget import api, db, sync

WEDNESDAY = datetime(2026, 3, 4, 5, 0)
SUNDAY = datetime(2026, 3, 8, 5, 0)


class FakeClient:
    """Like Tonal: workouts oldest first, pages of 2 from an offset. Counts calls."""

    def __init__(self, fx, fail_on_page=None, lookup_hook=None):
        self.fx = fx
        self.fail_on_page = fail_on_page
        self.lookup_hook = lookup_hook
        self.pages_served = 0
        self.offsets = []
        self.template_calls = 0
        self.movement_calls = 0

    def workout_pages(self, limit=100, start_offset=0):
        ws = sorted(self.fx["workouts"], key=lambda w: w["beginTime"])  # oldest first
        i = start_offset
        while True:
            if self.fail_on_page == self.pages_served + 1:
                raise RuntimeError("HTTP 503 for workout-activities")
            self.pages_served += 1
            self.offsets.append(i)
            page = ws[i:i + 2]
            yield page
            i += 2
            if not page or i >= len(ws):
                return

    def workout_template(self, id):
        self.template_calls += 1
        if self.lookup_hook:
            self.lookup_hook()
        return self.fx["templates"].get(id)

    list_calls = 0

    def movement(self, id):
        self.movement_calls += 1
        return self.fx["movements"].get(id)

    def movements(self):
        self.list_calls += 1
        return list(self.fx["movements"].values())

    def strength_history(self):
        return self.fx["strengthScoreHistory"]

    def current_strength(self):
        return api.parse_current_strength(self.fx["currentStrengthScores"])


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def _count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_first_sync_imports_all_and_names(conn, workouts_fixture):
    fake = FakeClient(workouts_fixture)
    res = sync.run_sync(conn, fake, WEDNESDAY)
    assert res.workouts_added == 3 and res.full_refresh is True
    assert _count(conn, "workouts") == 3
    assert fake.template_calls == 3 and fake.movement_calls == 3
    names = dict(conn.execute("SELECT id, name FROM movements").fetchall())
    assert names == {"m-bench": "Bench Press", "m-squat": "Goblet Squat", "m-row": "Seated Row"}
    assert conn.execute("SELECT title FROM templates WHERE id='t-prog-1'").fetchone()[0] == "Synthetic Program Day 1"
    assert _count(conn, "strength_history") == 2


def test_second_sync_makes_no_name_lookups(conn, workouts_fixture):
    sync.run_sync(conn, FakeClient(workouts_fixture), WEDNESDAY)
    fake = FakeClient(workouts_fixture)
    res = sync.run_sync(conn, fake, WEDNESDAY)
    assert res.workouts_added == 0
    assert fake.template_calls == 0 and fake.movement_calls == 0


def test_incremental_fetches_only_the_tail(conn, workouts_fixture, monkeypatch):
    """Weekdays: start near the end of the (oldest-first) list instead of refetching it all."""
    monkeypatch.setattr(sync, "INCREMENTAL_OVERLAP", 1)
    sync.run_sync(conn, FakeClient(workouts_fixture), WEDNESDAY)
    fake = FakeClient(workouts_fixture)
    res = sync.run_sync(conn, fake, WEDNESDAY)
    assert res.full_refresh is False
    assert fake.offsets == [2]  # 3 known - overlap 1


def test_incremental_picks_up_new_workout(conn, workouts_fixture, monkeypatch):
    monkeypatch.setattr(sync, "INCREMENTAL_OVERLAP", 1)
    fx = dict(workouts_fixture)
    sync.run_sync(conn, FakeClient(fx), WEDNESDAY)
    new = dict(fx["workouts"][2], id="w-0004", beginTime="2026-03-05T15:00:00.000Z")
    fx2 = dict(fx, workouts=fx["workouts"] + [new])
    res = sync.run_sync(conn, FakeClient(fx2), WEDNESDAY)
    assert res.workouts_added == 1 and res.full_refresh is False


def test_incremental_falls_back_to_full_when_list_shifted(conn, workouts_fixture, monkeypatch):
    monkeypatch.setattr(sync, "INCREMENTAL_OVERLAP", 1)
    sync.run_sync(conn, FakeClient(workouts_fixture), WEDNESDAY)
    # Tonal hard-deleted the two oldest workouts: our offset now points past the end.
    newest_only = dict(workouts_fixture, workouts=workouts_fixture["workouts"][:1])
    fake = FakeClient(newest_only)
    res = sync.run_sync(conn, fake, WEDNESDAY)
    assert res.full_refresh is True and fake.offsets[-1] == 0


def test_sunday_forces_full_refresh(conn, workouts_fixture, monkeypatch):
    monkeypatch.setattr(sync, "INCREMENTAL_OVERLAP", 1)
    sync.run_sync(conn, FakeClient(workouts_fixture), WEDNESDAY)
    fake = FakeClient(workouts_fixture)
    res = sync.run_sync(conn, fake, SUNDAY)
    assert res.full_refresh is True and fake.offsets == [0, 2]


def test_network_calls_do_not_hold_the_write_lock(tmp_path, workouts_fixture):
    """The dashboard can save a marker while a long first sync is fetching names."""
    path = tmp_path / "t.db"
    conn = db.connect(path)
    seen = []

    def write_from_web():
        other = sqlite3.connect(path, timeout=0.2)
        with other:
            other.execute("INSERT INTO markers (date, label) VALUES ('2026-03-01', 'during sync')")
        other.close()
        seen.append("ok")

    sync.run_sync(conn, FakeClient(workouts_fixture, lookup_hook=write_from_web), WEDNESDAY)
    assert seen and _count(conn, "workouts") == 3


def test_full_refresh_flag(conn, workouts_fixture, monkeypatch):
    monkeypatch.setattr(sync, "INCREMENTAL_OVERLAP", 1)
    sync.run_sync(conn, FakeClient(workouts_fixture), WEDNESDAY)
    fake = FakeClient(workouts_fixture)
    assert sync.run_sync(conn, fake, WEDNESDAY, full_refresh=True).full_refresh is True
    assert fake.pages_served == 2


def test_sync_failure_rolls_back(tmp_path, workouts_fixture, monkeypatch):
    dbfile = tmp_path / "t.db"
    monkeypatch.setenv("TONEGET_DB", str(dbfile))
    monkeypatch.setenv("TONAL_EMAIL", "a@example.com")
    monkeypatch.setenv("TONAL_PASSWORD", "hunter2-secret")
    monkeypatch.setattr(api, "login", lambda e, p: FakeClient(workouts_fixture, fail_on_page=2))
    assert sync.main([]) == 1
    conn = db.connect(dbfile)
    assert _count(conn, "workouts") == 0
    assert _count(conn, "sets") == 0
    row = conn.execute("SELECT status, error FROM sync_runs ORDER BY id DESC").fetchone()
    assert row["status"] == "failed"
    assert row["error"] == "RuntimeError: HTTP 503 for workout-activities"
    assert "hunter2" not in row["error"]


def test_main_success(tmp_path, workouts_fixture, monkeypatch, capsys):
    monkeypatch.setenv("TONEGET_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("TONAL_EMAIL", "a@example.com")
    monkeypatch.setenv("TONAL_PASSWORD", "hunter2-secret")
    monkeypatch.setattr(api, "login", lambda e, p: FakeClient(workouts_fixture))
    assert sync.main([]) == 0
    out = capsys.readouterr().out
    assert "added 3" in out and "hunter2" not in out
    conn = db.connect(tmp_path / "t.db")
    assert db.last_successful_sync(conn) is not None


def test_main_reads_credentials_from_env_file(tmp_path, workouts_fixture, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("TONAL_EMAIL=file@example.com\nTONAL_PASSWORD=from-file\n", encoding="utf-8")
    monkeypatch.setattr(sync.config, "ENV_FILE", env_file)
    monkeypatch.setenv("TONEGET_DB", str(tmp_path / "t.db"))
    seen = {}

    def fake_login(e, p):
        seen["creds"] = (e, p)
        return FakeClient(workouts_fixture)

    monkeypatch.setattr(api, "login", fake_login)
    assert sync.main([]) == 0
    assert seen["creds"] == ("file@example.com", "from-file")


def test_main_missing_credentials_returns_1(tmp_path, monkeypatch):
    monkeypatch.setenv("TONEGET_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(api, "login", lambda e, p: pytest.fail("must not log in"))
    assert sync.main([]) == 1
    conn = db.connect(tmp_path / "t.db")
    row = conn.execute("SELECT status, error FROM sync_runs").fetchone()
    assert row["status"] == "failed"
    assert "TONAL_EMAIL" in row["error"]


def test_muscle_snapshot_written(conn, workouts_fixture):
    sync.run_sync(conn, FakeClient(workouts_fixture), WEDNESDAY)
    rows = conn.execute("SELECT * FROM muscle_scores ORDER BY muscle").fetchall()
    assert [r["muscle"] for r in rows] == ["Abs", "Back", "Chest", "Quads"]
    assert {r["snapshot_date"] for r in rows} == {"2026-03-04"}
    chest = [r for r in rows if r["muscle"] == "Chest"][0]
    assert chest["score"] == 512 and chest["region"] == "Upper Body"


def test_many_unknown_movements_use_one_list_call(conn, workouts_fixture):
    fx = dict(workouts_fixture)
    w = dict(fx["workouts"][2])
    w["workoutSetActivity"] = [{"movementId": f"m-{i}", "avgWeight": 1, "repCount": 1} for i in range(8)]
    fx["workouts"] = [w]
    fx["movements"] = {f"m-{i}": {"id": f"m-{i}", "name": f"Move {i}"} for i in range(10)}
    fake = FakeClient(fx)
    res = sync.run_sync(conn, fake, WEDNESDAY)
    assert fake.list_calls == 1 and fake.movement_calls == 0
    names = dict(conn.execute("SELECT id, name FROM movements").fetchall())
    assert names == {f"m-{i}": f"Move {i}" for i in range(8)}  # only ids we use are stored
    assert res.lookups == 1 + 1  # 1 template + 1 movement list


def test_movement_lookups_stop_after_three_misses(conn, workouts_fixture, monkeypatch):
    monkeypatch.setattr(sync, "MOVEMENT_LIST_THRESHOLD", 100)
    fx = dict(workouts_fixture)
    w = dict(fx["workouts"][2])
    w["workoutSetActivity"] = [{"movementId": f"m-unknown-{i}", "avgWeight": 1, "repCount": 1}
                               for i in range(6)]
    fx["workouts"] = [w]
    fake = FakeClient(fx)
    sync.run_sync(conn, fake, WEDNESDAY)
    assert fake.movement_calls == 3


class LookupFailClient(FakeClient):
    def movements(self):
        raise api.TonalAPIError("HTTP 500 for movements")

    def workout_template(self, id):
        raise api.TonalAPIError("HTTP 502 for " + id)


def test_name_lookup_failures_do_not_abort_sync(conn, workouts_fixture, monkeypatch):
    monkeypatch.setattr(sync, "MOVEMENT_LIST_THRESHOLD", 1)
    res = sync.run_sync(conn, LookupFailClient(workouts_fixture), WEDNESDAY)
    assert res.workouts_added == 3
    assert _count(conn, "workouts") == 3 and _count(conn, "strength_history") == 2
    assert _count(conn, "templates") == 0 and _count(conn, "movements") == 0  # retried next run
    assert res.warnings == ["workout names: HTTP 502 for t-custom-1",
                            "movement names: HTTP 500 for movements"]


def test_main_records_lookup_warning_as_ok(tmp_path, workouts_fixture, monkeypatch, capsys):
    monkeypatch.setenv("TONEGET_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("TONAL_EMAIL", "a@example.com")
    monkeypatch.setenv("TONAL_PASSWORD", "pw")
    monkeypatch.setattr(sync, "MOVEMENT_LIST_THRESHOLD", 1)
    monkeypatch.setattr(api, "login", lambda e, p: LookupFailClient(workouts_fixture))
    assert sync.main([]) == 0
    row = db.connect(tmp_path / "t.db").execute("SELECT status, error FROM sync_runs").fetchone()
    assert row["status"] == "ok" and "Name lookups skipped" in row["error"]
    assert "warning" in capsys.readouterr().out.lower()


def test_movement_fields_variants():
    assert api.movement_fields({"name": "Row", "muscleGroups": ["Back", "Biceps"]}) == ("Row", "Back")
    assert api.movement_fields({"displayName": "Curl", "muscleGroup": "Biceps"}) == ("Curl", "Biceps")
    assert api.movement_fields({}) == (None, None)
