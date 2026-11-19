# My Strength Score Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an owner-defined strength score, built from anchor lifts and per-muscle modifiers and calculated from sets, with a `Tonal | Mine` toggle on Overview and Muscles.

**Architecture:** The score is calculated in pure functions in `toneget/metrics.py` (no I/O). `toneget/queries.py` loads sets, preferences and eligible anchors, then calls those functions. `toneget/db.py` adds a `score_prefs` table (migration 3). `toneget/web/app.py` reads a `score` query parameter, which is carried like `overlay`. In Mine mode it swaps the region and muscle data, and the existing charts and templates render it. Nothing calculated is stored.

**Tech Stack:** Python 3, Flask + Jinja, SQLite, pytest, the existing `static/charts.js`.

**Spec:** `docs/superpowers/specs/2026-11-18-my-strength-score-design.md`

## Global Constraints

- Only sets that pass `metrics.counts_for_strength` are used. Per-set value is `metrics.set_e1rm`. Deleted workouts and anything before the data start are excluded (`queries.load_sets` already does this).
- Window: the best e1RM in the 28 days ending on day *d* (*d* − 27 … *d*).
- Carry forward with no cutoff, marked `stale`. Before an anchor's first session, the first session's value is used back to the series start, marked `estimated`.
- Muscle = mean of anchors that have data × modifier. Region = mean of its muscles. Overall = mean of the regions that have data.
- Regions: Upper = Back, Chest, Shoulders, Biceps, Triceps; Lower = Quads, Glutes, Hamstrings, Calves; Core = Abs, Obliques. Other muscle groups are shown but belong to no region.
- Modifier: default 1.00, allowed range 0.10 to 5.00, two decimals.
- Default anchor: the most sessions over all data. Ties go to the higher best e1RM, then the lower-cased name. One anchor covers the whole history.
- Eligible anchors: the movement's `muscle_group` equals the muscle, it isn't `excluded_from_strength`, and it has at least one counting set.
- Toggle: query param `score`, values `tonal` (default) and `mine`. Anything else falls back to `tonal`.
- Tonal mode output must be byte-for-byte unchanged apart from the new toggle control.

## Review Focus

1. **A form post with a forged or out-of-range value** (an anchor from another muscle, modifier `abc` or `9`, an unknown muscle) should get a 4xx and write nothing. Tested in Task 5.
2. **`?score=<script>` or another junk value** should give Tonal mode with no reflected value. Tested in Task 3.
3. **A saved anchor that has since been excluded from strength** should fall back to the default and show a note, not crash or keep using it. Tested in Task 2.
4. **Mine mode with no counting sets at all** (fresh DB, or only warm-up sets) should show an empty state, not crash. Tested in Tasks 3 and 4.
5. **A muscle group not in the region table** (e.g. `Forearms`) should be listed on Muscles but not affect any region or Overall. Tested in Tasks 1 and 4.

---

### Task 1: Score calculation (pure)

**Files:**
- Modify: `toneget/metrics.py` (new section at the end, "My strength score")
- Test: `tests/test_myscore.py` (new)

**Interfaces:**
- Consumes: `SetRecord`, `session_bests`, `counts_for_strength`, `set_e1rm` (already in `metrics.py`).
- Produces:
  ```python
  SCORE_WINDOW_DAYS = 28
  MODIFIER_MIN, MODIFIER_MAX = 0.10, 5.00
  MUSCLE_REGIONS: dict[str, str]  # "Back" -> "upper", ... (table in Global Constraints)

  @dataclass(frozen=True)
  class ScorePoint:
      day: date
      value: float
      stale: bool = False
      estimated: bool = False

  @dataclass(frozen=True)
  class MuscleConfig:
      muscle: str
      anchors: tuple[str, ...]   # 0–2 movement ids
      modifier: float = 1.0

  @dataclass(frozen=True)
  class MyScores:
      muscles: dict[str, list[ScorePoint]]   # only muscles with data
      regions: dict[str, list[ScorePoint]]   # keys among "upper","lower","core","overall"; only with data

  def rank_candidates(sessions: dict[str, list[tuple[date, float]]], names: dict[str, str]) -> list[str]
  def anchor_series(sessions: list[tuple[date, float]], start: date, end: date,
                    window_days: int = SCORE_WINDOW_DAYS) -> list[ScorePoint]
  def muscle_series(per_anchor: list[list[ScorePoint]], modifier: float) -> list[ScorePoint]
  def mean_series(series: list[list[ScorePoint]]) -> list[ScorePoint]
  def my_scores(sets: Iterable[SetRecord], configs: list[MuscleConfig], start: date, end: date) -> MyScores
  def points(series: list[ScorePoint], rng: DateRange) -> list[tuple[date, float]]
  ```

- [ ] **Step 1: Write the failing tests** in `tests/test_myscore.py`. Use `d = lambda day: date(2026, 3, day)`.

```python
def test_anchor_series_window_carry_and_backfill():
    apr = lambda day: date(2026, 4, day)
    s = m.anchor_series([(d(5), 100.0), (d(10), 90.0)], start=d(1), end=apr(10))
    by = {p.day: p for p in s}
    assert len(s) == 41                                     # one point per day, start..end
    assert by[d(1)] == m.ScorePoint(d(1), 100.0, estimated=True)   # back-filled from first session
    assert by[d(4)].estimated and by[d(4)].value == 100.0
    assert by[d(5)] == m.ScorePoint(d(5), 100.0)
    assert by[d(12)].value == 100.0                         # best in window; 90 doesn't lower it
    assert by[apr(1)] == m.ScorePoint(apr(1), 100.0)        # 1 Apr window = 5 Mar..1 Apr
    assert by[apr(2)] == m.ScorePoint(apr(2), 90.0)         # 5 Mar left the window → score falls
    assert by[apr(6)] == m.ScorePoint(apr(6), 90.0)         # last day 10 Mar is in the window
    assert by[apr(7)] == m.ScorePoint(apr(7), 90.0, stale=True)

def test_anchor_series_stale_after_window():
    s = m.anchor_series([(d(1), 100.0)], start=d(1), end=d(31))
    by = {p.day: p for p in s}
    assert not by[d(28)].stale and by[d(29)] == m.ScorePoint(d(29), 100.0, stale=True)
    assert by[d(31)].stale and by[d(31)].value == 100.0     # no cutoff

def test_anchor_series_no_data_is_empty():
    assert m.anchor_series([], d(1), d(31)) == []
    assert m.anchor_series([(d(20), 50.0)], d(1), d(10)) == []   # first session after end

def test_muscle_series_mean_times_modifier_and_flags():
    a = [m.ScorePoint(d(1), 100.0), m.ScorePoint(d(2), 100.0, stale=True)]
    b = [m.ScorePoint(d(1), 60.0, estimated=True), m.ScorePoint(d(2), 80.0)]
    assert m.muscle_series([a, b], 0.5) == [m.ScorePoint(d(1), 40.0, estimated=True),
                                            m.ScorePoint(d(2), 45.0, stale=True)]
    assert m.muscle_series([a, []], 1.0) == a               # anchor with no data is ignored
    assert m.muscle_series([[], []], 1.0) == []

def test_rank_candidates_sessions_then_best_then_name():
    sessions = {"x": [(d(1), 50.0), (d(2), 50.0)], "y": [(d(1), 90.0)],
                "z": [(d(1), 90.0)], "w": [(d(3), 10.0), (d(4), 10.0)]}
    names = {"x": "Row", "y": "b Pull", "z": "A Pull", "w": "Apple"}
    assert m.rank_candidates(sessions, names) == ["x", "w", "z", "y"]
    # x and w tie on 2 sessions → higher best (x 50 > w 10); z/y tie on count and best → name, case-insensitive

def test_my_scores_regions_overall_and_unknown_muscle():
    sets = [SetRecord("w1", "bench", d(1), 100, 5, 120.0, "standard"),
            SetRecord("w1", "row", d(1), 100, 5, 80.0, "standard"),
            SetRecord("w1", "squat", d(1), 100, 5, 200.0, "standard"),
            SetRecord("w1", "grip", d(1), 100, 5, 999.0, "standard"),
            SetRecord("w1", "bench", d(1), 200, 5, 500.0, "warmup")]      # not counting
    cfg = [m.MuscleConfig("Chest", ("bench",)), m.MuscleConfig("Back", ("row",), 2.0),
           m.MuscleConfig("Quads", ("squat",)), m.MuscleConfig("Forearms", ("grip",)),
           m.MuscleConfig("Abs", ())]
    out = m.my_scores(sets, cfg, d(1), d(3))
    assert set(out.muscles) == {"Chest", "Back", "Quads", "Forearms"}
    assert out.muscles["Chest"][0].value == 120.0
    assert out.regions["upper"][0].value == 140.0          # mean(120, 80×2)
    assert out.regions["lower"][0].value == 200.0
    assert "core" not in out.regions                       # no data → left out
    assert out.regions["overall"][0].value == 170.0        # mean(upper, lower); Forearms ignored
    assert len(out.regions["overall"]) == 3

def test_my_scores_no_sets():
    assert m.my_scores([], [m.MuscleConfig("Chest", ("bench",))], d(1), d(3)) == m.MyScores({}, {})

def test_points_slices_to_range():
    s = [m.ScorePoint(d(i), float(i)) for i in range(1, 6)]
    assert m.points(s, m.DateRange(d(2), d(4))) == [(d(2), 2.0), (d(3), 3.0), (d(4), 4.0)]
    assert m.points(s, m.DateRange(None, d(1))) == [(d(1), 1.0)]
```

(Import `from datetime import date, timedelta`, `from toneget import metrics as m`, `from toneget.metrics import SetRecord`.)

- [ ] **Step 2: Run** `pytest tests/test_myscore.py -v`. Expected: FAIL (`AttributeError: module 'toneget.metrics' has no attribute ...`).

- [ ] **Step 3: Implement the interfaces above in `toneget/metrics.py`.**
  - `anchor_series`: for each day from `start` to `end`, use the max value of sessions in `[d − (window_days − 1), d]`. If there is none, use the previous day's value with `stale=True` when a session exists before *d*. Otherwise (before the first session), use the max on the first session day with `estimated=True`. Return `[]` if no session falls on or before `end`.
  - `muscle_series`: drop empty anchor series, zip the rest by day (they cover the same days), take the mean × modifier, and OR the flags.
  - `mean_series`: per day, the mean over the series that have that day, with flags OR'd. It is used for both regions and overall.
  - `my_scores`: build the per-movement session list with `session_bests(sets)` (it already skips non-counting sets), then the muscles, then regions from `MUSCLE_REGIONS`, then `overall` = `mean_series` of the regions present.
  - `points`: `[(p.day, p.value) for p in series if rng.contains(p.day)]`.

- [ ] **Step 4: Run** `pytest tests/test_myscore.py tests/test_metrics.py -v`. Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add toneget/metrics.py tests/test_myscore.py docs/superpowers/specs/2026-11-18-my-strength-score-design.md docs/superpowers/plans/2026-11-19-my-strength-score.md
git commit -m "feat: my strength score calculation"
```

---

### Task 2: Preferences storage and loading

**Files:**
- Modify: `toneget/db.py` (append migration 3 after `_m2_settings`; new "Score preferences" section)
- Modify: `toneget/queries.py` (new "My strength score" section)
- Test: `tests/test_queries.py`, `tests/test_db.py`

**Interfaces:**
- Consumes: Task 1's `MuscleConfig`, `MyScores`, `MUSCLE_REGIONS`, `rank_candidates`, `my_scores`, `session_bests`.
- Produces:
  ```python
  # db.py
  def save_score_prefs(conn, muscle: str, anchor1: str, anchor2: str | None, modifier: float) -> None  # commits
  # queries.py
  @dataclass(frozen=True)
  class MuscleSetting:
      muscle: str
      region: str | None                     # MUSCLE_REGIONS.get(muscle)
      anchors: tuple[str, ...]               # effective anchors (saved if eligible, else default)
      modifier: float
      is_default: bool                       # True when no saved anchor1 is in effect
      note: str | None                       # set when a saved anchor was ineligible
      options: list[tuple[str, str, int]]    # (movement_id, name, sessions) in rank_candidates order
  def score_settings(conn) -> list[MuscleSetting]            # sorted by region (upper, lower, core, None) then muscle
  def load_my_scores(conn, today: date) -> tuple[MyScores, list[MuscleSetting]]
  ```

- [ ] **Step 1: Write the failing tests.** Helper in `tests/test_queries.py`: `tag(conn)` calls `db.upsert_movement(conn, "m-bench", None, "Chest")`, `("m-row", None, "Back")`, `("m-squat", None, "Quads")` inside `with conn:`. In the shared fixture, only `m-bench` has a counting set: 1 Mar 2026, e1RM 145. Tests:
  - `test_migration_3_creates_score_prefs`: after `db.connect`, the `score_prefs` columns are `muscle, anchor1, anchor2, modifier`.
  - `test_score_settings_defaults(seeded)`: after `tag`, the only setting is `Chest`, with `anchors == ("m-bench",)`, `modifier == 1.0`, `is_default`, `note is None`, `options == [("m-bench", "Bench Press", 1)]`. Back and Quads are absent because they have no counting sets.
  - `test_saved_prefs_used(seeded)`: `save_score_prefs(conn, "Chest", "m-bench", None, 0.8)`, then the setting has `modifier == 0.8` and `not is_default`.
  - `test_saved_anchor_now_excluded_falls_back(seeded)`: add a second Chest movement `m-fly` with a counting set (insert a workout via `db.upsert_workout` dated `2026-03-10T15:00:00Z` with a set of avgWeight 50, repCount 10, oneRepMax 60). Save `m-fly` as anchor1. Then `db.set_movement_prefs(conn, "m-fly", None, True)`. The setting's `anchors == ("m-bench",)`, `is_default`, and the `note` contains `"no longer"`. Its options exclude `m-fly`.
  - `test_load_my_scores(seeded)`: after `tag`, `scores, _ = load_my_scores(conn, date(2026, 3, 31))`. Check `scores.muscles["Chest"][0].day == date(2026, 3, 1)` (the series starts at the first counting day when there is no data start); the value on 31 Mar is `145.0` and `stale`; `scores.regions["overall"][-1].value == 145.0`.
  - `test_load_my_scores_starts_at_data_start(seeded)`: `db.set_data_start(conn, date(2026, 2, 20))`, then the first Chest point is `date(2026, 2, 20)` with `estimated`.

- [ ] **Step 2: Run** `pytest tests/test_queries.py tests/test_db.py -v`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**
  - Migration 3: `CREATE TABLE score_prefs (muscle TEXT PRIMARY KEY, anchor1 TEXT, anchor2 TEXT, modifier REAL NOT NULL DEFAULT 1.0)`.
  - `save_score_prefs` upserts.
  - `score_settings` loads sets with `load_sets(conn, DateRange(None, date.max, "all"))`, groups `session_bests` by `movements.muscle_group` (non-null, not excluded), and ranks each muscle with `rank_candidates`. A saved anchor not in that muscle's options is dropped. If anchor1 is dropped, use the default and set `note = f"{name} is no longer eligible, so the default is used"`.
  - `load_my_scores` uses series `start = db.data_start(conn)` or the first counting-set day, `end = today`. With no counting sets, it returns `(MyScores({}, {}), settings)`.

- [ ] **Step 4: Run** `pytest -q`. Expected: all PASS.

- [ ] **Step 5: Commit** with `git commit -m "feat: score_prefs table and my-score loading"`.

---

### Task 3: Toggle and Overview in Mine mode

**Files:**
- Modify: `toneget/web/app.py` (`SCORES` constant, `score_for_request`, `_request_context`, `keep_params`, `_inject`, `overview`)
- Modify: `toneget/web/templates/_range.html`, `toneget/web/templates/overview.html`, `toneget/web/static/charts.js` (autosubmit on radio change), `toneget/web/static/*.css` (segmented control style)
- Test: `tests/test_web_myscore.py` (new)

**Interfaces:**
- Consumes: `queries.load_my_scores`, `metrics.points`.
- Produces: `g.score` (`"tonal"|"mine"`), the template variable `score`, and the template flag `show_score_toggle` (passed by the Overview and Muscles routes only). `link()` keeps `score=mine`, and `keep_params(rng, overlay, score)` gains a third parameter.

- [ ] **Step 1: Write the failing tests** in `tests/test_web_myscore.py`. Use `TODAY = date(2026, 3, 31)`. The fixture `mine(seeded)` applies Task 2's `tag`.
  - `test_toggle_only_on_overview_and_muscles`: `name="score"` appears in the HTML of `/` and `/muscles`, but not in `/lifts` or `/workouts`.
  - `test_overview_mine_score_card(mine, make_client)`: `/?range=all&score=mine` contains `My overall score`, and `chart_json(html, "strength")` has an Overall dataset whose last y is `145.0` and `callouts == []`.
  - `test_overview_tonal_unchanged(seeded, make_client)`: `/?range=all` contains `Overall strength score` and no `My overall score`.
  - `test_score_param_junk_is_tonal(seeded, make_client)`: `/?score=<script>` returns 200, has no `<script>` reflected in links, and shows `Overall strength score`.
  - `test_nav_keeps_score(mine, make_client)`: the HTML of `/?range=3m&score=mine` contains `href="/muscles?range=3m&amp;score=mine"`.
  - `test_overview_mine_no_sets(make_client, db_file)`: on an empty DB, `/?score=mine` returns 200 and shows the existing empty state.

- [ ] **Step 2: Run** `pytest tests/test_web_myscore.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement.**
  - `score` is read like `overlay` and added to `keep_params` only when it's `"mine"`. It's excluded from `extra_params`.
  - The toggle is a `<fieldset class="seg">` with two radio inputs (`Tonal`, `Mine`) inside the `_range.html` form, rendered only when `show_score_toggle`. `charts.js` submits the form on radio `change`.
  - In `overview()`, when `g.score == "mine"`, call `load_my_scores` once. Then `hist = {k: m.points(s, g.rng) ...}`, `full_hist = {k: m.points(s, everything) ...}` for each of `overall/upper/lower/core` (missing keys give `[]`), and `frozen = []`. The KPIs, era cards and strength chart use these unchanged. Round values to 1 decimal in the chart payload.
  - The score card eyebrow is `My overall score` in Mine mode.

- [ ] **Step 4: Run** `pytest -q`. Expected: all PASS.

- [ ] **Step 5: Commit** with `git commit -m "feat: Tonal/Mine toggle and Overview in Mine mode"`.

---

### Task 4: Muscles page in Mine mode

**Files:**
- Modify: `toneget/web/app.py` (`muscles`), `toneget/web/templates/muscles.html`
- Test: `tests/test_web_myscore.py`

**Interfaces:**
- Consumes: `load_my_scores`, `MuscleSetting`, `metrics.points`, `metrics.range_change`, `metrics.imbalance`, `chartdata.strength_chart`, `chartdata.line_chart`.
- Produces: in Mine mode, each `ranked` row has the keys `name, score, region, key, pct (bar width), change (RangeChange|None), anchors (str, names joined " + "), modifier (float), stale (bool)`, and `frozen` is always None.

- [ ] **Step 1: Write the failing tests.**
  - `test_muscles_mine_ranked(mine, make_client)`: `/muscles?range=all&score=mine` contains `Bench Press`, `145`, and `stale`, and does not contain `Frozen since` or `hasn't updated that score`.
  - `test_muscles_mine_region_chart(mine, make_client)`: the `regions` chart's Upper dataset ends at `145.0`, and the Lower dataset is empty.
  - `test_muscles_mine_unknown_muscle_listed_not_in_regions`: tag `m-bench` as `Forearms`. Then `Forearms` is listed, and the `regions` chart's Overall dataset is empty.
  - `test_muscles_mine_trend_estimated_dashed`: `db.set_data_start(conn, date(2026, 2, 20))`. The Chest trend chart has a dataset with `dash: true` (estimated, 20 Feb–1 Mar) and a solid one (1 Mar on), sharing the 1 Mar point.
  - `test_muscles_mine_empty(make_client)`: on an empty DB, `/muscles?score=mine` returns 200 with the copy `My score needs strength sets`.

- [ ] **Step 2: Run.** Expected: FAIL.

- [ ] **Step 3: Implement.** In Mine mode:
  - The region chart comes from `my_scores.regions`, with `frozen=[]`.
  - `ranked` is built from each muscle's last point in range. Rows are sorted by score descending, and the bar `pct` is relative to the top score.
  - `imbalance` uses those latest scores.
  - `trends` is one chart per muscle. Each splits into an estimated dataset (`dash: True`, label `"<muscle> (estimated)"`) and a measured dataset that start/end on the boundary day.
  - The template hides the frozen footnote and the snapshot note. It shows `change|change`, the anchors, `×modifier` when it isn't 1.0, and a `badge` "stale".

- [ ] **Step 4: Run** `pytest -q`. Expected: all PASS.

- [ ] **Step 5: Commit** with `git commit -m "feat: Muscles page in Mine mode"`.

---

### Task 5: "My score" settings card

**Files:**
- Modify: `toneget/web/app.py` (route `POST /settings/my-score`, `muscles` passes `settings`), `toneget/web/templates/muscles.html`, `README.md` (one paragraph under the dashboard section describing the toggle and the settings card)
- Test: `tests/test_web_myscore.py`

**Interfaces:**
- Consumes: `queries.score_settings`, `db.save_score_prefs`, `MODIFIER_MIN/MAX`.
- Produces: `POST /settings/my-score` with form fields `muscle`, `anchor1`, `anchor2` (`""` = none), `modifier`. It redirects to `link("/muscles")`.

- [ ] **Step 1: Write the failing tests.**
  - `test_settings_card_only_in_mine`: `/muscles?score=mine` contains `action="/settings/my-score`. `/muscles` (Tonal) does not.
  - `test_settings_card_marks_default`: the Chest row shows `(default)` and `value="1.00"`.
  - `test_save_prefs_applies(mine, make_client)`: post `muscle=Chest, anchor1=m-bench, anchor2="", modifier=0.8` to `/settings/my-score?range=all&score=mine`. The response is a 302 whose Location contains `score=mine`. Then `/muscles?range=all&score=mine` contains `116` and `×0.8`, and no longer shows `(default)`.
  - `test_save_prefs_rejects_bad_input` (parametrised): `modifier=abc`, `modifier=9`, `modifier=0.05`, `anchor1=m-row` (wrong muscle), `muscle=Nope`, `anchor2=m-row`. Each returns 400 (404 for an unknown muscle), and the `score_prefs` row count stays 0.
  - `test_save_prefs_anchor2_same_as_anchor1_is_none`: post `anchor2=m-bench`. The stored `anchor2 is None`.
  - `test_save_prefs_cross_origin_refused`: an `Origin: http://evil.example` header gives 403 (the existing guard; this confirms it covers the new route).

- [ ] **Step 2: Run.** Expected: FAIL.

- [ ] **Step 3: Implement** the route following `lift_prefs`.
  - Validate the muscle against `score_settings(conn)` (404), the anchors against that setting's option ids (400), and the modifier as a float, rounded to 2 places, within `[MODIFIER_MIN, MODIFIER_MAX]` (400).
  - The card has one `<form method="post" action="{{ link('/settings/my-score') }}">` per muscle: an anchor `<select>` (options `name (n sessions)`; the effective one selected; `(default)` after the muscle name when `is_default`), a second-anchor `<select>` with a leading `—` option, and `<input type="number" name="modifier" min="0.10" max="5.00" step="0.01" value="{{ '%.2f'|format(s.modifier) }}">`, plus Save. `s.note` is shown as `.muted`.

- [ ] **Step 4: Run** `pytest -q`. Expected: all PASS. Then run the app on the real DB (`python -m toneget.web` or the project's run command) and check Overview and Muscles in both modes.

- [ ] **Step 5: Commit** with `git commit -m "feat: My score settings card"`.
