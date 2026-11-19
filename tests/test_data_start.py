"""The data start: nothing dated before it appears anywhere, in any range."""

import sqlite3
from datetime import date

import pytest

from conftest import chart_json, seed
from toneget import config, db, queries
from toneget.metrics import DateRange

TODAY = date(2026, 3, 31)
ALL = DateRange(None, TODAY, "all")


def test_new_db_gets_owner_default(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_DATA_START", "2026-08-16")
    conn = db.connect(tmp_path / "t.db")
    assert db.data_start(conn) == date(2026, 8, 16)


def test_no_default_means_no_data_start(tmp_path):
    assert db.data_start(db.connect(tmp_path / "t.db")) is None


def test_existing_v1_db_is_upgraded_with_default(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
    raw.executescript(db.MIGRATIONS[0] + "\nINSERT INTO schema_version VALUES (1);")
    raw.commit()
    raw.close()
    monkeypatch.setattr(config, "DEFAULT_DATA_START", "2026-08-16")
    conn = db.connect(path)
    assert db.data_start(conn) == date(2026, 8, 16)
    # A later change by the owner survives re-opening (seeding happens once).
    db.set_data_start(conn, None)
    conn.close()
    assert db.data_start(db.connect(path)) is None


def test_set_and_clear(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.set_data_start(conn, date(2026, 3, 2))
    assert db.data_start(conn) == date(2026, 3, 2)
    db.set_data_start(conn, None)
    assert db.data_start(conn) is None


@pytest.fixture
def floored(seeded):
    db.set_data_start(seeded, date(2026, 3, 2))  # hides w-0001 (1 Mar) and 1 Mar scores
    return seeded


def test_queries_respect_data_start_even_for_all_time(floored):
    assert {w.id for w in queries.load_workouts(floored, ALL)} == {"w-0002"}
    assert {s.workout_id for s in queries.load_sets(floored, ALL)} == {"w-0002"}
    assert [d for d, _ in queries.load_region_history(floored, ALL)["overall"]] == [date(2026, 3, 2)]
    rows, total = queries.list_workouts(floored, ALL, "date", 1)
    assert total == 1 and rows[0]["id"] == "w-0002"
    assert queries.get_workout(floored, "w-0001") is None
    assert queries.clamp(floored, ALL).start == date(2026, 3, 2)


def test_pages_hide_data_before_start(floored, make_client):
    c = make_client(today=TODAY)
    html = c.get("/?range=all").get_data(as_text=True)
    assert "1 Workout &amp;" in html  # headline counts only workouts after data start
    assert chart_json(html, "strength")["xmin"] == "2026-03-02"
    assert "02 Mar 2026" in html  # range note shows the effective start
    assert "Bench Press" not in c.get("/lifts?range=all").get_data(as_text=True)  # only benched on 1 Mar
    assert c.get("/workouts/w-0001").status_code == 404
    custom = c.get("/?range=custom&start=2026-01-01&end=2026-03-31").get_data(as_text=True)
    assert chart_json(custom, "strength")["xmin"] == "2026-03-02"


def test_baseline_before_data_start_is_ignored(floored, make_client):
    db.add_marker(floored, date(2026, 1, 1), "Old baseline", True)
    html = make_client(today=TODAY).get("/").get_data(as_text=True)
    assert chart_json(html, "strength")["xmin"] == "2026-03-02"


def test_markers_page_sets_and_clears_data_start(seeded, make_client):
    c = make_client(today=TODAY)
    page = c.get("/markers").get_data(as_text=True)
    assert "Data start" in page
    r = c.post("/settings/data-start", data={"data_start": "2026-03-02"})
    assert r.status_code == 302 and db.data_start(seeded) == date(2026, 3, 2)
    assert c.post("/settings/data-start", data={"data_start": "nope"}).status_code == 400
    assert db.data_start(seeded) == date(2026, 3, 2)
    c.post("/settings/data-start", data={"data_start": ""})
    assert db.data_start(seeded) is None
