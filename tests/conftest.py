import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    """No test sees the developer's real credentials, settings or .env file."""
    for var in ("TONAL_EMAIL", "TONAL_PASSWORD", "TONEGET_DB", "TONEGET_PORT"):
        monkeypatch.delenv(var, raising=False)
    from toneget import config
    if hasattr(config, "ENV_FILE"):
        monkeypatch.setattr(config, "ENV_FILE", tmp_path / "no-such.env")
    # Fixtures are dated before the owner's default data start; tests opt in explicitly.
    monkeypatch.setattr(config, "DEFAULT_DATA_START", None, raising=False)
    yield
    import os
    for var in ("TONAL_EMAIL", "TONAL_PASSWORD", "TONEGET_DB", "TONEGET_PORT"):
        os.environ.pop(var, None)  # undo anything load_env_file set directly


@pytest.fixture
def workouts_fixture():
    return json.loads((FIXTURES / "workouts.json").read_text(encoding="utf-8"))


def seed(conn, fx, snapshot_day=None):
    """Load the synthetic fixture into a DB the way a sync would."""
    from datetime import date
    from toneget import api, db
    with conn:
        for w in fx["workouts"]:
            db.upsert_workout(conn, w)
        for tid, t in fx["templates"].items():
            db.upsert_template(conn, tid, t["title"], None)
        for mid, mv in fx["movements"].items():
            db.upsert_movement(conn, mid, mv["name"], None)
        db.replace_strength_history(conn, fx["strengthScoreHistory"])
        parsed = api.parse_current_strength(fx["currentStrengthScores"])
        db.save_muscle_snapshot(conn, snapshot_day or date(2026, 3, 4), parsed["muscles"])


@pytest.fixture
def db_file(tmp_path):
    return tmp_path / "web.db"


@pytest.fixture
def seeded(db_file, workouts_fixture):
    from toneget import db
    conn = db.connect(db_file)
    seed(conn, workouts_fixture)
    yield conn
    conn.close()


@pytest.fixture
def make_client(db_file):
    """Flask test client on db_file; `today` pins the app's notion of today."""
    def _make(today=None):
        from toneget.web.app import create_app
        app = create_app(db_file, today=today)
        app.config["TESTING"] = True
        return app.test_client()
    return _make


def chart_json(html: str, chart_id: str) -> dict:
    import re
    m = re.search(rf'<script type="application/json" id="{chart_id}-data">(.*?)</script>', html, re.S)
    assert m, f"no chart data for {chart_id}"
    return json.loads(m.group(1))
