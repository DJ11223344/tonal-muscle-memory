import re
from datetime import date, datetime, timedelta, timezone

from conftest import chart_json
from toneget import db, queries
from toneget.metrics import DateRange

TODAY = date(2026, 3, 31)


# --- muscles --------------------------------------------------------------

def test_muscles_empty_db(make_client):
    r = make_client(today=TODAY).get("/muscles")
    assert r.status_code == 200
    assert "No muscle scores yet" in r.get_data(as_text=True)


def test_muscles_single_snapshot_shows_note_no_trend(seeded, make_client):
    html = make_client(today=TODAY).get("/muscles?range=all").get_data(as_text=True)
    assert "Per-muscle history starts at your first sync." in html
    assert 'data-chart="muscle-' not in html
    assert 'data-chart="regions"' in html


def test_muscles_trend_when_two_snapshots(seeded, make_client):
    with seeded:
        db.save_muscle_snapshot(seeded, date(2026, 3, 10), {"Chest": {"score": 530, "region": "Upper Body",
                                                                      "updatedAt": "2026-03-09T00:00:00Z"}})
    html = make_client(today=TODAY).get("/muscles?range=all").get_data(as_text=True)
    ids = re.findall(r'data-chart="(muscle-\d+)"', html)
    assert len(ids) == 1
    assert chart_json(html, ids[0])["datasets"][0]["label"] == "Chest"


def test_muscles_ranked_descending_with_frozen_tag(seeded, make_client):
    html = make_client(today=TODAY).get("/muscles?range=all").get_data(as_text=True)
    rank = html.split('class="rank"', 1)[1]
    order = [rank.index(n) for n in ("Back", "Chest", "Quads", "Abs")]
    assert order == sorted(order)
    abs_row = rank[rank.index("Abs"):].split("</li>", 1)[0]
    assert "Frozen since 01 Oct 2025" in abs_row
    chest_row = rank[rank.index("Chest"):].split("</li>", 1)[0]
    assert "Frozen" not in chest_row


def test_muscles_imbalance_note(seeded, make_client):
    html = make_client(today=TODAY).get("/muscles?range=all").get_data(as_text=True)
    assert "Back is 2.0× Abs" in html


def test_latest_muscle_scores_uses_latest_snapshot(seeded):
    with seeded:
        db.save_muscle_snapshot(seeded, date(2026, 3, 10), {"Chest": {"score": 530, "region": "Upper Body",
                                                                      "updatedAt": None}})
    rows = queries.latest_muscle_scores(seeded)
    assert [(r["muscle"], r["score"]) for r in rows] == [("Chest", 530)]
    snaps = queries.load_muscle_snapshots(seeded, DateRange(None, TODAY, "all"))
    assert snaps["Chest"] == [(date(2026, 3, 4), 512), (date(2026, 3, 10), 530)]


# --- workouts -------------------------------------------------------------

def test_workouts_empty_db(make_client):
    r = make_client(today=TODAY).get("/workouts")
    assert r.status_code == 200
    assert "No workouts" in r.get_data(as_text=True)


def test_workouts_list_titles_and_excludes_deleted(seeded, make_client):
    html = make_client(today=TODAY).get("/workouts?range=all").get_data(as_text=True)
    assert "Synthetic Program Day 1" in html and "Synthetic Program Day 2" in html
    assert "My Synthetic Custom" not in html  # the deleted workout


def _bulk(conn, n):
    start = datetime(2026, 1, 1, 15, tzinfo=timezone.utc)
    with conn:
        for i in range(n):
            ts = (start + timedelta(days=i)).isoformat()
            db.upsert_workout(conn, {"id": f"b{i:03d}", "beginTime": ts, "workoutType": "Linear",
                                     "totalVolume": i, "totalDuration": 600 + i, "workoutSetActivity": None})


def test_workouts_pagination(db_file, make_client):
    _bulk(db.connect(db_file), 60)
    c = make_client(today=TODAY)
    p1 = c.get("/workouts?range=all").get_data(as_text=True)
    p2 = c.get("/workouts?range=all&page=2").get_data(as_text=True)
    assert p1.count('class="wrow"') == 50 and p2.count('class="wrow"') == 10
    assert "page=2" in p1 and "Page 1 of 2" in p1
    assert c.get("/workouts?range=all&page=99").status_code == 200
    assert c.get("/workouts?range=all&page=abc").status_code == 200


def test_workouts_sort_volume(db_file, make_client):
    _bulk(db.connect(db_file), 3)
    html = make_client(today=TODAY).get("/workouts?range=all&sort=volume").get_data(as_text=True)
    ids = re.findall(r'href="/workouts/(b\d+)', html)
    assert ids == ["b002", "b001", "b000"]


def test_workout_detail(seeded, make_client):
    r = make_client(today=TODAY).get("/workouts/w-0001?range=all")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert html.index("Bench Press") < html.index("Seated Row")  # set order
    assert "warmup" in html and "chains" in html


def test_workout_detail_deleted_404(seeded, make_client):
    c = make_client(today=TODAY)
    assert c.get("/workouts/w-0003").status_code == 404
    assert c.get("/workouts/nope").status_code == 404


def test_workout_detail_unknown_movement_shows_id(seeded, make_client):
    with seeded:
        seeded.execute("INSERT INTO sets (workout_id, movement_id, weight, rep_count, mode, sort_order)"
                       " VALUES ('w-0001', 'm-unknown-xyz', 50, 5, 'standard', 9)")
    html = make_client(today=TODAY).get("/workouts/w-0001").get_data(as_text=True)
    assert "m-unknown-xyz" in html
