import re
from datetime import date, timedelta

from conftest import chart_json
from toneget import db

TODAY = date(2026, 3, 31)


def test_overview_empty_db(make_client):
    r = make_client(today=TODAY).get("/")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "No workouts yet" in html
    assert "No successful sync yet" in html


def test_overview_with_data(seeded, make_client):
    r = make_client(today=TODAY).get("/?range=all")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    for cid in ("strength", "volume", "work-volume", "work-reps", "work-workouts", "work-minutes"):
        assert f'data-chart="{cid}"' in html
    s = chart_json(html, "strength")
    v = chart_json(html, "volume")
    assert s["xmin"] == v["xmin"] and s["xmax"] == v["xmax"]  # shared time axis
    labels = [d["label"] for d in s["datasets"]]
    assert labels == ["Overall", "Upper", "Lower", "Core"]
    assert [d["label"] for d in v["datasets"]] == ["Coach programs", "Free lift", "Custom", "Other"]
    assert "Peak lifts" in html and "vs each lift's all-time best" in html
    assert "2 Workouts" in html  # deleted workout excluded from the headline
    assert "vendor/chart.umd.min.js" in html and "cdn" not in html.lower()


def test_app_name_and_slogan(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert "<title>Overview · Tonal - Muscle Memory</title>" in html
    brand = re.search(r'<span class="brand-name">(.*?)</span>\s*<span class="brand-tag">(.*?)</span>', html, re.S)
    assert re.sub(r"<[^>]+>", "", brand.group(1)) == "Tonal - Muscle Memory"
    assert brand.group(2) == "Telemetry for your Tonal workouts"
    assert "ToneGet" not in html


def test_overview_period_month(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all&period=month").get_data(as_text=True)
    xs = [p["x"] for p in chart_json(html, "work-volume")["datasets"][0]["data"]]
    assert xs == ["2026-03-01"]
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    xs = [p["x"] for p in chart_json(html, "work-volume")["datasets"][0]["data"]]
    assert xs == ["2026-02-23", "2026-03-02"]  # weeks start Monday


def _seed_eras(conn):
    db.add_marker(conn, date(2026, 1, 1), "Phase One", False, starts_era=True)
    db.add_marker(conn, date(2026, 3, 2), "Phase Two", False, starts_era=True)
    db.add_marker(conn, date(2026, 2, 10), "Calibration", True)


def test_overview_overlay_markers_only(seeded, make_client):
    _seed_eras(seeded)
    html = make_client(today=TODAY).get("/?range=all&overlay=markers").get_data(as_text=True)
    s = chart_json(html, "strength")
    assert "markers" in s and "eras" not in s
    html = make_client(today=TODAY).get("/?range=all&overlay=eras").get_data(as_text=True)
    s = chart_json(html, "strength")
    assert "eras" in s and "markers" not in s


def test_overview_overlay_bad_value_defaults_both(seeded, make_client):
    _seed_eras(seeded)
    html = make_client(today=TODAY).get("/?range=all&overlay=<script>").get_data(as_text=True)
    s = chart_json(html, "strength")
    assert "markers" in s and "eras" in s
    assert "<script>&" not in html and 'overlay=<script>' not in html


def test_overview_no_eras_shows_hint(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert "No training eras yet" in html
    assert 'href="/markers' in html


def test_overview_era_cards_rendered(seeded, make_client):
    _seed_eras(seeded)
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert "Phase One" in html and "Phase Two" in html
    assert "No training eras yet" not in html
    eras = chart_json(html, "strength")["eras"]
    assert eras[0] == {"label": "Phase One", "start": "2026-01-01", "end": "2026-03-01"}


def test_overview_frozen_callout(db_file, make_client):
    conn = db.connect(db_file)
    today = date.today()
    rows = [{"activityTime": (today - timedelta(days=d)).isoformat() + "T12:00:00+00:00",
             "overall": 500 + (90 - d), "upper": 600 + (90 - d), "lower": 400 + (90 - d), "core": 1087}
            for d in range(90, -1, -10)]
    with conn:
        db.replace_strength_history(conn, rows)
    html = make_client().get("/?range=all").get_data(as_text=True)
    callouts = chart_json(html, "strength")["callouts"]
    assert any("Core frozen at 1,087 (90 days)" == c["text"] for c in callouts)


def test_overview_bad_range_param(seeded, make_client):
    r = make_client(today=TODAY).get("/?range=custom&start=zzz&end=2020-13-40")
    assert r.status_code == 200


def test_overview_range_change_tiles(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert "400 → 410 (+2.5%)" in html  # overall score card


def test_nav_preserves_range(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=3m&overlay=eras").get_data(as_text=True)
    navs = re.findall(r'<a class="nav-link[^"]*" href="([^"]+)"', html)
    assert len(navs) == 5
    for href in navs:
        assert "range=3m" in href and "overlay=eras" in href, href


def test_nav_toggle_present(seeded, make_client):
    html = make_client(today=TODAY).get("/").get_data(as_text=True)
    assert 'class="nav-toggle"' in html
    assert 'aria-controls="main-nav"' in html
    assert 'id="main-nav"' in html


def test_sync_status_ok(seeded, make_client):
    run = db.start_sync_run(seeded)
    db.finish_sync_run(seeded, run, "ok", 2)
    html = make_client().get("/").get_data(as_text=True)
    assert "No successful sync yet" not in html
    topbar = re.search(r'<header class="topbar">(.*?)</header>', html, re.S).group(1)
    pill = re.search(r'<div class="sync-pill sync-(\w+)"[^>]*title="(Last sync[^"]*)"[^>]*>.*?<span class="sync-text">(.*?)</span>', topbar, re.S)
    assert pill and pill.group(1) == "ok" and pill.group(3) == "Synced just now"
    foot = re.search(r'<footer class="foot">(.*?)</footer>', html, re.S).group(1)
    assert "Last sync" not in foot  # moved from the footer to the top bar


def test_sync_pill_never_synced(make_client):
    html = make_client(today=TODAY).get("/").get_data(as_text=True)
    assert 'class="sync-pill sync-never"' in html and ">Never synced<" in html


def test_compact_numbers(make_client):
    from toneget.web.app import create_app
    f = create_app().jinja_env.filters["compact"]
    assert (f(420420), f(9170000), f(950), f(12000)) == ("420.4k", "9.17M", "950", "12k")


def test_volume_chart_aligned_with_strength(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    s, v = chart_json(html, "strength"), chart_json(html, "volume")
    assert v.get("alignEnd") is True and s.get("endLabels") is True


def test_dev_server_never_loads_dotenv(monkeypatch):
    from toneget.web import __main__ as main_mod
    seen = {}
    monkeypatch.setattr("flask.Flask.run", lambda self, **kw: seen.update(kw))
    main_mod.main()
    assert seen["load_dotenv"] is False and seen["host"] == "127.0.0.1" and seen["port"] == 8081


def test_web_does_not_load_env_file(db_file, make_client, monkeypatch, tmp_path):
    import os
    from toneget import config
    env = tmp_path / ".env"
    env.write_text("TONAL_PASSWORD=should-not-load\n", encoding="utf-8")
    monkeypatch.setattr(config, "ENV_FILE", env)
    make_client().get("/")
    assert "TONAL_PASSWORD" not in os.environ


def test_headline_matches_reference_style(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert re.search(r"\d+(\.\d)? (Days?|Months?|Years?) on Tonal:", html)
    assert "2 Workouts" in html
    h1 = re.search(r"<h1>(.*?)</h1>", html, re.S).group(1)
    assert "Era" not in h1  # no eras in the fixture


def test_insight_cards_replace_duplicate_kpis(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    for label in ("This month", "Daily average", "Reps &amp; time", "Biggest workout",
                  "Biggest gainer", "Recent PRs", "Slipping", "Furthest from best"):
        assert f">{label}<" in html, label
    assert ">Sets<" not in html and "Weakest link" not in html
    assert "Upper body score" not in html and "Lower body score" not in html
    assert 'href="/muscles' in html  # furthest-from-best points at the Muscles page
    assert "strength-tracked" in html  # sets folded into Reps &amp; time
    assert "last 30 days" in html  # biggest workout window


def test_insight_cards_empty_range(seeded, make_client):
    r = make_client(today=TODAY).get("/?range=custom&start=2020-01-01&end=2020-01-31")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert ">Biggest gainer<" in html and "No lift improved in the last 90 days" in html
    assert "No lift slipped" in html


def test_biggest_gainer_uses_fixed_90_day_window(db_file, make_client):
    """Gainer ignores the selected range and always looks at the last 90 days."""
    from toneget import db
    conn = db.connect(db_file)
    today = TODAY
    with conn:
        for i, (days_ago, weight) in enumerate([(80, 100), (40, 150)]):
            day = today - timedelta(days=days_ago)
            db.upsert_workout(conn, {
                "id": f"g{i}", "beginTime": f"{day.isoformat()}T15:00:00Z",
                "totalVolume": weight * 10, "totalReps": 10, "totalDuration": 1800,
                "workoutType": "Custom", "title": f"Gain day {i}",
                "workoutSetActivity": [{
                    "id": f"gs{i}", "movementId": "m-curl",
                    "beginTime": f"{day.isoformat()}T15:05:00Z",
                    "avgWeight": weight, "repCount": 8, "oneRepMax": weight * 1.2,
                    "volume": weight * 8, "sortOrder": 1,
                    "eccentric": False, "chains": False, "dropSet": False,
                    "warmUp": False, "spotterMode": "OFF",
                }],
            })
        db.upsert_movement(conn, "m-curl", "Bicep Curl", "Biceps")
    # Short range that excludes both sessions — card should still show the gain.
    html = make_client(today=today).get("/?range=4w").get_data(as_text=True)
    assert ">Biggest gainer<" in html
    assert "Bicep Curl" in html and "+50%" in html
    assert "last 90 days" in html


def test_biggest_workout_uses_template_title(seeded, make_client):
    """Null workouts.title falls back to the joined template title (like Workouts pages)."""
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert ">Biggest workout<" in html
    # Fixture: Mar 2 coach session is the only non-deleted workout in the 30-day window.
    assert "Synthetic Program Day 2" in html
    assert "1.6k" in html or "1,600" in html


def test_hm_filter(make_client):
    app = make_client(today=TODAY).application
    hm = app.jinja_env.filters["hm"]
    assert hm(21.4) == "21m" and hm(65) == "1h 05m" and hm(None) == "–"


def test_brand_has_flexed_bicep_logo_and_favicon(seeded, make_client):
    c = make_client(today=TODAY)
    html = c.get("/?range=all").get_data(as_text=True)
    assert '<svg class="brand-logo"' in html and 'aria-hidden="true"' in html
    assert 'rel="icon" href="/ds/assets/Logos/muscle-memory-mark.svg?v=' in html
    r = c.get("/ds/assets/Logos/muscle-memory-mark.svg")
    assert r.status_code == 200 and b"<svg" in r.data


def test_pages_load_the_design_system(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    tokens = html.index('href="/ds/tokens.css"')
    bundle_css = html.index('href="/ds/components/bundle.css"')
    assert tokens < bundle_css
    chart_lib = html.index("/static/vendor/chartjs-plugin-annotation.min.js")
    bundle_js = html.index('src="/ds/components/bundle.js"')
    assert chart_lib < bundle_js
    assert "MuscleMemory.wireNav()" in html and "MuscleMemory.renderCharts()" in html
    assert "/static/app.css" not in html and "/static/charts.js" not in html and "/static/nav.js" not in html


def test_peak_tiles_show_e1rm_and_the_set_behind_it(seeded, make_client):
    with seeded:  # the fixture has two workouts; a peak needs three sessions
        seeded.execute("INSERT INTO workouts SELECT 'w-peak', strftime('%Y-%m-%dT%H:%M:%SZ', begin_time, '+1 day'),"
                       " end_time, duration, workout_type, template_id, program_id, title, total_volume,"
                       " total_reps, deleted_at, raw_json FROM workouts WHERE deleted_at IS NULL"
                       " ORDER BY begin_time DESC LIMIT 1")
    wids = [r[0] for r in seeded.execute(
        "SELECT id FROM workouts WHERE deleted_at IS NULL ORDER BY begin_time LIMIT 3")]
    assert len(wids) == 3 and wids[-1] == "w-peak"
    with seeded:
        # Three sessions of a curl; the last one's 21 x 15 carries Tonal's 1RM of 32.1.
        for i, (wid, weight, reps, one_rm) in enumerate(
                [(wids[0], 20, 10, None), (wids[1], 20, 12, None), (wids[2], 21, 15, 32.1)]):
            seeded.execute("INSERT INTO sets (workout_id, movement_id, weight, rep_count, one_rep_max,"
                           " mode, sort_order) VALUES (?, 'm-peak-curl', ?, ?, ?, 'standard', ?)",
                           (wid, weight, reps, one_rm, 90 + i))
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    tiles = re.findall(r'<a class="peak".*?</a>', html, re.S)
    assert any("21 × 15 = 32.1" in t and ">32.1 lb<" in t for t in tiles), tiles
    assert "At peak" not in html
    for tile in tiles:
        val = re.search(r'class="peak-val">([\d,]+\.\d) lb<', tile)
        sub = re.search(r'class="muted">([\d,.]+) × (\d+) = ([\d,]+\.\d)\b', tile)
        assert val and sub, tile
        assert sub.group(3) == val.group(1)
