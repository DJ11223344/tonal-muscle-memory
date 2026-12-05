"""SQLite schema, migrations and write helpers.

Data-write helpers (upsert_*, replace_*, save_*) don't commit: the sync wraps
them in one transaction. Standalone writes (markers, movement prefs, sync runs)
commit themselves.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Literal, Union

from . import config

MIGRATIONS: list[Union[str, Callable[[sqlite3.Connection], None]]] = [
    # 1: initial schema (spec §4, plus program_id and per-set extras)
    """
    CREATE TABLE workouts (
        id            TEXT PRIMARY KEY,
        begin_time    TEXT NOT NULL,
        end_time      TEXT,
        duration      REAL,
        workout_type  TEXT,
        template_id   TEXT,
        program_id    TEXT,
        title         TEXT,
        total_volume  REAL,
        total_reps    INTEGER,
        deleted_at    TEXT,
        raw_json      TEXT NOT NULL
    );
    CREATE INDEX idx_workouts_begin ON workouts(begin_time);

    CREATE TABLE sets (
        id           INTEGER PRIMARY KEY,
        set_id       TEXT,
        workout_id   TEXT NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
        movement_id  TEXT NOT NULL,
        begin_time   TEXT,
        sort_order   INTEGER,
        weight       REAL,
        rep_count    INTEGER,
        one_rep_max  REAL,
        volume       REAL,
        mode         TEXT,
        rom          REAL,
        power        REAL
    );
    CREATE INDEX idx_sets_workout ON sets(workout_id);
    CREATE INDEX idx_sets_movement ON sets(movement_id);

    CREATE TABLE movements (
        id                      TEXT PRIMARY KEY,
        name                    TEXT,
        muscle_group            TEXT,
        name_override           TEXT,
        excluded_from_strength  INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE templates (
        id            TEXT PRIMARY KEY,
        title         TEXT,
        workout_type  TEXT
    );

    CREATE TABLE strength_history (
        date     TEXT PRIMARY KEY,
        overall  REAL,
        upper    REAL,
        lower    REAL,
        core     REAL
    );

    CREATE TABLE muscle_scores (
        snapshot_date  TEXT NOT NULL,
        muscle         TEXT NOT NULL,
        region         TEXT,
        score          REAL,
        updated_at     TEXT,
        PRIMARY KEY (snapshot_date, muscle)
    );

    CREATE TABLE markers (
        id           INTEGER PRIMARY KEY,
        date         TEXT NOT NULL,
        label        TEXT NOT NULL,
        is_baseline  INTEGER NOT NULL DEFAULT 0,
        starts_era   INTEGER NOT NULL DEFAULT 0,
        note         TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE sync_runs (
        id              INTEGER PRIMARY KEY,
        started_at      TEXT NOT NULL,
        finished_at     TEXT,
        status          TEXT NOT NULL DEFAULT 'running',
        workouts_added  INTEGER NOT NULL DEFAULT 0,
        error           TEXT
    );
    """,
]


def _m2_settings(conn: sqlite3.Connection) -> None:
    """2: key/value settings, seeded once with the default data start."""
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    if config.DEFAULT_DATA_START:
        conn.execute("INSERT INTO settings (key, value) VALUES ('data_start', ?)",
                     (config.DEFAULT_DATA_START,))


MIGRATIONS.append(_m2_settings)

# 3: owner's anchor lifts and modifiers for "my strength score" (replaced by 4)
MIGRATIONS.append(
    """
    CREATE TABLE score_prefs (
        muscle    TEXT PRIMARY KEY,
        anchor1   TEXT,
        anchor2   TEXT,
        modifier  REAL NOT NULL DEFAULT 1.0
    )
    """
)


def _m4_score_ref_overrides(conn: sqlite3.Connection) -> None:
    """4: drop anchor/modifier prefs; store absolute reference overrides + note."""
    conn.execute("DROP TABLE IF EXISTS score_prefs")
    conn.execute(
        """
        CREATE TABLE score_ref_overrides (
            muscle         TEXT PRIMARY KEY,
            reference_lbs  REAL NOT NULL,
            note           TEXT NOT NULL
        )
        """
    )


MIGRATIONS.append(_m4_score_ref_overrides)


def _enable_wal(conn: sqlite3.Connection, attempts: int = 100) -> None:
    """Switch to WAL (persistent once set). SQLite skips the busy handler for
    journal-mode changes, so retry briefly when another process holds the file."""
    for i in range(attempts):
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) or i == attempts - 1:
                raise
            time.sleep(0.05)


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    _enable_wal(conn)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    migrate(conn)
    return conn


def _schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] or 0


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations. Safe when several processes open a new DB at once."""
    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    if _schema_version(conn) >= len(MIGRATIONS):
        return len(MIGRATIONS)
    # Take the write lock first, then re-read the version: another process may
    # have migrated while we waited. All pending steps commit together.
    conn.execute("BEGIN IMMEDIATE")
    try:
        current = _schema_version(conn)
        for version, step in enumerate(MIGRATIONS, start=1):
            if version <= current:
                continue
            if callable(step):
                step(conn)
            else:
                for statement in step.split(";"):
                    if statement.strip():
                        conn.execute(statement)
            conn.execute("INSERT INTO schema_version(version) VALUES (?)", (version,))
            current = version
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return current


# --------------------------------------------------------------------------
# Workouts and sets
# --------------------------------------------------------------------------

def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def derive_mode(s: dict) -> str:
    """One mode string per set (see docs/api-notes.md, "Mode fields")."""
    spotter_mode = (s.get("spotterMode") or "").strip().upper()
    if s.get("warmUp"):
        return "warmup"
    if s.get("eccentric"):
        return "eccentric"
    if s.get("chains"):
        return "chains"
    if s.get("dropSet") or spotter_mode == "DROPSET":
        return "dropset"
    iso = s.get("isoModeSpeed")
    if isinstance(iso, (int, float)) and not isinstance(iso, bool) and iso > 0:
        return "iso"
    if spotter_mode in ("SPOTTER", "BURNOUT", "OFF"):
        return spotter_mode.lower()
    return "standard"


def upsert_workout(conn: sqlite3.Connection, w: dict) -> bool:
    """Insert or update one workout activity and replace its sets.

    Returns True if the workout was new. Workouts without an id or beginTime
    are skipped (False).
    """
    wid = w.get("id")
    begin = w.get("beginTime")
    if not wid or not begin:
        return False
    existed = conn.execute("SELECT 1 FROM workouts WHERE id=?", (wid,)).fetchone() is not None
    conn.execute(
        """
        INSERT INTO workouts (id, begin_time, end_time, duration, workout_type, template_id,
                              program_id, title, total_volume, total_reps, deleted_at, raw_json)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            begin_time=excluded.begin_time, end_time=excluded.end_time,
            duration=excluded.duration, workout_type=excluded.workout_type,
            template_id=excluded.template_id, program_id=excluded.program_id,
            title=COALESCE(excluded.title, workouts.title),
            total_volume=excluded.total_volume, total_reps=excluded.total_reps,
            deleted_at=excluded.deleted_at, raw_json=excluded.raw_json
        """,
        (
            wid, begin, w.get("endTime"), _num(w.get("totalDuration")), w.get("workoutType"),
            w.get("workoutId"), w.get("programId"), w.get("workoutTitle"),
            _num(w.get("totalVolume")), _num(w.get("totalReps")), w.get("deletedAt"),
            json.dumps(w, separators=(",", ":")),
        ),
    )
    conn.execute("DELETE FROM sets WHERE workout_id=?", (wid,))
    rows = []
    for s in w.get("workoutSetActivity") or []:
        if not isinstance(s, dict) or not s.get("movementId"):
            continue
        rows.append((
            s.get("id"), wid, s["movementId"], s.get("beginTime"), _num(s.get("sortOrder")),
            _num(s.get("avgWeight")), _num(s.get("repCount")), _num(s.get("oneRepMax")),
            _num(s.get("volume")), derive_mode(s), _num(s.get("rom")), _num(s.get("maxConPower")),
        ))
    conn.executemany(
        """INSERT INTO sets (set_id, workout_id, movement_id, begin_time, sort_order, weight,
                             rep_count, one_rep_max, volume, mode, rom, power)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        rows,
    )
    return not existed


def known_workout_ids(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM workouts")}


def known_template_ids(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM templates")}


def template_ids_in_workouts(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT template_id FROM workouts WHERE template_id IS NOT NULL")}


def upsert_template(conn: sqlite3.Connection, id: str, title: str | None, workout_type: str | None) -> None:
    conn.execute(
        """INSERT INTO templates (id, title, workout_type) VALUES (?,?,?)
           ON CONFLICT(id) DO UPDATE SET title=excluded.title,
               workout_type=COALESCE(excluded.workout_type, templates.workout_type)""",
        (id, title, workout_type),
    )


def movement_ids_in_sets(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT DISTINCT movement_id FROM sets")}


def known_movement_ids(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM movements")}


def upsert_movement(conn: sqlite3.Connection, id: str, name: str | None, muscle_group: str | None) -> None:
    conn.execute(
        """INSERT INTO movements (id, name, muscle_group) VALUES (?,?,?)
           ON CONFLICT(id) DO UPDATE SET name=COALESCE(excluded.name, movements.name),
               muscle_group=COALESCE(excluded.muscle_group, movements.muscle_group)""",
        (id, name, muscle_group),
    )


def set_movement_prefs(conn: sqlite3.Connection, id: str, name_override: str | None, excluded: bool) -> None:
    override = (name_override or "").strip() or None
    with conn:
        conn.execute(
            """INSERT INTO movements (id, name_override, excluded_from_strength) VALUES (?,?,?)
               ON CONFLICT(id) DO UPDATE SET name_override=excluded.name_override,
                   excluded_from_strength=excluded.excluded_from_strength""",
            (id, override, int(bool(excluded))),
        )


# --------------------------------------------------------------------------
# Strength scores
# --------------------------------------------------------------------------

def _parse_ts(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def replace_strength_history(conn: sqlite3.Connection, rows: list[dict]) -> None:
    """Replace the history with one row per local calendar day (latest entry wins)."""
    by_day: dict[str, tuple[datetime, dict]] = {}
    for r in rows or []:
        ts = _parse_ts(r.get("activityTime"))
        if ts is None:
            continue
        key_ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
        day = key_ts.astimezone().date().isoformat()  # server-local date, same rule as workouts
        if day not in by_day or key_ts >= by_day[day][0]:
            by_day[day] = (key_ts, r)
    conn.execute("DELETE FROM strength_history")
    conn.executemany(
        "INSERT INTO strength_history (date, overall, upper, lower, core) VALUES (?,?,?,?,?)",
        [(day, _num(r.get("overall")), _num(r.get("upper")), _num(r.get("lower")), _num(r.get("core")))
         for day, (_, r) in sorted(by_day.items())],
    )


def save_muscle_snapshot(conn: sqlite3.Connection, snapshot_date: date, muscles: dict[str, dict]) -> None:
    conn.executemany(
        """INSERT INTO muscle_scores (snapshot_date, muscle, region, score, updated_at)
           VALUES (?,?,?,?,?)
           ON CONFLICT(snapshot_date, muscle) DO UPDATE SET region=excluded.region,
               score=excluded.score, updated_at=excluded.updated_at""",
        [(snapshot_date.isoformat(), name, m.get("region"), _num(m.get("score")), m.get("updatedAt"))
         for name, m in (muscles or {}).items()],
    )


# --------------------------------------------------------------------------
# Sync runs
# --------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


INTERRUPTED = "Interrupted: the run stopped before finishing (stopped, timed out or power lost)"


def start_sync_run(conn: sqlite3.Connection) -> int:
    with conn:
        # A run still 'running' now was killed before it could record its outcome.
        conn.execute("UPDATE sync_runs SET status='failed', finished_at=?, error=? WHERE status='running'",
                     (_now(), INTERRUPTED))
        cur = conn.execute("INSERT INTO sync_runs (started_at) VALUES (?)", (_now(),))
    return cur.lastrowid


def finish_sync_run(conn: sqlite3.Connection, run_id: int, status: Literal["ok", "failed"],
                    workouts_added: int, error: str | None = None) -> None:
    with conn:
        conn.execute(
            "UPDATE sync_runs SET finished_at=?, status=?, workouts_added=?, error=? WHERE id=?",
            (_now(), status, workouts_added, error, run_id),
        )


def last_successful_sync(conn: sqlite3.Connection) -> datetime | None:
    row = conn.execute(
        "SELECT finished_at FROM sync_runs WHERE status='ok' ORDER BY finished_at DESC LIMIT 1"
    ).fetchone()
    return _parse_ts(row[0]) if row else None


# --------------------------------------------------------------------------
# Markers
# --------------------------------------------------------------------------

def list_markers(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM markers ORDER BY date, id").fetchall()


def add_marker(conn: sqlite3.Connection, d: date, label: str, is_baseline: bool,
               starts_era: bool = False, note: str = "") -> int:
    with conn:
        cur = conn.execute(
            "INSERT INTO markers (date, label, is_baseline, starts_era, note) VALUES (?,?,?,?,?)",
            (d.isoformat(), label, int(bool(is_baseline)), int(bool(starts_era)), note or ""),
        )
    return cur.lastrowid


def update_marker(conn: sqlite3.Connection, id: int, d: date, label: str, is_baseline: bool,
                  starts_era: bool, note: str) -> None:
    with conn:
        conn.execute(
            "UPDATE markers SET date=?, label=?, is_baseline=?, starts_era=?, note=? WHERE id=?",
            (d.isoformat(), label, int(bool(is_baseline)), int(bool(starts_era)), note or "", id),
        )


def delete_marker(conn: sqlite3.Connection, id: int) -> None:
    with conn:
        conn.execute("DELETE FROM markers WHERE id=?", (id,))


# --------------------------------------------------------------------------
# Score reference overrides
# --------------------------------------------------------------------------

def save_score_ref_override(conn: sqlite3.Connection, muscle: str, reference_lbs: float,
                            note: str) -> None:
    with conn:
        conn.execute(
            """INSERT INTO score_ref_overrides (muscle, reference_lbs, note) VALUES (?,?,?)
               ON CONFLICT(muscle) DO UPDATE SET reference_lbs=excluded.reference_lbs,
                   note=excluded.note""",
            (muscle, float(reference_lbs), note),
        )


def clear_score_ref_override(conn: sqlite3.Connection, muscle: str) -> None:
    with conn:
        conn.execute("DELETE FROM score_ref_overrides WHERE muscle=?", (muscle,))


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

def data_start(conn: sqlite3.Connection) -> date | None:
    """Nothing dated before this appears anywhere in the dashboard (data is kept)."""
    row = conn.execute("SELECT value FROM settings WHERE key='data_start'").fetchone()
    if not row or not row[0]:
        return None
    try:
        return date.fromisoformat(row[0])
    except ValueError:
        return None


def set_data_start(conn: sqlite3.Connection, d: date | None) -> None:
    with conn:
        if d is None:
            conn.execute("DELETE FROM settings WHERE key='data_start'")
        else:
            conn.execute("INSERT INTO settings (key, value) VALUES ('data_start', ?)"
                         " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (d.isoformat(),))


def bodyweight_lbs(conn: sqlite3.Connection) -> float | None:
    row = conn.execute("SELECT value FROM settings WHERE key='bodyweight_lbs'").fetchone()
    if not row or not row[0]:
        return None
    try:
        return float(row[0])
    except ValueError:
        return None


def set_bodyweight_lbs(conn: sqlite3.Connection, lbs: float | None) -> None:
    with conn:
        if lbs is None:
            conn.execute("DELETE FROM settings WHERE key='bodyweight_lbs'")
        else:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES ('bodyweight_lbs', ?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(float(lbs)),),
            )


def sex(conn: sqlite3.Connection) -> str:
    """Stored sex (`male`/`female`), or `male` when unset."""
    row = conn.execute("SELECT value FROM settings WHERE key='sex'").fetchone()
    if row and row[0] in ("male", "female"):
        return row[0]
    return "male"


def set_sex(conn: sqlite3.Connection, value: str) -> None:
    if value not in ("male", "female"):
        raise ValueError("sex must be male or female")
    with conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('sex', ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (value,),
        )
