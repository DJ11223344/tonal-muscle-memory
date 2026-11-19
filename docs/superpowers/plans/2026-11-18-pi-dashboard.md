# ToneGet Pi Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn ToneGet into an unattended daily sync into SQLite on a Raspberry Pi, plus a LAN-only Flask dashboard for lift, muscle-group and total-work trends with date ranges, baseline markers and plateau flags. Include a re-runnable `install.sh` that sets the Pi up.

**Architecture:** A `toneget/` package. `api.py` talks to Tonal. `sync.py` upserts into SQLite through `db.py`. `metrics.py` holds pure trend and plateau functions. `queries.py` loads rows for the web layer. `web/` is a Flask app with server-rendered pages and vendored Chart.js. On the Pi, systemd runs the sync on a daily timer and gunicorn serves the web app. `deploy/install.sh` installs everything.

**Tech Stack:** Python ≥3.11 (Pi OS Bookworm ships 3.11; dev PC has 3.13), requests, Flask 3, gunicorn, SQLite (stdlib `sqlite3`), Chart.js 4 + date-fns adapter + annotation plugin (vendored), pytest, bash + systemd + ufw.

**Spec:** `docs/superpowers/specs/2026-11-18-pi-dashboard-design.md`. Read it before starting any task.

## Global Constraints

- Credentials are never stored in code or the repo, and never printed or logged. Error messages must not include Auth0 response bodies.
- `TONAL_EMAIL` / `TONAL_PASSWORD` env vars; on the Pi they live in `/etc/toneget/credentials.env` (`root:toneget`, `0640`).
- `TONEGET_DB` sets the DB path. Default: `toneget.db` in the project root (gitignored). On the Pi: `/var/lib/toneget/toneget.db`.
- `TONEGET_PORT` sets the web port. **Default 8081.** On the Pi it lives in `/etc/toneget/web.env`.
- The web service never loads `credentials.env` and never calls the Tonal API.
- The existing interactive `python sync_workouts.py [--full|--no-gzip|--json-only]` behaves exactly as today. The only change: it uses the env vars when they are set.
- No CDN: front-end libraries are vendored under `toneget/web/static/vendor/`.
- Weights are in lbs. Deleted activities (`deleted_at` set) are excluded from every metric, total and chart.
- Fixtures and tests use synthetic data only. Never commit a real export.
- **Never commit `g1yfbn6wdazh1.jpeg`** (the owner's visual reference; locally excluded via `.git/info/exclude`). Use it as a style guide only (spec §6 "Visual reference & style").
- Dark theme by default; one fixed colour per series (overall, upper, lower, core, and each workout-type group), defined once as CSS custom properties and reused by `charts.js`.
- Everything except `deploy/` must run on Windows 10 for development.
- Tonal API etiquette: name lookups only for IDs not already in the DB, and a full workout-list refetch only on Sundays, on `--full-refresh`, or on an empty DB.

## Review Focus

1. **Brand-new install / empty DB** (no sync yet, or zero workouts). Every page should render an empty state, not a 500. Tests in Tasks 6–8 (`test_*_empty_db`).
2. **Sync fails partway** (bad password, network drop, Tonal 5xx). The run should be recorded as `failed` with a credential-free error, the process should exit non-zero, and no half-written workouts should remain. Tests in Task 4 (`test_sync_failure_rolls_back`) and Task 2 (`test_auth_error_message_has_no_body`).
3. **Odd or missing fields from Tonal** (null `weight`, null or 0 `oneRepMax`, missing `beginTime`, unknown movement). These should be skipped or shown by ID, never crash. Tests in Tasks 3 and 5 (`test_upsert_workout_tolerates_nulls`, `test_estimate_1rm_nulls`).
4. **Thin history for a lift** (fewer than 3 sessions in the window, or nothing before the window). The lift should not be flagged as a plateau, and nothing should crash. Tests in Task 5 (`test_plateau_insufficient_*`).
5. **Bad date-range input** (start after end, garbage dates in the URL, "since baseline" with no baseline marker). The page should fall back to all time or swap the dates, not error. Tests in Task 5 (`test_resolve_range_*`) and Task 6 (`test_overview_bad_range_param`).

---

## File Map

```
toneget/__init__.py          __version__
toneget/config.py            env-based settings + credential lookup
toneget/api.py               Tonal HTTP calls (moved from sync_workouts.py) + TonalClient
toneget/export.py            JSON export/trim logic (moved from sync_workouts.py)
toneget/db.py                schema, migrations, writes
toneget/sync.py              unattended sync; `python -m toneget.sync`
toneget/metrics.py           pure functions: e1RM, eligibility, aggregates, plateau, ranges
toneget/queries.py           read helpers that return metrics dataclasses
toneget/web/__init__.py
toneget/web/__main__.py      dev server: `python -m toneget.web`
toneget/web/app.py           create_app(), routes
toneget/web/templates/*.html
toneget/web/static/app.css, charts.js, vendor/*.js
sync_workouts.py             thin wrapper, same CLI
deploy/install.sh, toneget-sync.service, toneget-sync.timer,
deploy/toneget-web.service, credentials.env.example, web.env.example
docs/raspberry-pi-setup.md
docs/api-notes.md            field names discovered in Task 1 (no personal data)
tests/conftest.py, tests/test_*.py, tests/fixtures/*.json (synthetic)
requirements.txt, requirements-dev.txt, .gitignore, README.md
```

---

### Task 1: Discover the real API shape (with the owner)

Many later tasks depend on field names the spec could not pin. This task records them. It needs the owner's Tonal login, so the **owner runs the commands**. Suggest they type them with the `!` prefix.

**Files:**
- Create: `docs/api-notes.md`
- Create (scratch, not committed): a probe script in the session scratchpad

- [ ] **Step 1:** Ask the owner to run `! python sync_workouts.py --full --no-gzip`. This creates a gitignored `tonal_workouts_*.json`.
- [ ] **Step 2:** Use a Python one-off on that file (keys only, never print values) to record:
  - workout keys
  - set keys
  - the date key of `strengthScoreHistory` entries
  - the keys of `currentStrengthScores.raw` entries
  - which set field(s) encode the mode (eccentric/chains/spotter/ISO), and their distinct values
  - whether `deletedAt` ever appears non-null
  - the distinct `workoutType` values (these feed `WORKOUT_TYPE_GROUPS` in Task 5)
  - the format of each muscle's `updatedAt` in `currentStrengthScores.raw`
  - whether the API's first page is newest-first (compare `beginTime` order in a fresh fetch, not the sorted export)
- [ ] **Step 3:** Write a scratchpad probe that reads `TONAL_EMAIL`/`TONAL_PASSWORD` from env, authenticates with `toneget`'s existing `authenticate`, and requests one known `movementId` at `GET {API_BASE}/v6/movements/{id}`. If that returns non-200, also try `GET {API_BASE}/v6/movements` (list). It prints only status codes and top-level keys. Ask the owner to set the env vars in their own shell and run it.
- [ ] **Step 4:** Write `docs/api-notes.md` with field names only: no IDs, values or names from the owner's data. Include:
  - the workout field names used for `end_time` and `duration`
  - the strength-history date field
  - the mode field and its non-standard values (these become `NON_STANDARD_MODES` in Task 5)
  - the `workoutType` values with a proposed group for each (Coach programs / Free lift / Custom / Other). Confirm the grouping with the owner.
  - `API_NEWEST_FIRST: true|false`
  - the movement-name endpoint plus the `name`/`muscle_group` keys, or `MOVEMENT_ENDPOINT: none`
- [ ] **Step 5:** Commit: `git add docs/api-notes.md && git commit -m "docs: record Tonal API field shapes"`

All later tasks read `docs/api-notes.md`. Where this plan writes a field name in `<angle brackets>`, use the value from the notes.

---

### Task 2: Package skeleton, config and credential lookup

**Files:**
- Create: `toneget/__init__.py`, `toneget/config.py`, `toneget/api.py`, `toneget/export.py`, `requirements-dev.txt`, `tests/conftest.py`, `tests/test_config.py`, `tests/test_cli_compat.py`
- Modify: `sync_workouts.py` (becomes a wrapper), `requirements.txt`, `.gitignore`

**Interfaces:**
- Produces:
  - `toneget.__version__: str` (`"3.2.0"`)
  - `config.get_credentials(interactive: bool) -> tuple[str, str]`: reads the env vars; if either is missing and `interactive`, prompts as today (`input` / `getpass`); otherwise raises `config.MissingCredentialsError`.
  - `config.db_path() -> pathlib.Path`
  - `config.web_port() -> int`: raises `ValueError` if the value is outside 1–65535 or not an int.
  - `api.authenticate`, `get_user_info`, `get_user_profile`, `download_workouts`, `get_workout_template`, `get_strength_score_history`, `get_current_strength_scores` (moved unchanged, except for the auth error fix below)
  - `export.trim_export`, `save_export`, `print_summary`, and the rest of the export helpers (moved unchanged)

- [ ] **Step 1: Write failing tests** in `tests/test_config.py`:
  - `test_credentials_from_env`: monkeypatch both vars → returns `(email, password)`; `input` is never called.
  - `test_credentials_missing_noninteractive_raises` → `MissingCredentialsError`.
  - `test_credentials_missing_interactive_prompts`: monkeypatch `builtins.input` and `getpass.getpass`.
  - `test_db_path_default`: equals `<repo root>/toneget.db`.
  - `test_db_path_env`
  - `test_web_port_default`: `== 8081`.
  - `test_web_port_env`: `"9000"` → `9000`.
  - `test_web_port_invalid`: `"0"`, `"70000"` and `"abc"` each raise `ValueError`.

  In `tests/test_cli_compat.py`, add `test_auth_error_message_has_no_body`. Mock `requests.post` to return status 500 with text `"SECRET-TOKEN"`; `pytest.raises(Exception)` and assert `"SECRET-TOKEN" not in str(exc)`.
- [ ] **Step 2:** Run `python -m pytest -q`. Expected: FAIL (module not found).
- [ ] **Step 3: Implement.**
  - Move the code into `api.py` and `export.py` (the existing functions keep their names).
  - In `authenticate`, change the generic error to `f"Authentication failed: HTTP {response.status_code}"`.
  - Rewrite `sync_workouts.py` as a wrapper: `main()` keeps the same flags and output, and calls `config.get_credentials(interactive=True)`.
  - `requirements.txt`: add `flask>=3.0` and `gunicorn>=22.0`.
  - `requirements-dev.txt`: `-r requirements.txt` and `pytest>=8`.
  - `.gitignore`: add `toneget.db*`.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass. Then run `python sync_workouts.py --help` (or start it and Ctrl+C at the prompt) and confirm the banner prints unchanged.
- [ ] **Step 5:** Commit: `git commit -m "refactor: split ToneGet into package; env-based credentials"`

---

### Task 3: Database schema and writes

**Files:**
- Create: `toneget/db.py`, `tests/test_db.py`, `tests/fixtures/workouts.json` (synthetic: 3 workouts, one with `deletedAt`, one with null `weight`/`oneRepMax` sets, keys per `docs/api-notes.md`)

**Interfaces:**
- Consumes: `config.db_path()`
- Produces (all take `conn: sqlite3.Connection` first):
  - `connect(path: Path) -> sqlite3.Connection`: creates parent dirs; enables `PRAGMA journal_mode=WAL` (the web app reads while sync writes) and `foreign_keys=ON`; sets `row_factory=sqlite3.Row`; calls `migrate`.
  - `migrate(conn) -> int`: returns the schema version. Use a `schema_version` table plus an ordered list `MIGRATIONS: list[str]`. Version 1 creates every table in spec §4 (`workouts`, `sets`, `movements`, `templates`, `strength_history`, `muscle_scores`, `markers`, `sync_runs`), with columns exactly as listed there. `sets` gets a `mode TEXT` column and `ON DELETE CASCADE` to `workouts`. `muscle_scores` has PK `(snapshot_date, muscle)`. `strength_history` has PK `date`.
  - `upsert_workout(conn, w: dict) -> bool`: True if newly inserted. It replaces that workout's sets, sets `deleted_at` from `deletedAt`, stores `raw_json`, and skips sets with no `movementId`. A workout with no `beginTime` is skipped and returns False.
  - `known_workout_ids(conn) -> set[str]`
  - `known_template_ids(conn) -> set[str]`
  - `upsert_template(conn, id: str, title: str | None, workout_type: str | None) -> None`
  - `movement_ids_in_sets(conn) -> set[str]`
  - `known_movement_ids(conn) -> set[str]`
  - `upsert_movement(conn, id: str, name: str | None, muscle_group: str | None) -> None`: never overwrites `name_override` or `excluded_from_strength`.
  - `set_movement_prefs(conn, id: str, name_override: str | None, excluded: bool) -> None`
  - `replace_strength_history(conn, rows: list[dict]) -> None`: rows use the `<history date key>`, `overall`, `upper`, `lower` and `core`.
  - `save_muscle_snapshot(conn, snapshot_date: date, muscles: dict[str, dict]) -> None`: takes `parsed['muscles']` (score, region, updatedAt); stores `updated_at`; upserts on PK.
  - `start_sync_run(conn) -> int`
  - `finish_sync_run(conn, run_id: int, status: Literal["ok","failed"], workouts_added: int, error: str | None = None) -> None`
  - `last_successful_sync(conn) -> datetime | None`
  - `list_markers(conn) -> list[sqlite3.Row]` (sorted by date)
  - `add_marker(conn, d: date, label: str, is_baseline: bool, starts_era: bool = False, note: str = "") -> int`
  - `update_marker(conn, id: int, d: date, label: str, is_baseline: bool, starts_era: bool, note: str) -> None`
  - `delete_marker(conn, id: int) -> None`

- [ ] **Step 1: Write failing tests** (every test uses `connect(tmp_path / "t.db")`):
  - `test_migrate_idempotent`: second call returns the same version; tables exist.
  - `test_upsert_workout_new_then_existing`: True, then False; the set count is unchanged on the second upsert.
  - `test_upsert_workout_soft_delete`: the fixture workout with `deletedAt` has `deleted_at` not null.
  - `test_upsert_workout_tolerates_nulls`: null weight/1RM sets are stored with NULLs; a workout without `beginTime` returns False and is not stored.
  - `test_upsert_movement_preserves_prefs`: set prefs, then upsert again; the override and exclude flag survive.
  - `test_muscle_snapshot_same_day_overwrites`
  - `test_sync_run_lifecycle`: `last_successful_sync` is None after a `failed` run and set after an `ok` run.
  - `test_markers_crud`
- [ ] **Step 2:** Run `python -m pytest tests/test_db.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `toneget/db.py`.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git commit -m "feat: SQLite schema and write helpers"`

---

### Task 4: Unattended sync

**Files:**
- Create: `toneget/sync.py`, `tests/test_sync.py`
- Modify: `toneget/api.py` (add `TonalClient`)

**Interfaces:**
- Consumes: Task 3 `db.*`, Task 2 `api.*`, `config.get_credentials`, `config.db_path`
- Produces:
  - `api.TonalClient(id_token: str, user_id: str)`, with these methods:
    - `workout_pages(limit: int = 100) -> Iterator[list[dict]]` (header pagination, as in `download_workouts`)
    - `workout_template(id) -> dict | None`
    - `movement(id) -> dict | None`: uses the endpoint from `docs/api-notes.md`; always None if `MOVEMENT_ENDPOINT: none`
    - `strength_history() -> list[dict]`
    - `current_strength() -> dict`
  - `api.login(email: str, password: str) -> TonalClient`
  - `sync.SyncResult` dataclass: `workouts_added: int`, `full_refresh: bool`
  - `sync.run_sync(conn, client, now: datetime, full_refresh: bool = False) -> SyncResult`
  - `sync.main(argv: list[str] | None = None) -> int`: flags `--full-refresh`; returns 0 on success and 1 on any failure.

`run_sync` rules:
- Full refresh when `full_refresh`, when `now.weekday() == 6`, when `known_workout_ids` is empty, or when `API_NEWEST_FIRST` is false. Otherwise stop paginating after the first page whose IDs are all already known.
- All data writes go in one transaction (`with conn:`). On an exception, roll back and re-raise.
- `main` wraps the work in `start_sync_run` / `finish_sync_run`. On failure, `error` is `f"{type(e).__name__}: {e}"`. This is safe because of the Task 2 fix, and `MissingCredentialsError` gets a fixed message.
- Fetch template titles only for `template_id`s not in `known_template_ids`, and movement names only for `movement_ids_in_sets - known_movement_ids`.
- Write the strength history and today's muscle snapshot.
- Print one summary line: added count, lookups made, and full or incremental.

- [ ] **Step 1: Write failing tests** with a `FakeClient` in `tests/test_sync.py` that serves pages from the fixtures and counts calls:
  - `test_first_sync_imports_all_and_names`
  - `test_second_sync_makes_no_name_lookups`: lookup counters are 0.
  - `test_incremental_stops_after_known_page`: monkeypatch `API_NEWEST_FIRST=True`; on a weekday, only page 1 is requested.
  - `test_sunday_forces_full_refresh`
  - `test_sync_failure_rolls_back`: the fake raises on page 2; the DB has no workouts from page 1; `main` returns 1; the last `sync_runs` row is `failed`.
  - `test_main_missing_credentials_returns_1`: no env vars; returns 1; the error is recorded.
  - `test_muscle_snapshot_written`
- [ ] **Step 2:** Run `python -m pytest tests/test_sync.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `TonalClient`, `login`, `run_sync` and `main` (`if __name__ == "__main__": sys.exit(main())`).
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Live check with the owner.** Have them set the env vars in their shell, then run `! python -m toneget.sync` twice. The first run imports everything. The second reports ~0 added and 0 lookups.
- [ ] **Step 6:** Commit: `git commit -m "feat: unattended incremental sync into SQLite"`

---

### Task 5: Metrics

**Files:**
- Create: `toneget/metrics.py`, `tests/test_metrics.py`

**Interfaces:**
- Produces:
  - `SetRecord` (frozen dataclass): `workout_id: str`, `movement_id: str`, `day: date`, `weight: float | None`, `reps: int | None`, `tonal_1rm: float | None`, `mode: str | None`
  - `NON_STANDARD_MODES: frozenset[str]` (values from `docs/api-notes.md`)
  - `estimate_1rm(weight, reps, tonal_1rm) -> float | None`: uses `tonal_1rm` if > 0; otherwise Epley `weight * (1 + reps/30)` when `weight > 0` and `1 <= reps <= 12`; otherwise None.
  - `counts_for_strength(s: SetRecord) -> bool`: weight > 0, reps ≥ 1, and mode not in `NON_STANDARD_MODES`.
  - `session_bests(sets: Iterable[SetRecord]) -> dict[str, list[tuple[date, float]]]`: per movement, the best e1RM per workout, sorted by date; only counting sets.
  - `is_plateau(sessions: list[tuple[date, float]], today: date, weeks: int = 4, min_sessions: int = 3, threshold: float = 0.01) -> bool`
  - `PeriodTotal` dataclass: `period_start: date`, `volume: float`, `reps: int`, `workouts: int`, `minutes: float`
  - `period_totals(workouts: Iterable[WorkoutRecord], period: Literal["week","month"]) -> list[PeriodTotal]`: weeks start Monday; empty periods inside the span are included as zeros, so charts show the gaps.
  - `WorkoutRecord` dataclass: `id`, `day: date`, `volume: float`, `reps: int`, `minutes: float`
  - `DateRange` dataclass: `start: date | None` (None = all time), `end: date`
  - `RANGE_PRESETS = ("baseline", "4w", "3m", "6m", "1y", "all", "custom")`
  - `resolve_range(preset: str | None, start: str | None, end: str | None, baseline: date | None, today: date) -> DateRange`
  - `WorkoutRecord` gains `workout_type: str | None` and `sets: int`
  - `WORKOUT_TYPE_GROUPS: dict[str, str]` (`workoutType` → `"coach" | "free" | "custom"`; unknown → `"other"`, custom detection as in `is_custom_workout`)
  - `period_totals_by_group(workouts, period) -> list[tuple[date, dict[str, float]]]`: volume per group per period, with gaps filled
  - `range_change(values: list[tuple[date, float]]) -> RangeChange | None`: dataclass `start: float`, `end: float`, `pct: float | None` (None if start is 0); None if there are no values
  - `Era` dataclass: `label: str`, `start: date`, `end: date`
  - `build_eras(markers: list[MarkerRecord], today: date) -> list[Era]`: from the markers with `starts_era`, sorted; each ends the day before the next; the last ends today
  - `MarkerRecord` dataclass: `date: date`, `label: str`, `is_baseline: bool`, `starts_era: bool`
  - `EraSummary` dataclass: `era: Era`, `workouts: int`, `volume: float`, `overall_start: float | None`, `overall_end: float | None`
  - `summarize_eras(eras, workouts, strength_history: list[tuple[date, float]]) -> list[EraSummary]`
  - `FrozenScore` dataclass: `name: str`, `value: float`, `since: date`, `days: int`
  - `frozen_regions(history: dict[str, list[tuple[date, float]]], today: date, min_days: int = 60) -> list[FrozenScore]`: a region whose last change is ≥ `min_days` ago
  - `frozen_muscles(muscles: list[tuple[str, float, date]], workout_days: list[date], today: date, min_days: int = 60) -> list[FrozenScore]`: `updated_at` ≥ `min_days` ago *and* at least one workout since then
  - `imbalance(scores: dict[str, float]) -> tuple[str, str, float] | None`: (highest, lowest, ratio); None if there are fewer than 2 scores or the lowest is 0
  - `peak_lifts(sets: Iterable[SetRecord], top: int = 6) -> list[tuple[str, float, float]]`: (movement_id, best load, best e1RM), counting sets only, sorted by best load descending

`is_plateau` algorithm (the callers pass sessions already limited to the range start):
```
window_start = today - timedelta(weeks=weeks)
recent = [v for d, v in sessions if d > window_start]
prior  = [v for d, v in sessions if d <= window_start]
if len(recent) < min_sessions or not prior: return False
return max(recent) < max(prior) * (1 + threshold)
```

`resolve_range` rules:
- An unknown or None preset becomes `"baseline"`.
- `"baseline"` with no baseline becomes all time.
- `"custom"` parses ISO dates. An unparseable value is treated as missing. If start > end, they are swapped. A missing end means today.

- [ ] **Step 1: Write failing tests:**
  - `test_estimate_1rm_prefers_tonal` (`(100, 5, 120) → 120`)
  - `test_estimate_1rm_epley` (`(100, 10, None) → 133.33±0.01`)
  - `test_estimate_1rm_nulls`: `(None, 5, None)`, `(100, 0, None)` and `(100, 15, None)` each give None.
  - `test_estimate_1rm_zero_tonal_falls_back`: `(100, 5, 0)` gives Epley `116.67±0.01`.
  - `test_counts_for_strength_excludes_modes`
  - `test_session_bests_one_per_workout`
  - `test_plateau_flat_is_true` (prior 100, recent 100/100.5/100.9 → True)
  - `test_plateau_one_percent_gain_is_false` (recent includes 101.0 → False)
  - `test_plateau_insufficient_sessions` (2 recent → False)
  - `test_plateau_insufficient_prior` (no prior → False)
  - `test_period_totals_fills_gaps`
  - `test_period_totals_month`
  - `test_resolve_range_baseline_default`
  - `test_resolve_range_baseline_missing_is_all`
  - `test_resolve_range_presets`: `4w` → start = today−28d; `3m`/`6m`/`1y` subtract calendar months/years (clamp the day).
  - `test_resolve_range_custom_swapped`
  - `test_resolve_range_custom_garbage`
  - `test_period_totals_by_group_unknown_type_is_other`
  - `test_range_change_pct` (`[(d1, 438), (d2, 1357)]` → pct ≈ 209.8)
  - `test_range_change_zero_start_pct_none`
  - `test_range_change_empty_none`
  - `test_build_eras_ends_day_before_next`
  - `test_build_eras_ignores_non_era_markers`
  - `test_build_eras_none`: no era markers → `[]`
  - `test_summarize_eras_counts_and_scores`
  - `test_frozen_regions_flat_60_days`
  - `test_frozen_regions_recent_change_not_frozen`
  - `test_frozen_muscles_requires_workouts_since` (stale but no workouts since → not frozen)
  - `test_imbalance_ratio` (`{"Back": 2007, "Biceps": 983}` → `("Back", "Biceps", ≈2.04)`)
  - `test_imbalance_single_or_zero_none`
  - `test_peak_lifts_top_n_excludes_nonstandard`
- [ ] **Step 2:** Run `python -m pytest tests/test_metrics.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `toneget/metrics.py`. Pure functions, no I/O.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git commit -m "feat: e1RM, plateau, period totals and date ranges"`

---

### Task 6: Web app shell, range control and Overview page

**Files:**
- Create: `toneget/queries.py`, `toneget/web/__init__.py`, `toneget/web/__main__.py`, `toneget/web/app.py`, `toneget/web/templates/base.html`, `_range.html`, `overview.html`, `toneget/web/static/app.css`, `toneget/web/static/charts.js`, `toneget/web/static/vendor/chart.umd.min.js` (chart.js@4.4.1), `chartjs-adapter-date-fns.bundle.min.js` (chartjs-adapter-date-fns@3.0.0), `chartjs-plugin-annotation.min.js` (chartjs-plugin-annotation@3.0.1), `tests/test_web_overview.py`, `tests/test_queries.py`

**Interfaces:**
- Consumes: `db.connect`, `db.list_markers`, `db.last_successful_sync`, `metrics.*`, `config.db_path`, `config.web_port`
- Produces:
  - `queries.load_sets(conn, rng: DateRange) -> list[SetRecord]` (non-deleted workouts only; joins `sets`→`workouts` for `day`)
  - `queries.load_workouts(conn, rng: DateRange) -> list[WorkoutRecord]`
  - `queries.load_strength_history(conn, rng) -> list[dict]`
  - `queries.latest_baseline(conn) -> date | None`
  - `queries.movement_names(conn) -> dict[str, str]`: the override, else the name, else the `movement_id`
  - `queries.excluded_movements(conn) -> set[str]`
  - `web.app.create_app(db_path: Path | None = None) -> Flask`: opens a connection per request (`flask.g`). Registers a `range_for_request()` helper that calls `resolve_range` with the `range`/`start`/`end` query params and exposes `rng` and the current query string to templates.
  - Template contract: `base.html` has nav links (Overview `/`, Lifts `/lifts`, Muscles `/muscles`, Workouts `/workouts`, Markers `/markers`) that preserve the range query string. A sync-status banner shows a warning if `last_successful_sync` is None or older than 36 h.
  - `create_app` also registers `overlay_for_request() -> Literal["markers","eras","both"]` (`?overlay=`; default and fallback `"both"`). Templates include a "Show: Markers / Eras / Both" control next to the range control, and nav links preserve `overlay` too.
  - Each chart is a `<canvas data-chart="<id>">` plus `<script type="application/json" id="<id>-data">` holding `{type, datasets, markers:[{date,label,is_baseline}], eras:[{label,start,end}], callouts:[{date,value,text}]}`. The server leaves out `markers` or `eras` according to `overlay`.
  - `charts.js` renders every such canvas with a time x-axis:
    - markers as vertical annotation lines (baseline solid, others dashed)
    - eras as translucent box annotations, with the label along the top; data before the first era gets an unlabelled muted band
    - `callouts` as small label annotations
    - line datasets get their final value labelled at the line end
  - `charts.js` exports nothing global except `renderCharts()`. Series colours come from the CSS custom properties `--c-overall`, `--c-upper`, `--c-lower`, `--c-core`, `--c-coach`, `--c-free`, `--c-custom`, `--c-other`.
  - `queries.load_markers(conn) -> list[MarkerRecord]`
  - `queries.load_region_history(conn, rng) -> dict[str, list[tuple[date, float]]]` (keys `overall`/`upper`/`lower`/`core`)
  - `python -m toneget.web` runs `create_app().run(host="127.0.0.1", port=config.web_port())`.

Overview content (spec §6, top to bottom; style per "Visual reference & style"):
- **Header.** The range dates and a one-line headline ("N workouts, X lbs"), with an overall strength score card on the right showing `range_change` as "start → end (+x%)".
- **KPI tiles** (a responsive grid): volume, workouts, sets, reps & hours, upper score and lower score. The score tiles use `range_change`.
- **Combined chart.** Strength score lines (overall/upper/lower/core), with `frozen_regions` callouts like "Core frozen at 1,087 (993 days)". Directly below, monthly volume stacked by group from `period_totals_by_group`, aligned to the same x range (two canvases with identical min/max). Era bands and markers on both.
- **Era cards:** one per `summarize_eras` entry (dates, label, workouts, volume, score start → end). The section is hidden if there are no eras, with a link to Markers explaining how to add one.
- **Peak lifts grid:** `peak_lifts` with names from `movement_names`, linking to the lift page.
- A total-work section with a Week/Month toggle (`?period=week|month`, default week) and four bar charts from `period_totals`: volume, reps, workouts and minutes.
- A plateau list: movements not excluded where `is_plateau` is true, linking to `/lifts/<id>`.

- [ ] **Step 1: Write failing tests** using Flask's `test_client` on a temp DB seeded via `db.upsert_workout` from the fixtures:
  - `test_overview_empty_db`: 200; contains "No workouts yet" and the sync warning.
  - `test_overview_with_data`: 200; contains the chart canvases.
  - `test_overview_period_month`: `?period=month` → the total-work JSON has month-start dates.
  - `test_overview_overlay_markers_only`: `?overlay=markers` → chart JSON has `markers` and no `eras`.
  - `test_overview_overlay_bad_value_defaults_both`
  - `test_overview_no_eras_shows_hint`
  - `test_overview_era_cards_rendered` (seed 2 era markers)
  - `test_overview_frozen_callout` (seed core history flat for 90 days)
  - `test_overview_bad_range_param`: `?range=custom&start=zzz&end=2020-13-40` → 200.
  - `test_nav_preserves_range`: `?range=3m` → nav hrefs contain `range=3m`.
  - `test_load_sets_excludes_deleted` (in `test_queries.py`)
- [ ] **Step 2:** Run `python -m pytest tests/test_web_overview.py tests/test_queries.py -q`. Expected: FAIL.
- [ ] **Step 3:** Download the three vendor files from `https://cdn.jsdelivr.net/npm/<pkg>@<ver>/dist/...` into `static/vendor/` once and commit them. Implement `queries.py`, `app.py`, the templates and the JS. Layout must be responsive (usable at phone width) and dark by default. Compare against the reference image for density and hierarchy, but don't copy its text.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass. Then run `python -m toneget.web` against the DB from Task 4, open `http://127.0.0.1:8081`, and check that the charts render and range presets change them.
- [ ] **Step 5:** Commit: `git commit -m "feat: web app shell, range control and overview"`

---

### Task 7: Lifts pages

**Files:**
- Create: `toneget/web/templates/lifts.html`, `lift_detail.html`, `tests/test_web_lifts.py`
- Modify: `toneget/web/app.py`

**Interfaces:**
- Consumes: `queries.load_sets`, `movement_names`, `excluded_movements`; `metrics.session_bests`, `is_plateau`; `db.set_movement_prefs`
- Produces:
  - Routes: `GET /lifts`, `GET /lifts/<movement_id>`, `POST /lifts/<movement_id>/prefs` (form fields `name_override`, `excluded`; redirects back with the range preserved). Unknown IDs return 404.
  - `/lifts` is a table with columns name, sessions in range, best e1RM, change over range (first-session best vs. last-session best, in lbs and %), and a plateau badge. It is sortable by any column via `?sort=`. Excluded movements are listed in a separate collapsed section.
  - `/lifts/<id>` shows an e1RM chart (session points plus a running-best line, with markers), a best-sets table (date, weight × reps, e1RM), and the prefs form.

- [ ] **Step 1: Write failing tests:**
  - `test_lifts_empty_db`: 200.
  - `test_lifts_lists_movements_by_name`
  - `test_lift_unknown_id_404`
  - `test_lift_prefs_exclude_moves_to_excluded_section`
  - `test_lift_name_override_shown`
  - `test_lift_plateau_badge` (seed a flat history ending today)
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the routes and templates.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass. Do a manual browser check on real data.
- [ ] **Step 5:** Commit: `git commit -m "feat: lifts list and lift detail pages"`

---

### Task 8: Muscles and Workouts pages

**Files:**
- Create: `toneget/web/templates/muscles.html`, `workouts.html`, `workout_detail.html`, `tests/test_web_browse.py`
- Modify: `toneget/web/app.py`, `toneget/queries.py`

**Interfaces:**
- Produces:
  - `queries.load_muscle_snapshots(conn, rng) -> dict[str, list[tuple[date, int]]]`
  - `queries.latest_muscle_scores(conn) -> list[sqlite3.Row]`
  - `queries.list_workouts(conn, rng, sort: str, page: int, per_page: int = 50) -> tuple[list[sqlite3.Row], int]`
  - `queries.workout_sets(conn, workout_id) -> list[sqlite3.Row]`
  - Routes: `GET /muscles`, `GET /workouts` (`?sort=date|volume|duration`, `?page=`), `GET /workouts/<id>` (404 if unknown or deleted)
  - `/muscles` has three parts:
    - a region chart over time from `strength_history` (with eras, markers and frozen callouts, as on the overview)
    - a **ranked horizontal bar list** of every muscle's latest score, sorted descending and coloured by region. Each muscle has a "Frozen since <date>" tag from `frozen_muscles`, and an `imbalance` note sits above the list.
    - per-muscle trend charts only for muscles with ≥2 snapshots, with the note "Per-muscle history starts at your first sync."
  - `/workouts/<id>`: a sets table (movement name, weight, reps, e1RM, mode) in set order.

- [ ] **Step 1: Write failing tests:**
  - `test_muscles_empty_db`
  - `test_muscles_single_snapshot_shows_note_no_trend`
  - `test_muscles_ranked_descending_with_frozen_tag`
  - `test_muscles_imbalance_note`
  - `test_workouts_empty_db`
  - `test_workouts_pagination`
  - `test_workout_detail_deleted_404`
  - `test_workout_detail_unknown_movement_shows_id`
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the queries, routes and templates.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git commit -m "feat: muscles and workouts pages"`

---

### Task 9: Markers page

**Files:**
- Create: `toneget/web/templates/markers.html`, `tests/test_web_markers.py`
- Modify: `toneget/web/app.py`

**Interfaces:**
- Consumes: `db.add_marker`, `update_marker`, `delete_marker`, `list_markers`; `queries.latest_baseline`
- Produces:
  - Routes: `GET /markers`, `POST /markers` (add), `POST /markers/<id>` (edit), `POST /markers/<id>/delete`. All redirect to `/markers` (POST-redirect-GET).
  - Validation: `date` must be ISO and `label` is required (max 80 chars). On failure, re-render with the error message and status 400.
  - The form has checkboxes "Baseline (default range starts here)" and "Starts an era". The list shows each marker's flags, and for era markers it shows the computed end date (from `build_eras`).
  - The page explains in one line each: baseline markers set the default range; era markers start a shaded phase that runs until the next era.

- [ ] **Step 1: Write failing tests:**
  - `test_add_baseline_changes_default_range`: after adding a baseline on date D, `/` with no params uses start D.
  - `test_add_marker_invalid_date_400`
  - `test_add_marker_missing_label_400`
  - `test_edit_and_delete_marker`
  - `test_markers_in_chart_json` (overview JSON contains the marker)
  - `test_era_marker_appears_as_era_band` (overview JSON `eras` has the label, and the end date is the day before the next era)
  - `test_marker_can_be_baseline_and_era`
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement the routes and template.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass. Manual check: add a "Calibration" baseline and confirm the strength chart starts there with the line drawn.
- [ ] **Step 5:** Commit: `git commit -m "feat: markers and baseline management"`

---

### Task 10: Pi deployment files and install.sh

**Files:**
- Create: `deploy/toneget-sync.service`, `deploy/toneget-sync.timer`, `deploy/toneget-web.service`, `deploy/credentials.env.example`, `deploy/web.env.example`, `deploy/install.sh` (committed with the executable bit: `git update-index --chmod=+x deploy/install.sh`), `.gitattributes` (`*.sh text eol=lf`, `deploy/* text eol=lf`; Windows checkouts must not add CRLF)

**Unit contents** (spec §7):
- **`toneget-sync.service`:**
  - `Type=oneshot`, `User=toneget`, `Group=toneget`, `WorkingDirectory=/opt/toneget`
  - `EnvironmentFile=/etc/toneget/credentials.env`, `Environment=TONEGET_DB=/var/lib/toneget/toneget.db`
  - `ExecStart=/opt/toneget/.venv/bin/python -m toneget.sync`
  - Hardening: `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/toneget`, `ProtectHome=yes`, `PrivateTmp=yes`
- **`toneget-sync.timer`:** `OnCalendar=*-*-* 05:00:00`, `RandomizedDelaySec=30m`, `Persistent=true`, `WantedBy=timers.target`.
- **`toneget-web.service`:**
  - The same user, working directory, `TONEGET_DB` and hardening
  - `EnvironmentFile=/etc/toneget/web.env` (never `credentials.env`)
  - `ExecStart=/opt/toneget/.venv/bin/gunicorn -w 2 -b 0.0.0.0:${TONEGET_PORT} "toneget.web.app:create_app()"`
  - `Restart=on-failure`, `WantedBy=multi-user.target`
- **`credentials.env.example`:** `TONAL_EMAIL=you@example.com` and `TONAL_PASSWORD=change-me`.
- **`web.env.example`:** `TONEGET_PORT=8081`.

**`install.sh` contract:**
- `bash`, `set -euo pipefail`. Flags: `--port N`, `--reset-credentials`, `--no-firewall`, `-h`.
- Steps 1–11 exactly as in spec §7, including 6b. The behaviors that matter most:
  - Must run as root, from `/opt/toneget` (the resolved script dir is `/opt/toneget/deploy`).
  - Credential prompt: `read -r -p` for the email and `read -r -s -p` for the password. Write the file under `umask 077`, then `chown root:toneget` and `chmod 0640`. Never `echo` the password to stdout or pass it as an argument to another command; write it with `printf` to the file only.
  - Port: precedence is `--port`, then the existing `web.env`, then 8081. Validate 1–65535. Before writing, `ss -ltnpH "sport = :$PORT"`. If a listener exists and it isn't a gunicorn started by `toneget-web`, exit 1 with the process name and the hint "use --port".
  - Firewall:
    - LAN subnet is taken from `ip -o -f inet addr show "$(ip route show default | awk '{print $5; exit}')"`. Confirm with y/N; on N, ask for the subnet.
    - If `ufw` is inactive: list other listening TCP ports (`ss -ltnH`, excluding 22, the ToneGet port and loopback-only listeners). For each, ask "Allow port X from <subnet>? [Y/n]". Allow 22 first, then the ToneGet port and the chosen ports, then `ufw --force enable`.
    - If `ufw` is already active: delete the old ToneGet rule (the previous port from `web.env`) if the port changed, and add the new one.
  - First install = no DB file. Run `systemctl start toneget-sync`, then `journalctl -u toneget-sync -n 30 --no-pager`. If it fails, print the hint `sudo deploy/install.sh --reset-credentials`, but keep the web service running.
  - Re-run = update: pip install, re-copy the units, `daemon-reload`, restart the web service; do not re-prompt for credentials.
  - Final summary: `http://$(hostname).local:$PORT`, the `systemctl list-timers toneget-sync.timer` next-run line, and the log commands.

- [ ] **Step 1:** Write the unit files and examples.
- [ ] **Step 2:** Write `deploy/install.sh`.
- [ ] **Step 3:** Run `bash -n deploy/install.sh` (Git Bash). Expected: no output, exit 0. If `shellcheck` is available (`shellcheck --version`), run `shellcheck deploy/install.sh` and expect no findings; otherwise note it for the Pi in Task 11.
- [ ] **Step 4:** Grep check: `grep -n 'PASSWORD' deploy/install.sh`. Every hit must be a read into a variable or a `printf` into the credentials file; none may be an `echo` to the terminal, a log line, or a command argument.
- [ ] **Step 5:** Commit: `git commit -m "feat: Pi systemd units and install script"`

---

### Task 11: Setup guide, README, and Pi acceptance

**Files:**
- Create: `docs/raspberry-pi-setup.md`
- Modify: `README.md` (add a "Run it daily on a Raspberry Pi" section linking to the guide, plus the `python -m toneget.sync` / `python -m toneget.web` dev commands and the env vars)

**Guide contents:** the manual steps 1–5 from spec §7, verbatim in intent:
- Imager settings
- DHCP reservation
- `ssh-keygen -t ed25519` and adding the key as a **read-only deploy key** on the private repo
- `sudo install -d -o $USER /opt/toneget`
- `git clone git@github.com:<owner>/<repo>.git /opt/toneget`
- `sudo /opt/toneget/deploy/install.sh`

Then:
- what the script will ask
- how to change the port (`--port`) or credentials (`--reset-credentials`)
- updating (`git pull && sudo deploy/install.sh`)
- checking logs
- running a sync now (`sudo systemctl start toneget-sync`)
- reaching it over VPN

End with the backup warning and the one-line `sqlite3 … ".backup <dest>"` command.

- [ ] **Step 1:** Write the guide and the README section.
- [ ] **Step 2:** Run `python -m pytest -q`. Expected: all pass (full suite, final check on Windows).
- [ ] **Step 3:** Commit: `git commit -m "docs: Raspberry Pi setup guide"`
- [ ] **Step 4: Pi acceptance (owner, once the private repo exists).** Follow the guide on the Pi. Pass criteria:
  - `install.sh` completes; `shellcheck deploy/install.sh` is clean (`sudo apt install shellcheck`).
  - `systemd-analyze verify /etc/systemd/system/toneget-*.{service,timer}` reports no errors.
  - The first sync succeeds in the journal.
  - `http://toneget.local:8081` loads from another device on the LAN, and the owner's app on 8080 is still reachable.
  - Re-running `install.sh` makes no prompts and changes nothing.
  - `systemctl list-timers` shows the next run around 05:00.
  - `sudo -u toneget cat /etc/toneget/credentials.env` works, while `cat` as another non-root user is denied.
