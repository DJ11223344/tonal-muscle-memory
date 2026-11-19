from datetime import date, datetime, timedelta, timezone

from conftest import chart_json
from toneget import db

TODAY = date(2026, 3, 31)


def test_lifts_empty_db(make_client):
    r = make_client(today=TODAY).get("/lifts")
    assert r.status_code == 200
    assert "No lifts" in r.get_data(as_text=True)


def test_lifts_lists_movements_by_name(seeded, make_client):
    html = make_client(today=TODAY).get("/lifts?range=all").get_data(as_text=True)
    assert "Bench Press" in html and "Seated Row" in html and "Goblet Squat" in html
    assert 'href="/lifts/m-bench?range=all"' in html


def test_lifts_sort_param(seeded, make_client):
    c = make_client(today=TODAY)
    html = c.get("/lifts?range=all&sort=name").get_data(as_text=True)
    assert html.index("Bench Press") < html.index("Goblet Squat") < html.index("Seated Row")
    html = c.get("/lifts?range=all&sort=bogus").get_data(as_text=True)
    assert "Bench Press" in html


def test_lift_unknown_id_404(seeded, make_client):
    assert make_client(today=TODAY).get("/lifts/nope").status_code == 404


def test_lift_detail(seeded, make_client):
    r = make_client(today=TODAY).get("/lifts/m-bench?range=all")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Bench Press" in html
    assert "110 × 10" in html  # best set of the session (warm-up excluded)
    cj = chart_json(html, "lift")
    assert [d["label"] for d in cj["datasets"]] == ["Session best", "Running best"]
    assert cj["datasets"][0]["data"] == [{"x": "2026-03-01", "y": 145.0}]


def test_lift_prefs_exclude_moves_to_excluded_section(seeded, make_client):
    c = make_client(today=TODAY)
    r = c.post("/lifts/m-bench/prefs?range=3m", data={"name_override": "", "excluded": "on"})
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/lifts/m-bench?range=3m")
    html = c.get("/lifts?range=all").get_data(as_text=True)
    main, excluded = html.split('id="excluded"', 1)
    assert "Bench Press" not in main and "Bench Press" in excluded
    # un-exclude
    c.post("/lifts/m-bench/prefs", data={"name_override": ""})
    main = c.get("/lifts?range=all").get_data(as_text=True).split('id="excluded"', 1)[0]
    assert "Bench Press" in main


def test_lift_name_override_shown(seeded, make_client):
    c = make_client(today=TODAY)
    c.post("/lifts/m-row/prefs", data={"name_override": "  Cable Row  "})
    assert "Cable Row" in c.get("/lifts?range=all").get_data(as_text=True)
    assert "Cable Row" in c.get("/lifts/m-row?range=all").get_data(as_text=True)


def test_lift_prefs_unknown_404(seeded, make_client):
    assert make_client(today=TODAY).post("/lifts/nope/prefs", data={}).status_code == 404


def _workout(wid, day, one_rm):
    ts = datetime(day.year, day.month, day.day, 15, 0, tzinfo=timezone.utc).isoformat()
    return {"id": wid, "beginTime": ts, "workoutType": "Linear", "totalVolume": 100,
            "workoutSetActivity": [{"id": wid + "-s", "movementId": "m-flat", "avgWeight": 80,
                                    "repCount": 8, "oneRepMax": one_rm, "spotterMode": "OFF"}]}


def test_plateau_independent_of_display_range_and_uses_baseline(db_file, make_client):
    """Plateaus are judged from the active baseline, whatever range is displayed."""
    conn = db.connect(db_file)
    today = date.today()
    with conn:
        db.upsert_movement(conn, "m-flat", "Flat Lift", None)
        # A bogus pre-calibration session far above everything after it.
        db.upsert_workout(conn, _workout("pre", today - timedelta(days=120), 300))
        for i, (days_ago, v) in enumerate([(60, 100), (20, 100), (10, 100.5), (2, 100.9)]):
            db.upsert_workout(conn, _workout(f"f{i}", today - timedelta(days=days_ago), v))
    db.add_marker(conn, today - timedelta(days=90), "Calibration", True)
    c = make_client()
    for q in ("", "?range=4w", "?range=all", "?range=1y"):
        lifts = c.get("/lifts" + q).get_data(as_text=True)
        row = lifts[lifts.index("Flat Lift"):].split("</tr>", 1)[0]
        assert "Plateau" in row, q
        overview = c.get("/" + q).get_data(as_text=True).split("Plateaus", 1)[1]
        assert "Flat Lift" in overview, q
        assert "Plateau" in c.get("/lifts/m-flat" + q).get_data(as_text=True), q


def test_lift_plateau_badge(db_file, make_client):
    conn = db.connect(db_file)
    today = date.today()
    with conn:
        db.upsert_movement(conn, "m-flat", "Flat Lift", None)
        for i, (days_ago, v) in enumerate([(60, 100), (20, 100), (10, 100.5), (2, 100.9)]):
            db.upsert_workout(conn, _workout(f"f{i}", today - timedelta(days=days_ago), v))
    c = make_client()
    html = c.get("/lifts?range=all").get_data(as_text=True)
    assert "Flat Lift" in html and "Plateau" in html
    assert "Plateau" in c.get("/lifts/m-flat?range=all").get_data(as_text=True)
    assert "Flat Lift" in c.get("/?range=all").get_data(as_text=True).split("Plateaus", 1)[1]
