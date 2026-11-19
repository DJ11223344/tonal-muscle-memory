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
    assert "Bench Press" in html  # peak lifts grid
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
    for label in ("This month", "Daily average", "Sets", "Reps &amp; time",
                  "Biggest gainer", "Recent PRs", "Slipping", "Weakest link"):
        assert f">{label}<" in html, label
    assert "Upper body score" not in html and "Lower body score" not in html
    assert 'href="/muscles' in html  # weakest link points at the Muscles page


def test_insight_cards_empty_range(seeded, make_client):
    r = make_client(today=TODAY).get("/?range=custom&start=2020-01-01&end=2020-01-31")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert ">Biggest gainer<" in html and "No lift improved" in html
    assert "No lift slipped" in html


def test_hm_filter(make_client):
    app = make_client(today=TODAY).application
    hm = app.jinja_env.filters["hm"]
    assert hm(21.4) == "21m" and hm(65) == "1h 05m" and hm(None) == "–"


def test_brand_has_flexed_bicep_logo_and_favicon(seeded, make_client):
    c = make_client(today=TODAY)
    html = c.get("/?range=all").get_data(as_text=True)
    assert '<svg class="brand-logo"' in html and 'aria-hidden="true"' in html
    assert 'rel="icon" href="/static/logo.svg"' in html
    r = c.get("/static/logo.svg")
    assert r.status_code == 200 and b"<svg" in r.data
