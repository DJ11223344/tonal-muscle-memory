# Font, Insight Cards & Headline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Space Grotesk display font, a reference-style headline, and an 8-card KPI row (2 "right now" + Sets + Reps & time + 4 insights).

**Architecture:** Pure insight functions in `toneget/metrics.py` (no I/O); `overview()` in `toneget/web/app.py` feeds them; `overview.html` renders; `app.css` styles.

**Tech Stack:** Flask/Jinja, pytest, plain CSS, vendored woff2.

**Spec:** `docs/superpowers/specs/2026-11-19-visual-refresh-design.md` (section "Round 2")

## Global Constraints

- No runtime CDN; font file vendored under `toneget/web/static/vendor/fonts/` with OFL licence text.
- Excluded lifts never count toward any insight.
- Insight lists: headline + up to 2 runners-up (top 3).
- "Right now" cards (This month, Daily average) and Recent PRs ignore the selected range; they use `g.today`.

## Review Focus

- Empty range / no strength sets: every insight card shows "–" and a reason, no exception. Test in Task 2.
- A lift's first-ever session is not a PR (nothing to beat). Test in Task 1.
- Lifts with a single session in range don't appear in gainer/slipping. Test in Task 1.
- Fewer than 2 muscles → no weakest link. Test in Task 1.
- Span label singular/plural and unit boundaries (29 vs 30 days, 364 vs 365). Test in Task 1.

---

### Task 1: Pure insight functions

**Files:** Modify `toneget/metrics.py`; Test `tests/test_metrics.py`

**Interfaces — Produces:**
- `span_label(first: date, end: date) -> str` — days=(end-first).days+1; ≥365 → `f"{days/365.25:.1f} Years"` ("1.0"→"1 Year"); ≥30 → `round(days/30.44)` Months; else Days. Singular when 1.
- `lift_gains(bests: dict[str, list[tuple[date, float]]]) -> list[tuple[str, float]]` — ≥2 sessions, pct=(last-first)/first*100, positive only, desc, top 3.
- `lift_slips(bests) -> list[tuple[str, float]]` — ≥2 sessions, latest < max: pct below=(max-latest)/max*100, desc, top 3.
- `recent_prs(bests, today: date, days: int = 30) -> list[tuple[str, date, float]]` — sessions with day > today-days whose value beats every earlier session of that lift (needs ≥1 earlier); newest first (all of them; caller counts and slices).
- `weakest_muscles(scores: dict[str, float]) -> list[tuple[str, float, float]]` — (name, score, pct of max), ≥2 muscles, ascending, top 3.
- `month_volumes(workouts: Iterable[WorkoutRecord], today: date) -> tuple[float, float]` — (this month to date, previous calendar month).
- `daily_minutes(workouts, today: date, days: int = 30) -> tuple[float, float | None]` — (total minutes in (today-days, today] / days, mean session minutes or None).

- [ ] Write tests for each (incl. Review Focus cases), run → FAIL (ImportError).
- [ ] Implement; run `pytest tests/test_metrics.py -q` → PASS. Commit `feat: training insight metrics`.

### Task 2: Overview wiring, headline, cards

**Files:** Modify `toneget/web/app.py` (`overview`), `toneget/web/templates/overview.html`, `toneget/web/app.py` (add `hm` filter: 65→"1h 05m", 21→"21m"); Test `tests/test_web_overview.py`

- [ ] Tests: headline `on Tonal:` with `N Workouts`; no "Eras" text when none; cards labelled "This month", "Daily average", "Biggest gainer", "Recent PRs", "Slipping", "Weakest link"; old "Upper body score"/"Lower body score" KPI labels gone; empty-range page still 200 with "–". Update `"2 workouts"` assertion to `"2 Workouts"`. Run → FAIL.
- [ ] Implement: all-history sets (excluding excluded) → `session_bests` for PRs; range bests → gains/slips; muscle scores from `latest_muscle_scores` (Tonal) or `scores.muscles[*][-1].value` (Mine); eras overlapping `[first workout in range, rng.end]` counted. Cards link to `/lifts/<id>` or `/muscles`. KPI classes `kpi-win`, `kpi-warn`, `kpi-bad` for colour.
- [ ] Run `pytest -q` → all pass. Commit `feat: insight cards and reference-style headline`.

### Task 3: Font + card styling

**Files:** Create `toneget/web/static/vendor/fonts/space-grotesk-latin-wght-normal.woff2`, `toneget/web/static/vendor/fonts/OFL.txt`; Modify `app.css`

- [ ] Download from `cdn.jsdelivr.net/npm/@fontsource-variable/space-grotesk@5.1.0/files/space-grotesk-latin-wght-normal.woff2` (user-approved) + licence; verify it is a woff2 (`wOF2` magic).
- [ ] `@font-face` (weight 300 700, `font-display: swap`); `--display` token; apply to h1–h3, brand, nav, eyebrow, kpi-label/value, score-big, peak-val, pill.
- [ ] `.kpis` → `repeat(4, 1fr)` ≥900px, 2 columns below; insight colours; sub-line runner-ups muted.
- [ ] `pytest -q` → pass; browser check desktop + 390px; commit `feat: Space Grotesk display font and insight card styling`.
