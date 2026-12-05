from datetime import date

from conftest import chart_json
from toneget import db

TODAY = date(2026, 3, 31)


def _add(c, **form):
    data = {"date": "2026-02-10", "label": "Calibration", **form}
    return c.post("/markers", data=data)


def test_markers_page_empty(make_client):
    r = make_client(today=TODAY).get("/markers")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "No markers yet" in html
    assert "Baseline (default range starts here)" in html and "Starts an era" in html


def test_add_baseline_changes_default_range(seeded, make_client):
    c = make_client(today=TODAY)
    r = _add(c, is_baseline="on")
    assert r.status_code == 302 and r.headers["Location"].startswith("/markers")
    html = c.get("/").get_data(as_text=True)
    assert chart_json(html, "strength")["xmin"] == "2026-02-10"
    assert "10 Feb 2026 – 31 Mar 2026" in html


def test_add_marker_invalid_date_400(make_client):
    c = make_client(today=TODAY)
    r = _add(c, date="2026-02-31")
    assert r.status_code == 400
    assert "valid date" in r.get_data(as_text=True)
    assert "No markers yet" in r.get_data(as_text=True)


def test_add_marker_missing_label_400(make_client):
    c = make_client(today=TODAY)
    r = _add(c, label="   ")
    assert r.status_code == 400 and "Label is required" in r.get_data(as_text=True)
    r = _add(c, label="x" * 81)
    assert r.status_code == 400 and "80 characters" in r.get_data(as_text=True)


def test_edit_and_delete_marker(db_file, make_client):
    conn = db.connect(db_file)
    mid = db.add_marker(conn, date(2026, 1, 1), "Old", False)
    c = make_client(today=TODAY)
    r = c.post(f"/markers/{mid}", data={"date": "2026-01-05", "label": "New", "starts_era": "on", "note": "n"})
    assert r.status_code == 302
    row = db.list_markers(conn)[0]
    assert (row["date"], row["label"], row["is_baseline"], row["starts_era"], row["note"]) == \
        ("2026-01-05", "New", 0, 1, "n")
    assert c.post(f"/markers/{mid}", data={"date": "bad", "label": "x"}).status_code == 400
    assert c.post("/markers/999", data={"date": "2026-01-05", "label": "x"}).status_code == 404
    assert c.post(f"/markers/{mid}/delete").status_code == 302
    assert db.list_markers(conn) == []
    assert c.post("/markers/999/delete").status_code == 404


def test_markers_in_chart_json(seeded, make_client):
    c = make_client(today=TODAY)
    _add(c, label="Note day", date="2026-03-02")
    s = chart_json(c.get("/?range=all").get_data(as_text=True), "strength")
    assert {"date": "2026-03-02", "label": "Note day", "is_baseline": False} in s["markers"]


def test_era_marker_appears_as_era_band(seeded, make_client):
    c = make_client(today=TODAY)
    _add(c, label="Build", date="2026-01-01", starts_era="on")
    _add(c, label="Peak", date="2026-03-01", starts_era="on")
    s = chart_json(c.get("/?range=all").get_data(as_text=True), "strength")
    assert s["eras"][0] == {"label": "Build", "start": "2026-01-01", "end": "2026-02-28"}
    assert s["eras"][1]["end"] == "2026-03-31"
    page = c.get("/markers").get_data(as_text=True)
    assert "until 28 Feb 2026" in page and "ongoing" in page


def test_marker_can_be_baseline_and_era(seeded, make_client):
    c = make_client(today=TODAY)
    _add(c, label="Recal", date="2026-02-01", is_baseline="on", starts_era="on")
    html = c.get("/").get_data(as_text=True)
    s = chart_json(html, "strength")
    assert s["xmin"] == "2026-02-01"
    assert s["eras"] == [{"label": "Recal", "start": "2026-02-01", "end": "2026-03-31"}]
    assert {"date": "2026-02-01", "label": "Recal", "is_baseline": True} in s["markers"]


def test_cross_origin_post_rejected(make_client):
    c = make_client(today=TODAY)
    r = c.post("/markers", data={"date": "2026-02-10", "label": "x"},
               headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    r = c.post("/markers", data={"date": "2026-02-10", "label": "x"},
               headers={"Origin": "null"})  # sandboxed cross-site iframe
    assert r.status_code == 403
    r = c.post("/markers", data={"date": "2026-02-10", "label": "x"},
               headers={"Origin": "http://localhost"})
    assert r.status_code == 302


def test_future_baseline_is_ignored(seeded, make_client):
    db.add_marker(seeded, date(2026, 2, 10), "Calibration", True)
    db.add_marker(seeded, date(2027, 1, 1), "Typo year", True)
    html = make_client(today=TODAY).get("/").get_data(as_text=True)
    assert chart_json(html, "strength")["xmin"] == "2026-02-10"


def test_static_requests_do_not_touch_the_db(db_file, make_client):
    c = make_client(today=TODAY)
    assert c.get("/static/vendor/chart.umd.min.js").status_code == 200
    assert c.get("/ds/tokens.css").status_code == 200
    assert not db_file.exists()


def test_design_system_assets_are_served(db_file, make_client):
    c = make_client(today=TODAY)
    for path in ("/ds/tokens.css", "/ds/components/bundle.css", "/ds/components/bundle.js",
                 "/ds/fonts/space-grotesk-latin-wght-normal.woff2",
                 "/ds/assets/Logos/muscle-memory-mark.svg", "/ds/licenses/SpaceGrotesk-OFL.txt"):
        assert c.get(path).status_code == 200, path


def test_design_system_docs_and_other_files_are_not_served(db_file, make_client):
    c = make_client(today=TODAY)
    for path in ("/ds/README.md", "/ds/design-system.json", "/ds/components/Button/README.md",
                 "/ds/../toneget/config.py", "/ds/components/../../AGENTS.md",
                 "/ds/fonts/../README.md", "/ds/fonts/%2e%2e/README.md"):
        assert c.get(path).status_code == 404, path
