# ToneGet on a Raspberry Pi: Daily Sync + Training Dashboard — Design

Date: 2026-11-18
Status: Draft for review

## Intent

Tonal's app exposes little of the data it records, and its charts don't answer
the question the owner actually has: **am I improving, where have I plateaued,
and how should I adjust training to work out more efficiently?**

This project turns ToneGet from a manual, interactive export into:

1. A **daily unattended sync** on a Raspberry Pi into a local database.
2. A **small web app**, reachable only on the home network (VPN when away),
   for browsing the data and seeing trend visualizations.

A specific motivating problem: the owner's earliest strength scores are wrong
(machine used incorrectly before a calibration; the score jumped ~50% after
recalibrating). Any "since day one" view therefore overstates progress. The
dashboard must make it easy to exclude that period without deleting data.

## Goals

- Run the export daily on the Pi with no human interaction.
- Credentials are never stored in code or in the git repo.
- Visualize, over any chosen date range:
  - **Specific lifts**: estimated 1RM and best set (weight × reps) per movement over time.
  - **Muscle groups**: Tonal strength scores (overall, upper/lower/core, per muscle) over time.
  - **Total work**: volume, reps, workout count, training time per week/month.
- **Plateau detection**: flag lifts whose best estimated 1RM hasn't improved in N weeks.
- **Baseline markers**: user-defined dated markers (e.g. "Calibration"); the
  default date range starts at the most recent baseline marker. Markers are
  drawn as annotations on time-series charts.
- **Training eras**: a marker can also start a named era (a phase of
  training) that runs until the next era starts. Eras are drawn as shaded,
  labelled bands and summarized as cards. Charts can show markers, eras, or
  both.
- **Frozen scores**: flag muscle/region strength scores that haven't changed
  in a long time — the muscle-group equivalent of a lift plateau.
- Visual direction: the owner's reference image (a dark, dense single-page
  Tonal dashboard; kept locally, not committed — see "Visual reference").
- Browse raw workouts (list + per-workout set detail).
- Clear Pi setup instructions (from fresh OS to running service).

## Non-goals

- Any access from outside the home network (owner uses a VPN for remote access).
- Multi-user support or user accounts.
- Editing or writing back workout data to Tonal.
- Downloading Tonal service content (programs, videos, movement library
  details beyond the movement's ID and display name).
- Mobile app; a responsive web page is enough.
- Automated backups (deferred by the owner to a later project).
- Publishing to the upstream GitHub repo. (The owner will create their own
  private repo themselves when the work is ready.)

## Anti-goals (would be a failure even if it "works")

- Credentials (password or tokens) committed to the repo, embedded in code,
  or readable by users other than the service account.
- Hammering Tonal's API (e.g. refetching every template/movement name daily) —
  increases ToS/ban risk the README already flags.
- Trend lines and plateau calls silently skewed by pre-calibration data.
- Breaking the existing interactive `python3 sync_workouts.py` JSON export.

## Constraints

- Hardware: Raspberry Pi (assume Pi 4 or newer, 64-bit Raspberry Pi OS Lite;
  Pi 3B+ should work, just slower). Runs headless.
- Python 3 only (matches existing project); keep dependencies small.
- Network: LAN-only. No reverse proxy, TLS or login required for v1.
- Development happens on Windows 10 first, so the sync and web app must run
  there too: the DB path comes from `TONEGET_DB` (default: a local file in
  the project folder, gitignored), credentials come from the environment or
  the interactive prompt, and the web app runs with Flask's dev server.
  Only the systemd units are Pi-specific.
- Tonal API is unofficial; endpoints/fields can change. Fail loudly, not silently.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| **A. Custom Python web app** (sync → SQLite → small Python server + chart pages) | Most code, but built around the owner's questions; plateau flags and per-lift views fit naturally; one language | **Chosen** by the owner |
| B. Grafana on top of the DB | Date ranges/annotations free, but per-lift 1RM and plateau logic become awkward SQL; heavier; poor for browsing raw data | Rejected |
| C. Static HTML rebuilt after each sync | Simplest to host, but markers need config edits + rebuild; limited room to grow | Rejected |

## Design

### 1. Code structure

Refactor the single script into a small package while keeping
`sync_workouts.py` as a working entry point for the existing interactive export.

```
toneget/
  api.py        # auth + Tonal API calls (moved from sync_workouts.py)
  export.py     # existing JSON export/trim logic
  db.py         # SQLite schema, migrations, upserts
  sync.py       # unattended DB sync (entry: python -m toneget.sync)
  metrics.py    # 1RM, weekly aggregates, plateau detection (pure functions)
  web/
    app.py      # Flask app
    templates/  # Jinja pages
    static/     # vendored Chart.js + date adapter + annotation plugin, CSS
sync_workouts.py  # thin wrapper; same CLI behavior as today
deploy/
  install.sh            # one-shot, re-runnable Pi setup/update script
  toneget-sync.service
  toneget-sync.timer
  toneget-web.service
  credentials.env.example
docs/raspberry-pi-setup.md
tests/
```

### 2. Credentials (never in code)

- `sync.py` reads `TONAL_EMAIL` and `TONAL_PASSWORD` from the environment.
- On the Pi they live in `/etc/toneget/credentials.env`, owned
  `root:toneget`, mode `0640`, loaded by systemd via `EnvironmentFile=`.
  Only the `toneget` service account and root can read it.
- `deploy/credentials.env.example` (placeholders only) is committed; the real
  file is never in the repo. `.gitignore` already ignores `.env`.
- Interactive `sync_workouts.py`: if the env vars are set use them, otherwise
  prompt as today.
- Credentials and tokens are never logged. Error messages must not echo the
  Auth0 response body if it could contain tokens.
- *Builder's call / possible later improvement:* store the refresh token
  instead of the password. Deferred because refresh-token rotation/expiry
  behavior of Tonal's Auth0 client is unknown.

### 3. Sync behavior (daily)

- Authenticate, fetch user info/profile.
- Fetch the workout-activity list (paginated, 100/page — a handful of
  requests) and **upsert** into SQLite by activity ID. Stop paginating early
  if the API is confirmed to return newest-first and a page contains only
  already-stored IDs (builder to verify ordering; full list fetch is the
  safe fallback).
- **Name lookups are cached**: fetch workout-template titles and movement
  names only for IDs not already in the DB. After the first run this is ~0–5
  requests/day.
- Fetch strength-score history and current per-muscle scores. Store a
  **daily snapshot** of current per-muscle scores, because the API only
  gives per-muscle scores "now" — per-muscle history only exists from the
  first sync onward. (Overall/upper/lower/core history is available back to
  the start.)
- **Deleted/edited activities:** activities with a non-null `deletedAt` are
  stored with a `deleted_at` value (soft delete) and excluded from every
  metric, total and chart. Because early-stop pagination would miss edits or
  deletions of older activities, the sync does a **full list refetch once a
  week** (Sundays) and on any run with `--full-refresh`. (Claude's call.)
- Store each activity's raw JSON in the DB alongside parsed columns, so
  future features don't require re-downloading.
- Record each run in a `sync_runs` table (start, end, status, counts, error
  message). The web app shows "last successful sync" and warns if older than
  36 hours.
- Exit non-zero on failure so systemd marks the run failed (visible in
  `journalctl` / `systemctl status`).

**Movement names (open risk):** sets reference `movementId` only. The builder
must find the endpoint that returns a movement's display name (likely under
`/v6/movements/...`) and store **only `id` + `name`** (plus muscle group if
present on the same response). If no such endpoint works, lifts display by ID
with a user-editable name on the lift page.

### 4. Data model (SQLite at `/var/lib/toneget/toneget.db`)

- `workouts` — id, begin_time, end_time, duration, workout_type,
  template_id, title, total_volume, total_reps, deleted_at (nullable), raw_json
- `sets` — id/rowid, workout_id, movement_id, begin_time, weight, rep_count,
  one_rep_max (Tonal's), plus a few useful metrics if present (ROM, power)
- `movements` — id, name, muscle_group (nullable), name_override (nullable),
  excluded_from_strength (bool, default false)
- `templates` — id, title, workout_type
- `strength_history` — date, overall, upper, lower, core
- `muscle_scores` — snapshot_date, muscle, region, score, updated_at
  (Tonal's per-muscle `updatedAt`: when that score last changed)
- `markers` — id, date, label, is_baseline (bool), starts_era (bool), note
- `sync_runs` — id, started_at, finished_at, status, workouts_added, error

Schema versioning via a simple `schema_version` table and ordered migration
functions.

### 5. Metrics

- **Estimated 1RM per set**: use Tonal's `oneRepMax` when present and > 0;
  otherwise Epley (`weight × (1 + reps/30)`), only for reps 1–12.
- **Which sets count** (Claude's call): only sets with weight > 0 and reps ≥ 1.
  Sets in non-standard modes (eccentric, chains, ISO/isokinetic, spotter-
  assisted, or similar; the builder identifies the mode fields from real
  data) are excluded from e1RM and plateau logic but still count toward
  volume. Each lift page has an **"exclude from strength tracking"** toggle
  (stored on `movements`) so the owner can drop bodyweight or accessory
  movements that produce meaningless e1RMs.
- **Per-lift trend**: best estimated 1RM per session; chart session points
  plus a rolling best line.
- **Plateau**: a lift is plateaued if it was trained at least 3 times in the
  last N weeks (default N=4, configurable) and none of those sessions beat
  its best estimated 1RM from before that window (measured from the active
  baseline) by at least **1%** (configurable). The threshold stops Tonal's
  estimate jitter from resetting the plateau clock. (Claude's call.) Shown as a list on the Overview page and a badge on lift pages.
- **Total work**: weekly and monthly sums of volume, reps, workout count,
  minutes.
- **Volume by workout type**: the same period sums split into groups —
  *Coach programs*, *Free lift*, *Custom*, *Other* — mapped from
  `workoutType` (exact mapping set once the real values are known).
- **Range change**: for KPI tiles, first and last value in the selected
  range, shown as `start → end (+x%)`. Always relative to the selected range
  (default: since baseline), never "since day 1" — that comparison is what
  the bad calibration data inflates.
- **Eras**: each `starts_era` marker begins an era that ends the day before
  the next one (last era ends today). Era summary: dates, workouts, volume,
  overall strength score at start and end. Data before the first era is
  shown as an unlabelled "before first era" band.
- **Frozen scores**: a muscle is *frozen* if its latest `updated_at` is
  more than 60 days old (configurable) while workouts continued in that
  time. A region (overall/upper/lower/core) is frozen if its value in
  `strength_history` hasn't changed for 60+ days. Shown as a callout with
  the frozen value and day count.
- **Imbalance note**: on the muscle ranking, the ratio of the
  highest to lowest muscle score (e.g. "Back is 2.0× Biceps").
- **Peak lifts**: per movement, the best load ever (and best e1RM) within the
  range; top 6 shown on the overview.
- Weights in lbs (Tonal's native unit).

### 6. Web app

Flask, server-rendered Jinja pages, charts via vendored Chart.js (no CDN —
works offline on the LAN). Served by `gunicorn` (2 workers), bound to
`0.0.0.0:<port>` on the Pi; firewall allows only the LAN subnet.

**Port is configurable; default 8081.** The Pi will host other web apps
(the owner already has one on 8080). The port lives in a non-secret config
file, `/etc/toneget/web.env` (`TONEGET_PORT=8081`), loaded by
`toneget-web.service`. Locally on Windows the dev server reads the same
`TONEGET_PORT` env var, default 8081.

Every page has a **date range control**: presets (Since baseline [default],
Last 4 weeks, 3 months, 6 months, 1 year, All time) and custom start/end.
The range is held in the URL query string so views are bookmarkable.

Pages:

```
Overview   — header: range dates, workouts, volume; big overall strength
             score with range change · KPI tiles (volume, workouts, sets,
             reps & hours, upper score, lower score — each "start → end
             (+x%)") · combined chart: strength score lines (overall/upper/
             lower/core, end-of-line value labels, frozen callouts) stacked
             above monthly volume bars by workout type, sharing one time
             axis, with era bands + marker lines · era cards · peak lifts
             grid · plateau list · last sync status
Lifts      — table of movements: sessions, best e1RM, change over range,
             plateau badge → Lift detail: e1RM chart, best-set table, history
Muscles    — strength score by region over time; ranked horizontal bars for
             every muscle (coloured by region, frozen flag, imbalance note);
             per-muscle trend where snapshots exist
Workouts   — sortable list → Workout detail: sets table
Markers    — add/edit/delete markers; tick "baseline" (range start) and/or
             "starts an era"
```

Markers appear as vertical annotation lines and eras as shaded, labelled
bands on all time-series charts. A **Show** control (Markers / Eras / Both,
default Both) sits next to the date range and is kept in the query string
(`overlay=markers|eras|both`). The "Since baseline" range uses the latest
marker with `is_baseline = true`; if none exists it means all time.

**Visual reference & style.** The owner supplied a reference image of
another person's Tonal dashboard (`g1yfbn6wdazh1.jpeg` in the owner's
working folder; deliberately **not committed** — it's someone else's
work, used only as a starting guide). Take from it: dark theme; dense KPI
tile row with big numbers and "start → end (+%)" sublines; one consistent
colour per series used everywhere (overall, upper, lower, core; one per
workout-type group); strength lines with value labels at line ends; stacked
volume bars directly under the score chart on the same time axis; shaded
era bands with labels across the top; small annotation callouts (peaks,
frozen scores); cards for eras and peak lifts; ranked horizontal bars for
muscles. Do not copy its text, branding or one-off content (DEXA panel,
hand-written "findings"). Dark is the default theme; a light theme is not
required for v1. Pages must still work at phone width.

The web app is **read-only toward Tonal**: it never calls the Tonal API and
never sees credentials (the web service does not load `credentials.env`).
Its only writes are markers and movement-name overrides.

### 7. Raspberry Pi deployment

Setup is **one script**, `deploy/install.sh`, run once with `sudo` after the
repo is cloned. It is **idempotent**: re-running it is also how the owner
applies updates. `docs/raspberry-pi-setup.md` covers the few steps that must
happen before the script exists on the Pi, then says "run the script".

**Manual steps (before the script; documented in the setup guide):**

1. Flash Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager; in its
   settings enable SSH, set hostname `toneget`, user and Wi-Fi.
2. Give the Pi a fixed address (DHCP reservation on the router); it is then
   reachable as `toneget.local`.
3. SSH in. Generate an SSH key (`ssh-keygen -t ed25519`) for the login user
   and add the public key to the owner's **private GitHub repo** as a
   **read-only deploy key**. (Development happens on the Windows PC first;
   the owner creates this private repo when the work is ready.)
4. `sudo apt install -y git`, then
   `sudo install -d -o $USER /opt/toneget` and
   `git clone git@github.com:<owner>/<repo>.git /opt/toneget`.
5. `sudo /opt/toneget/deploy/install.sh`

**What `install.sh` does (each step skipped if already done):**

1. Checks it's running as root on a Debian-based system, from `/opt/toneget`.
2. `apt-get update`; installs `python3-venv`, `python3-pip`, `sqlite3`, `ufw`.
3. Creates system user `toneget` (no login shell, no home needed).
4. Creates `/var/lib/toneget` (owner `toneget`, `0750`) for the database.
5. Creates/updates the venv at `/opt/toneget/.venv` and installs
   `requirements.txt` (including `gunicorn`). The code stays owned by the
   login user; `toneget` only needs read access.
6. **Credentials:** if `/etc/toneget/credentials.env` doesn't exist, prompts
   for Tonal email and password (password via `read -s`, never echoed, never
   in shell history or script arguments), writes the file with `umask 077`,
   then sets `root:toneget` `0640`. If it exists, leaves it alone. A flag
   `--reset-credentials` re-prompts.
6b. **Port:** `--port N` sets the web port (default 8081). The chosen port
   is saved to `/etc/toneget/web.env`, so later re-runs keep it unless
   `--port` is passed again. Before applying, the script checks whether
   another process is already listening on that port (`ss -ltnp`). If one
   is (and it isn't `toneget-web`), the script stops with a message naming
   the process and suggesting `--port`.
7. Installs the systemd units from `deploy/` into `/etc/systemd/system/`,
   `daemon-reload`:
   - `toneget-sync.service` (`Type=oneshot`, `User=toneget`,
     `EnvironmentFile=/etc/toneget/credentials.env`, hardening:
     `NoNewPrivileges`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/toneget`,
     `ProtectHome`, `PrivateTmp`)
   - `toneget-sync.timer` (daily at 05:00, `RandomizedDelaySec=30m`,
     `Persistent=true` so a missed run happens after power-on)
   - `toneget-web.service` (gunicorn on `0.0.0.0:${TONEGET_PORT}`,
     `User=toneget`, `Restart=on-failure`, same hardening,
     `EnvironmentFile=/etc/toneget/web.env` only — **never**
     `credentials.env`)
8. **Firewall:** detects the LAN subnet from the default-route interface,
   shows it and asks to confirm. Then allows SSH (22) and the ToneGet port
   from that subnet only. SSH is allowed **before** enabling so the session
   isn't cut off. If the port changed since the last run, the old ToneGet
   rule is removed. `--no-firewall` skips this step.
   **Other apps on the Pi:** if `ufw` is *not* already active, turning it on
   would block the owner's other web apps (e.g. the one on 8080). So before
   enabling, the script lists the other ports currently listening, warns
   that they'll be blocked, and offers to allow each from the LAN subnet
   too. If `ufw` is already active, the script only adds/removes its own
   rule and doesn't touch anything else.
9. Enables and (re)starts `toneget-web` and the timer.
10. On first install, runs the first sync in the foreground
    (`systemctl start toneget-sync`) and shows the tail of its journal so
    the owner sees success or the error right away. The first run can take
    a few minutes (all name lookups).
11. Prints a summary: URL (`http://toneget.local:<port>`), next scheduled
    sync time, and the commands to check logs
    (`journalctl -u toneget-sync`, `systemctl status toneget-web`).

**Updating:** `cd /opt/toneget && git pull && sudo deploy/install.sh`.
DB migrations run automatically when sync or the web app start.

**Script quality bar:** `bash` with `set -euo pipefail`, clear step-by-step
output, `shellcheck`-clean, never prints or logs credentials.

**Backups:** **deferred by the owner; out of scope for v1.** The setup guide
includes a short warning that SD cards fail and that per-muscle snapshot
history can't be re-downloaded from Tonal, plus a one-line manual command
(`sqlite3 /var/lib/toneget/toneget.db ".backup <dest>"`).

### 8. Testing

- `pytest` unit tests for `metrics.py` (1RM, weekly aggregates, plateau rule,
  baseline range resolution) and `db.py` upserts/migrations, using fixture
  data (synthetic, not the owner's real export).
- Sync tested against recorded/mocked API responses; no live API in tests.
- Existing interactive export checked manually to confirm unchanged behavior.

## Owner decisions (from conversation)

- Approach A (custom Python web app).
- LAN-only; remote access via the owner's own VPN.
- Views: specific lifts, muscle groups and total work, all with date ranges.
- Must handle the bad early calibration data without deleting it (solved via
  baseline markers — proposed by Claude and not yet objected to).
- Visual direction from the owner's reference image; adopt eras, stacked
  volume by workout type, frozen scores, muscle ranking, peak lifts, range
  KPI tiles. Markers and eras both supported, viewable either way.
- Reference image is not committed.
- Upstream repo is public but not the owner's. Develop on the Windows PC
  first; the owner will create a private repo later and the Pi pulls from it.
- Backups deferred.

## Left to the builder (Claude's calls, open to correction)

- Flask + Jinja + vendored Chart.js; gunicorn.
- Port configurable via `TONEGET_PORT` / `install.sh --port`; default 8081
  (owner's requirement — other apps share the Pi).
- Firewall setup protects the owner's other apps' ports when first enabling
  `ufw`.
- SQLite location and schema details above.
- No login on the web app (LAN-only).
- Credentials as email/password in a systemd `EnvironmentFile`.
- Daily at 05:00 with random delay.
- Plateau default: 4 weeks, ≥3 sessions, ≥1% improvement to count as progress.
- Soft-delete for deleted activities; weekly full refetch.
- Strength tracking limited to standard-mode working sets, with a
  per-movement exclude toggle.
- Pi pulls from the private repo using a read-only deploy key.
- One idempotent `deploy/install.sh` (owner asked for a setup script) that
  also handles updates; prompts for credentials itself; auto-detects LAN
  subnet for the firewall with confirmation.
- Epley fallback for e1RM.
- Movement-name endpoint discovery.
- Exact chart styling and layout.
