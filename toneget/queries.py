"""Read helpers for the web layer. Deleted workouts are always excluded.

Workout days are the server's local calendar date of `begin_time` (set the
Pi's timezone to yours).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone

from . import db
from .metrics import (MUSCLE_REGIONS, DateRange, MarkerRecord, MuscleConfig, MyScores, SetRecord,
                      WorkoutRecord, counts_for_strength, my_scores, rank_candidates, session_bests)

REGIONS = ("overall", "upper", "lower", "core")


def local_day(ts: str | None) -> date | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().date()


def clamp(conn: sqlite3.Connection, rng: DateRange) -> DateRange:
    """Never reach before the data start, whatever range was asked for."""
    floor = db.data_start(conn)
    if floor is None or (rng.start is not None and rng.start >= floor):
        return rng
    return DateRange(floor, max(rng.end, floor), rng.preset)


def load_sets(conn: sqlite3.Connection, rng: DateRange) -> list[SetRecord]:
    rng = clamp(conn, rng)
    rows = conn.execute(
        """SELECT s.workout_id, s.movement_id, w.begin_time, s.weight, s.rep_count,
                  s.one_rep_max, s.mode
           FROM sets s JOIN workouts w ON w.id = s.workout_id
           WHERE w.deleted_at IS NULL
           ORDER BY w.begin_time, s.sort_order, s.id"""
    ).fetchall()
    out = []
    for r in rows:
        d = local_day(r["begin_time"])
        if d is not None and rng.contains(d):
            out.append(SetRecord(r["workout_id"], r["movement_id"], d, r["weight"],
                                 r["rep_count"], r["one_rep_max"], r["mode"]))
    return out


def load_workouts(conn: sqlite3.Connection, rng: DateRange) -> list[WorkoutRecord]:
    rng = clamp(conn, rng)
    rows = conn.execute(
        """SELECT w.id, w.begin_time, w.total_volume, w.total_reps, w.duration, w.workout_type,
                  w.program_id, (SELECT COUNT(*) FROM sets s WHERE s.workout_id = w.id) AS n_sets
           FROM workouts w WHERE w.deleted_at IS NULL ORDER BY w.begin_time"""
    ).fetchall()
    out = []
    for r in rows:
        d = local_day(r["begin_time"])
        if d is not None and rng.contains(d):
            out.append(WorkoutRecord(
                id=r["id"], day=d, volume=r["total_volume"] or 0, reps=r["total_reps"] or 0,
                minutes=(r["duration"] or 0) / 60, workout_type=r["workout_type"],
                sets=r["n_sets"], in_program=bool(r["program_id"])))
    return out


def load_strength_history(conn: sqlite3.Connection, rng: DateRange) -> list[dict]:
    rng = clamp(conn, rng)
    out = []
    for r in conn.execute("SELECT * FROM strength_history ORDER BY date"):
        d = date.fromisoformat(r["date"])
        if rng.contains(d):
            out.append({"date": d, **{k: r[k] for k in REGIONS}})
    return out


def load_region_history(conn: sqlite3.Connection, rng: DateRange) -> dict[str, list[tuple[date, float]]]:
    hist = load_strength_history(conn, rng)
    return {k: [(h["date"], h[k]) for h in hist if h[k] is not None] for k in REGIONS}


def latest_baseline(conn: sqlite3.Connection, today: date | None = None) -> date | None:
    """Latest baseline on or before today (a future-dated one, e.g. a year typo, is ignored)."""
    today = today or date.today()
    row = conn.execute("SELECT MAX(date) FROM markers WHERE is_baseline = 1 AND date <= ?",
                       (today.isoformat(),)).fetchone()
    return date.fromisoformat(row[0]) if row and row[0] else None


def load_markers(conn: sqlite3.Connection) -> list[MarkerRecord]:
    return [MarkerRecord(date.fromisoformat(r["date"]), r["label"], bool(r["is_baseline"]),
                         bool(r["starts_era"]))
            for r in conn.execute("SELECT * FROM markers ORDER BY date, id")]


def movement_names(conn: sqlite3.Connection) -> dict[str, str]:
    names = {r[0]: r[0] for r in conn.execute("SELECT DISTINCT movement_id FROM sets")}
    for r in conn.execute("SELECT id, name, name_override FROM movements"):
        names[r["id"]] = r["name_override"] or r["name"] or r["id"]
    return names


def movement_name(conn: sqlite3.Connection, movement_id: str) -> str:
    r = conn.execute("SELECT name, name_override FROM movements WHERE id=?", (movement_id,)).fetchone()
    return (r and (r["name_override"] or r["name"])) or movement_id


def excluded_movements(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM movements WHERE excluded_from_strength = 1")}


def first_workout_day(conn: sqlite3.Connection) -> date | None:
    row = conn.execute("SELECT MIN(begin_time) FROM workouts WHERE deleted_at IS NULL").fetchone()
    return local_day(row[0]) if row else None


# --------------------------------------------------------------------------
# Muscles
# --------------------------------------------------------------------------

def load_muscle_snapshots(conn: sqlite3.Connection, rng: DateRange) -> dict[str, list[tuple[date, int]]]:
    rng = clamp(conn, rng)
    out: dict[str, list[tuple[date, int]]] = {}
    for r in conn.execute("SELECT snapshot_date, muscle, score FROM muscle_scores ORDER BY snapshot_date"):
        d = date.fromisoformat(r["snapshot_date"])
        if rng.contains(d) and r["score"] is not None:
            out.setdefault(r["muscle"], []).append((d, round(r["score"])))
    return out


def latest_muscle_scores(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT muscle, region, score, updated_at, snapshot_date FROM muscle_scores
           WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM muscle_scores)
           ORDER BY score DESC, muscle"""
    ).fetchall()


# --------------------------------------------------------------------------
# My strength score
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class MuscleSetting:
    muscle: str
    region: str | None                   # MUSCLE_REGIONS.get(muscle)
    anchors: tuple[str, ...]             # effective anchors (saved if eligible, else default)
    modifier: float
    is_default: bool                     # True when no saved anchor1 is in effect
    note: str | None                     # set when a saved anchor was ineligible
    options: list[tuple[str, str, int]]  # (movement_id, name, sessions), ranked


_REGION_ORDER = {"upper": 0, "lower": 1, "core": 2}


def _score_settings(conn: sqlite3.Connection, sets: list[SetRecord]) -> list[MuscleSetting]:
    bests = session_bests(sets)
    muscle_of = {r["id"]: r["muscle_group"] for r in conn.execute(
        "SELECT id, muscle_group FROM movements"
        " WHERE muscle_group IS NOT NULL AND excluded_from_strength = 0")}
    names = movement_names(conn)
    by_muscle: dict[str, dict[str, list]] = {}
    for mid, sessions in bests.items():
        if mid in muscle_of:
            by_muscle.setdefault(muscle_of[mid], {})[mid] = sessions
    prefs = {r["muscle"]: r for r in conn.execute("SELECT * FROM score_prefs")}

    out = []
    for muscle, sessions in by_muscle.items():
        ranked = rank_candidates(sessions, names)
        options = [(mid, names.get(mid, mid), len(sessions[mid])) for mid in ranked]
        pref = prefs.get(muscle)
        saved1 = pref["anchor1"] if pref else None
        saved2 = pref["anchor2"] if pref else None
        notes = []
        if saved1 in sessions:
            first, is_default = saved1, False
        else:
            first, is_default = ranked[0], True
            if saved1:
                notes.append(f"{names.get(saved1, saved1)} is no longer eligible, so the default is used")
        if saved2 and saved2 not in sessions:
            notes.append(f"{names.get(saved2, saved2)} (second anchor) is no longer eligible, so it's ignored")
        note = "; ".join(notes) or None
        anchors = (first,) + ((saved2,) if saved2 in sessions and saved2 != first else ())
        out.append(MuscleSetting(muscle, MUSCLE_REGIONS.get(muscle), anchors,
                                 pref["modifier"] if pref else 1.0, is_default, note, options))
    out.sort(key=lambda s: (_REGION_ORDER.get(s.region, 3), s.muscle))
    return out


def _all_sets(conn: sqlite3.Connection) -> list[SetRecord]:
    return load_sets(conn, DateRange(None, date.max, "all"))


def score_settings(conn: sqlite3.Connection) -> list[MuscleSetting]:
    return _score_settings(conn, _all_sets(conn))


def load_my_scores(conn: sqlite3.Connection, today: date) -> tuple[MyScores, list[MuscleSetting]]:
    """Daily series from the data start (or first counting set) to today."""
    sets = _all_sets(conn)
    settings = _score_settings(conn, sets)
    counting = [s.day for s in sets if counts_for_strength(s)]
    if not counting:
        return MyScores({}, {}), settings
    start = db.data_start(conn) or min(counting)
    configs = [MuscleConfig(s.muscle, s.anchors, s.modifier) for s in settings]
    return my_scores(sets, configs, start, today), settings


# --------------------------------------------------------------------------
# Workouts
# --------------------------------------------------------------------------

WORKOUT_SORTS = {
    "date": lambda r: r["begin_time"] or "",
    "volume": lambda r: r["total_volume"] or 0,
    "duration": lambda r: r["duration"] or 0,
}


def list_workouts(conn: sqlite3.Connection, rng: DateRange, sort: str, page: int,
                  per_page: int = 50) -> tuple[list[dict], int]:
    """(rows for the page, total in range). Newest/largest first."""
    rng = clamp(conn, rng)
    rows = conn.execute(
        """SELECT w.id, w.begin_time, w.workout_type, w.program_id, w.duration, w.total_volume,
                  w.total_reps, COALESCE(w.title, t.title) AS title,
                  (SELECT COUNT(*) FROM sets s WHERE s.workout_id = w.id) AS n_sets
           FROM workouts w LEFT JOIN templates t ON t.id = w.template_id
           WHERE w.deleted_at IS NULL"""
    ).fetchall()
    items = []
    for r in rows:
        d = local_day(r["begin_time"])
        if d is not None and rng.contains(d):
            items.append({**dict(r), "day": d})
    items.sort(key=WORKOUT_SORTS.get(sort, WORKOUT_SORTS["date"]), reverse=True)
    start = (max(page, 1) - 1) * per_page
    return items[start:start + per_page], len(items)


def get_workout(conn: sqlite3.Connection, workout_id: str) -> dict | None:
    r = conn.execute(
        """SELECT w.*, COALESCE(w.title, t.title) AS display_title
           FROM workouts w LEFT JOIN templates t ON t.id = w.template_id
           WHERE w.id = ? AND w.deleted_at IS NULL""", (workout_id,)).fetchone()
    if r is None:
        return None
    day = local_day(r["begin_time"])
    floor = db.data_start(conn)
    if floor is not None and (day is None or day < floor):
        return None
    return {**dict(r), "day": day}


def workout_sets(conn: sqlite3.Connection, workout_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT s.*, COALESCE(m.name_override, m.name, s.movement_id) AS movement_name
           FROM sets s LEFT JOIN movements m ON m.id = s.movement_id
           WHERE s.workout_id = ?
           ORDER BY s.sort_order IS NULL, s.sort_order, s.begin_time, s.id""", (workout_id,)
    ).fetchall()
