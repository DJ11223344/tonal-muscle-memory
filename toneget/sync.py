"""Unattended sync from Tonal into SQLite.

    python -m toneget.sync [--full-refresh]

Reads TONAL_EMAIL / TONAL_PASSWORD from the environment and TONEGET_DB for
the database path. Exits 1 on any failure (so systemd marks the run failed)
and records every run in `sync_runs`.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime

from . import api, config, db
from .export import build_workout_template_entry

# Tonal returns workout activities oldest first (docs/api-notes.md). On an
# incremental run we start this many workouts before the end of what we
# already have, so the first page overlaps known IDs (proving the list
# hasn't shifted) and everything newer comes after it.
INCREMENTAL_OVERLAP = 5

# Consecutive movement lookups that may come back empty before giving up for this run.
MAX_MOVEMENT_MISSES = 3

# Above this many unknown movement IDs, fetch the movement list once instead.
MOVEMENT_LIST_THRESHOLD = 5


@dataclass
class SyncResult:
    workouts_added: int
    full_refresh: bool
    lookups: int = 0
    warnings: list[str] = field(default_factory=list)


def _fetch_workouts(client, known: set[str], full: bool) -> tuple[list[dict], bool]:
    """(workouts, whether the whole list was fetched)."""
    if not full:
        start = max(0, len(known) - INCREMENTAL_OVERLAP)
        tail = [w for page in client.workout_pages(start_offset=start) for w in page if isinstance(w, dict)]
        if start == 0 or {w.get("id") for w in tail} & known:
            return tail, start == 0
        # No overlap with what we have: the list shifted (e.g. hard deletes). Refetch it all.
    return [w for page in client.workout_pages() for w in page if isinstance(w, dict)], True


def run_sync(conn, client, now: datetime, full_refresh: bool = False) -> SyncResult:
    """Fetch everything from Tonal first, then write it in one short transaction.

    Network calls never hold the database write lock, so the dashboard can save
    markers during a long first sync. Any failure before or during the write
    leaves the database unchanged.
    """
    known = db.known_workout_ids(conn)
    full = bool(full_refresh or now.weekday() == 6 or not known)
    lookups = 0
    warnings: list[str] = []

    # ---- 1. fetch (reads only) ------------------------------------------
    workouts, full = _fetch_workouts(client, known, full)

    types = dict(conn.execute(
        "SELECT template_id, workout_type FROM workouts WHERE template_id IS NOT NULL").fetchall())
    template_ids = set(types)
    set_movements = db.movement_ids_in_sets(conn)
    for w in workouts:
        if w.get("workoutId"):
            template_ids.add(w["workoutId"])
            types[w["workoutId"]] = w.get("workoutType")
        for s in w.get("workoutSetActivity") or []:
            if isinstance(s, dict) and s.get("movementId"):
                set_movements.add(s["movementId"])

    # Name lookups only for IDs never resolved (API etiquette). They're
    # cosmetic: an API error is a warning, retried next run, and never costs
    # the workouts above.
    templates: dict[str, str | None] = {}
    try:
        for tid in sorted(template_ids - db.known_template_ids(conn)):
            lookups += 1
            details = client.workout_template(tid)
            if details:
                templates[tid] = build_workout_template_entry(details).get("title")
    except api.TonalAPIError as e:
        warnings.append(f"workout names: {e}")

    movements: dict[str, tuple[str | None, str | None]] = {}
    try:
        unknown = set_movements - db.known_movement_ids(conn)
        if len(unknown) > MOVEMENT_LIST_THRESHOLD:
            lookups += 1  # one list request instead of one per movement (first sync)
            for m in client.movements():
                mid = m.get("id") if isinstance(m, dict) else None
                if mid in unknown:
                    movements[mid] = api.movement_fields(m)
            unknown -= set(movements)
        misses = 0
        for mid in sorted(unknown):
            if misses >= MAX_MOVEMENT_MISSES:
                break  # endpoint probably wrong or gone; don't hammer it, retry next run
            lookups += 1
            details = client.movement(mid)
            if details:
                misses = 0
                movements[mid] = api.movement_fields(details)
            else:
                misses += 1
    except api.TonalAPIError as e:
        warnings.append(f"movement names: {e}")

    history = client.strength_history()
    current = client.current_strength() or {}

    # ---- 2. write (one transaction; rolls back on any error) -------------
    added = 0
    with conn:
        for w in workouts:
            if db.upsert_workout(conn, w):
                added += 1
        for tid, title in templates.items():
            db.upsert_template(conn, tid, title, types.get(tid))
        for mid, (name, group) in movements.items():
            db.upsert_movement(conn, mid, name, group)
        if history:
            db.replace_strength_history(conn, history)
        db.save_muscle_snapshot(conn, now.date(), current.get("muscles") or {})
    return SyncResult(workouts_added=added, full_refresh=full, lookups=lookups, warnings=warnings)


def _error_text(e: BaseException) -> str:
    if isinstance(e, config.MissingCredentialsError):
        return "MissingCredentialsError: TONAL_EMAIL and TONAL_PASSWORD must be set"
    return f"{type(e).__name__}: {e}"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # emoji from api prints on non-UTF-8 consoles
    parser = argparse.ArgumentParser(prog="python -m toneget.sync",
                                     description="Sync your Tonal data into the ToneGet database.")
    parser.add_argument("--full-refresh", action="store_true",
                        help="refetch the whole workout list (catches edits and deletions)")
    args = parser.parse_args(argv)
    config.load_env_file()  # optional local .env; never overrides real env vars

    try:
        conn = db.connect(config.db_path())
    except Exception as e:
        print(f"ToneGet sync failed: cannot open database: {_error_text(e)}", file=sys.stderr)
        return 1

    run_id = db.start_sync_run(conn)
    try:
        email, password = config.get_credentials(interactive=False)
        client = api.login(email, password)
        result = run_sync(conn, client, datetime.now().astimezone(), full_refresh=args.full_refresh)
    except Exception as e:
        msg = _error_text(e)
        db.finish_sync_run(conn, run_id, "failed", 0, msg)
        print(f"ToneGet sync failed: {msg}", file=sys.stderr)
        conn.close()
        return 1

    note = ("Name lookups skipped (retried next run): " + "; ".join(result.warnings)) if result.warnings else None
    db.finish_sync_run(conn, run_id, "ok", result.workouts_added, note)
    kind = "full" if result.full_refresh else "incremental"
    print(f"ToneGet sync ok: added {result.workouts_added} workouts, "
          f"{result.lookups} name lookups, {kind} refresh")
    if note:
        print(f"ToneGet sync warning: {note}")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
