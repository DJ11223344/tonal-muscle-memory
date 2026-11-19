from datetime import date

import pytest

from conftest import chart_json
from toneget import db

TODAY = date(2026, 3, 31)


def tag(conn, bench_muscle="Chest"):
    with conn:
        db.upsert_movement(conn, "m-bench", None, bench_muscle)
        db.upsert_movement(conn, "m-row", None, "Back")
        db.upsert_movement(conn, "m-squat", None, "Quads")


@pytest.fixture
def mine(seeded):
    tag(seeded)
    return seeded


def get(make_client, url):
    r = make_client(today=TODAY).get(url)
    assert r.status_code == 200, r.status_code
    return r.get_data(as_text=True)


def dataset(chart, label):
    return next(ds for ds in chart["datasets"] if ds["label"] == label)


# ---------------------------------------------------------------- toggle + overview

def test_toggle_only_on_overview_and_muscles(mine, make_client):
    assert 'name="score"' in get(make_client, "/")
    assert 'name="score"' in get(make_client, "/muscles")
    assert 'name="score"' not in get(make_client, "/lifts")
    assert 'name="score"' not in get(make_client, "/workouts")


def test_overview_mine_score_card(mine, make_client):
    html = get(make_client, "/?range=all&score=mine")
    assert "My overall score" in html
    chart = chart_json(html, "strength")
    assert dataset(chart, "Overall")["data"][-1]["y"] == 145.0
    assert chart["callouts"] == []


def test_overview_tonal_unchanged(seeded, make_client):
    html = get(make_client, "/?range=all")
    assert "Overall strength score" in html and "My overall score" not in html


def test_score_param_junk_is_tonal(seeded, make_client):
    html = get(make_client, "/?score=%3Cscript%3E")
    assert "Overall strength score" in html
    assert "score=%3Cscript" not in html and "score=<script" not in html


def test_nav_keeps_score(mine, make_client):
    html = get(make_client, "/?range=3m&score=mine")
    assert 'href="/muscles?range=3m&amp;score=mine"' in html


def test_overview_mine_no_sets(make_client):
    html = get(make_client, "/?score=mine")
    assert "No workouts yet" in html


def test_overview_mine_only_warmup_sets_explains(db_file, make_client):
    conn = db.connect(db_file)
    with conn:
        db.upsert_workout(conn, {"id": "w1", "beginTime": "2026-03-10T15:00:00Z", "workoutSetActivity": [
            {"id": "s1", "movementId": "m-bench", "avgWeight": 50, "repCount": 10, "oneRepMax": 60,
             "warmUp": True}]})
        db.upsert_movement(conn, "m-bench", "Bench Press", "Chest")
    conn.close()
    html = get(make_client, "/?range=all&score=mine")
    assert "My score needs strength sets" in html


# ---------------------------------------------------------------- muscles

def test_muscles_mine_ranked(mine, make_client):
    html = get(make_client, "/muscles?range=all&score=mine")
    assert "Bench Press" in html and "145" in html and "stale" in html
    assert "Frozen since" not in html and "hasn't updated that score" not in html


def test_muscles_mine_region_chart(mine, make_client):
    chart = chart_json(get(make_client, "/muscles?range=all&score=mine"), "regions")
    assert dataset(chart, "Upper")["data"][-1]["y"] == 145.0
    assert dataset(chart, "Lower")["data"] == []
    assert chart["callouts"] == []


def test_muscles_mine_unknown_muscle_listed_not_in_regions(seeded, make_client):
    tag(seeded, bench_muscle="Forearms")
    html = get(make_client, "/muscles?range=all&score=mine")
    assert "Forearms" in html
    assert dataset(chart_json(html, "regions"), "Overall")["data"] == []


def test_muscles_mine_trend_estimated_dashed(mine, make_client):
    db.set_data_start(mine, date(2026, 2, 20))
    html = get(make_client, "/muscles?range=all&score=mine")
    chart = chart_json(html, "muscle-0")
    est = dataset(chart, "Chest (estimated)")
    measured = dataset(chart, "Chest")
    assert est["dash"] is True and not measured.get("dash")
    assert est["data"][0]["x"] == "2026-02-20" and est["data"][-1]["x"] == "2026-03-01"
    assert measured["data"][0]["x"] == "2026-03-01"


def test_muscles_mine_empty(make_client):
    html = get(make_client, "/muscles?score=mine")
    assert "My score needs strength sets" in html


# ---------------------------------------------------------------- settings card

GOOD = {"muscle": "Chest", "anchor1": "m-bench", "anchor2": "", "modifier": "0.8"}
POST_URL = "/settings/my-score?range=all&score=mine"


def prefs_rows(conn):
    return [tuple(r) for r in conn.execute("SELECT muscle, anchor1, anchor2, modifier FROM score_prefs")]


def test_settings_card_only_in_mine(mine, make_client):
    assert 'action="/settings/my-score' in get(make_client, "/muscles?score=mine")
    assert 'action="/settings/my-score' not in get(make_client, "/muscles")


def test_settings_card_marks_default(mine, make_client):
    html = get(make_client, "/muscles?score=mine")
    assert "(default)" in html and 'value="1.00"' in html


def test_save_prefs_applies(mine, make_client):
    client = make_client(today=TODAY)
    r = client.post(POST_URL, data=GOOD)
    assert r.status_code == 302 and "score=mine" in r.headers["Location"]
    assert prefs_rows(mine) == [("Chest", "m-bench", None, 0.8)]
    html = client.get("/muscles?range=all&score=mine").get_data(as_text=True)
    assert "116" in html and "×0.8" in html and "(default)" not in html


@pytest.mark.parametrize("change, status", [
    ({"modifier": "abc"}, 400), ({"modifier": "9"}, 400), ({"modifier": "0.05"}, 400),
    ({"modifier": "nan"}, 400), ({"anchor1": "m-row"}, 400), ({"anchor2": "m-row"}, 400),
    ({"muscle": "Nope"}, 404),
])
def test_save_prefs_rejects_bad_input(mine, make_client, change, status):
    r = make_client(today=TODAY).post(POST_URL, data={**GOOD, **change})
    assert r.status_code == status
    assert prefs_rows(mine) == []


def test_save_prefs_anchor2_same_as_anchor1_is_none(mine, make_client):
    make_client(today=TODAY).post(POST_URL, data={**GOOD, "anchor2": "m-bench"})
    assert prefs_rows(mine) == [("Chest", "m-bench", None, 0.8)]


def test_save_prefs_cross_origin_refused(mine, make_client):
    r = make_client(today=TODAY).post(POST_URL, data=GOOD, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert prefs_rows(mine) == []
