from datetime import date

import pytest

from conftest import chart_json
from toneget import db, metrics as m

TODAY = date(2026, 3, 31)
BW = 200.0
CHEST_SCORE = round(145.0 / m.default_reference("Chest", BW, "male") * 100.0, 1)


@pytest.fixture
def mine(seeded):
    db.set_bodyweight_lbs(seeded, BW)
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
    assert "Relative overall score" in html
    chart = chart_json(html, "strength")
    assert dataset(chart, "Overall")["data"][-1]["y"] == CHEST_SCORE
    assert chart["callouts"] == []


def test_overview_tonal_unchanged(seeded, make_client):
    html = get(make_client, "/?range=all")
    assert "Overall strength score" in html and "Relative overall score" not in html


def test_junk_score_param_is_tonal(make_client):
    # Pages always include <script> for Chart.js; assert the junk value is not reflected.
    r = make_client(today=TODAY).get("/muscles?score=%3Cscript%3E")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "score=%3Cscript" not in html and "score=<script" not in html
    assert "Reference overrides" not in html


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
    db.set_bodyweight_lbs(conn, BW)
    conn.close()
    html = get(make_client, "/?range=all&score=mine")
    assert "The relative score needs strength sets" in html


# ---------------------------------------------------------------- muscles

def test_mine_uses_default_bodyweight_when_unset(seeded, make_client):
    html = get(make_client, "/muscles?score=mine")
    assert 'title="Using default 200 lb' in html
    assert 'name="sex"' in html
    assert "Bench Press" in html


def test_muscles_mine_ranked(mine, make_client):
    html = get(make_client, "/muscles?range=all&score=mine")
    assert "Bench Press" in html and str(CHEST_SCORE).split(".")[0] in html and "stale" in html
    assert "vs median" in html
    assert "Beginner" not in html and "Intermediate" not in html
    assert "modifier" not in html.lower()
    assert "Frozen since" not in html and "hasn't updated that score" not in html


def test_muscles_mine_custom_range_uses_in_range_score(mine, make_client):
    # Fixture Mar-4 bench workout is deleted; add a live later session so "today" > early range.
    with mine:
        db.upsert_workout(mine, {
            "id": "w-late", "beginTime": "2026-03-20T15:00:00Z",
            "workoutSetActivity": [{
                "id": "s-late", "movementId": "m-bench", "avgWeight": 120, "repCount": 5,
                "oneRepMax": 160, "warmUp": False, "spotterMode": "OFF",
            }],
        })
    early_disp = f"{145.0 / m.default_reference('Chest', BW, 'male') * 100.0:,.0f}"
    late_disp = f"{160.0 / m.default_reference('Chest', BW, 'male') * 100.0:,.0f}"
    assert early_disp != late_disp
    html = get(make_client, "/muscles?range=custom&start=2026-03-01&end=2026-03-02&score=mine")
    import re
    vals = re.findall(r'class="val">([^<]+)', html)
    assert early_disp in vals, vals
    assert late_disp not in vals, vals


def test_muscles_mine_region_chart(mine, make_client):
    chart = chart_json(get(make_client, "/muscles?range=all&score=mine"), "regions")
    assert dataset(chart, "Upper")["data"][-1]["y"] == CHEST_SCORE
    assert dataset(chart, "Lower")["data"] == []
    assert chart["callouts"] == []


def test_muscles_mine_trend_estimated_dashed(mine, make_client):
    db.set_data_start(mine, date(2026, 2, 20))
    html = get(make_client, "/muscles?range=all&score=mine")
    chart = chart_json(html, "muscle-0")
    est = dataset(chart, "Chest (estimated)")
    measured = dataset(chart, "Chest")
    assert est["dash"] is True and not measured.get("dash")
    assert est["data"][0]["x"] == "2026-02-20" and est["data"][-1]["x"] == "2026-03-01"
    assert measured["data"][0]["x"] == "2026-03-01"


def test_muscles_mine_empty_no_sets(db_file, make_client):
    conn = db.connect(db_file)
    db.set_bodyweight_lbs(conn, BW)
    conn.close()
    html = get(make_client, "/muscles?score=mine")
    assert "The relative score needs strength sets" in html or "No scores yet" in html


# ---------------------------------------------------------------- settings

POST_BW = "/settings/bodyweight?range=all&score=mine"
POST_URL = "/settings/my-score?range=all&score=mine"


def test_profile_in_topbar_everywhere(mine, make_client):
    for url in ("/", "/muscles?score=mine", "/muscles", "/lifts"):
        html = get(make_client, url)
        assert 'class="profile"' in html
        assert 'action="/settings/bodyweight' in html
        assert 'name="sex"' in html
        assert 'name="bodyweight"' in html


def test_reference_overrides_only_in_mine(mine, make_client):
    assert 'action="/settings/my-score' in get(make_client, "/muscles?score=mine")
    assert "Reference overrides" in get(make_client, "/muscles?score=mine")
    assert 'action="/settings/my-score' not in get(make_client, "/muscles")


def test_save_bodyweight_and_sex(mine, make_client):
    client = make_client(today=TODAY)
    r = client.post(POST_BW, data={"bodyweight": "230", "sex": "female"},
                    headers={"Referer": "http://localhost/?score=mine"})
    assert r.status_code in (302, 303)
    assert "/?" in r.headers["Location"] or r.headers["Location"].endswith("/") or "score=mine" in r.headers["Location"]
    assert db.bodyweight_lbs(mine) == 230.0
    assert db.sex(mine) == "female"
    html = client.get("/?score=mine").get_data(as_text=True)
    assert 'value="female"' in html and "selected" in html


def test_bodyweight_rejects_out_of_range(mine, make_client):
    client = make_client(today=TODAY)
    assert client.post(POST_BW, data={"bodyweight": "10", "sex": "male"}).status_code == 400
    assert client.post(POST_BW, data={"bodyweight": "abc", "sex": "male"}).status_code == 400
    assert client.post(POST_BW, data={"bodyweight": "200", "sex": "other"}).status_code == 400
    assert db.bodyweight_lbs(mine) == BW


def test_override_requires_note(mine, make_client):
    client = make_client(today=TODAY)
    assert client.post(POST_URL, data={
        "muscle": "Chest", "reference_lbs": "50", "note": ""}).status_code == 400
    assert client.post(POST_URL, data={
        "muscle": "Chest", "reference_lbs": "0", "note": "bad"}).status_code == 400
    assert mine.execute("SELECT 1 FROM score_ref_overrides").fetchone() is None


def test_excluded_test_lift_lists_dash(mine, make_client):
    db.set_movement_prefs(mine, "m-bench", None, True)
    html = get(make_client, "/muscles?range=all&score=mine")
    assert "excluded from strength" in html
    assert "Chest" in html
    # No Chest score value in the ranked list (shown as en dash).
    assert dataset(chart_json(html, "regions"), "Overall")["data"] == []


def test_save_and_clear_override(mine, make_client):
    client = make_client(today=TODAY)
    r = client.post(POST_URL, data={
        "muscle": "Chest", "reference_lbs": "50", "note": "calibration"})
    assert r.status_code == 302 and "score=mine" in r.headers["Location"]
    row = mine.execute("SELECT reference_lbs, note FROM score_ref_overrides WHERE muscle='Chest'").fetchone()
    assert row["reference_lbs"] == 50.0 and row["note"] == "calibration"
    r = client.post(POST_URL, data={"muscle": "Chest", "clear": "1"})
    assert r.status_code == 302
    assert mine.execute("SELECT 1 FROM score_ref_overrides WHERE muscle='Chest'").fetchone() is None


def test_save_override_unknown_muscle_404(mine, make_client):
    assert make_client(today=TODAY).post(POST_URL, data={
        "muscle": "Nope", "reference_lbs": "50", "note": "x"}).status_code == 404


def test_save_prefs_cross_origin_refused(mine, make_client):
    r = make_client(today=TODAY).post(POST_URL, data={
        "muscle": "Chest", "reference_lbs": "50", "note": "x"},
        headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert mine.execute("SELECT 1 FROM score_ref_overrides").fetchone() is None
