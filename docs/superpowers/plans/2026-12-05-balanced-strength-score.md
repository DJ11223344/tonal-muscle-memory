# Balanced Strength Score Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the modifier/anchor "Mine" score with a fixed-test-lift score where 100 means untrained at the owner's bodyweight, plus a Muscles balance view.

**Architecture:** Pure calculation stays in `toneget/metrics.py`: one test lift per muscle, `score = e1RM / reference × 100`, reference = bodyweight × `tonal_ratio` (or an override). `queries.py` resolves test-lift names to movement ids and loads bodyweight. Migration 4 replaces `score_prefs` with `score_ref_overrides`; bodyweight lives in the existing `settings` key/value table. Overview/Muscles keep the `Tonal | Mine` toggle; Mine mode UI and settings change.

**Tech Stack:** Python 3, Flask + Jinja, SQLite, pytest, design-system components (Badge, RankBar patterns already in templates), existing Chart.js wiring.

**Spec:** `docs/superpowers/specs/2026-12-05-balanced-strength-score-design.md`

## Global Constraints

- Only sets that pass `metrics.counts_for_strength`; per-set value is `metrics.set_e1rm`. Deleted workouts and pre–data-start excluded via `queries.load_sets`.
- Window: best e1RM in the 28 days ending on day *d*; stale carry-forward and estimated back-fill unchanged (`anchor_series`).
- Score = `(best e1RM ÷ reference) × 100`. No maximum. 100 = untrained at bodyweight.
- `reference = bodyweight_lbs × tonal_ratio`, unless a `score_ref_overrides` row exists (absolute lbs in Tonal `avgWeight` units).
- Test lifts and `tonal_ratio` values are the table in the spec (Obliques 0.250 Novice exception; Hamstrings = Neutral Grip Deadlift 0.558).
- Resolve test lifts by exact `movements.name`; no hard-coded UUIDs.
- Regions: Upper = Back, Chest, Shoulders, Biceps, Triceps; Lower = Quads, Glutes, Hamstrings (Calves out of Mine regions); Core = Abs, Obliques.
- Bodyweight required for Mine scores: 50–500 lbs, stored as `settings.bodyweight_lbs`. If unset, show Notice; compute nothing.
- Balance: each muscle's % vs median of muscles that have a score; lagging badge if more than 15% below median.
- Toggle: `score=tonal|mine`, default `tonal`. Tonal mode unchanged apart from shared chrome.
- UI: design-system tokens/components only; no new CSS under `toneget/web/static/`. Copy: sentence case, true minus `−`, en dash `–`, no emoji.
- Calculated scores are not stored.

## File map

| File | Role |
| --- | --- |
| `toneget/metrics.py` | `TEST_LIFTS`, `TONAL_RATIOS`, `MuscleConfig.reference`, scale in `muscle_series` / `my_scores`, `balance_vs_median` |
| `toneget/db.py` | Migration 4; bodyweight get/set; override save/clear |
| `toneget/queries.py` | Resolve lifts, build configs, reshape `MuscleSetting` |
| `toneget/web/app.py` | Mine muscles view + balance; bodyweight/override POST routes |
| `toneget/web/templates/muscles.html` | Balance lines, lagging badge, new settings card |
| `tests/test_myscore.py` | Pure score + balance tests |
| `tests/test_db.py` | Migration + prefs helpers |
| `tests/test_queries.py` | Load path with bodyweight / overrides / missing lifts |
| `tests/test_web_myscore.py` | Web POST validation + Mine empty/bodyweight states |

## Review Focus

1. **Mine mode with no bodyweight** shows a Notice and no fabricated scores — not a crash. Tested in Tasks 3 and 4.
2. **Override with empty note or non-positive reference** returns 4xx and writes nothing. Tested in Task 4.
3. **Bodyweight out of 50–500 or non-numeric** returns 4xx and writes nothing. Tested in Task 4.
4. **Test lift missing or excluded** leaves that muscle out of regions/Overall/median and lists it as `–`, with a settings note — no crash. Tested in Task 3.
5. **`?score=` junk** still falls back to Tonal with no reflected value (existing behaviour; keep coverage in Task 4).

---

### Task 1: Pure score — reference scale + balance

**Files:**
- Modify: `toneget/metrics.py` (My strength score section)
- Test: `tests/test_myscore.py`

**Interfaces:**
- Consumes: existing `anchor_series`, `mean_series`, `SetRecord`, `session_bests`.
- Produces:
  ```python
  BODYWEIGHT_MIN, BODYWEIGHT_MAX = 50.0, 500.0
  LAG_BELOW_MEDIAN = 0.15
  TEST_LIFTS: dict[str, str]   # muscle -> exact movements.name
  TONAL_RATIOS: dict[str, float]  # muscle -> ratio (spec table)

  @dataclass(frozen=True)
  class MuscleConfig:
      muscle: str
      anchors: tuple[str, ...]  # 0–1 movement ids (test lift)
      reference: float          # absolute lbs; must be > 0 to score

  def muscle_series(per_anchor: list[list[ScorePoint]], reference: float) -> list[ScorePoint]
      # mean of anchors × (100 / reference); empty if reference <= 0 or no anchor data

  def my_scores(sets, configs: list[MuscleConfig], start: date, end: date) -> MyScores
      # unchanged region/overall rules; Calves never appears in configs

  def balance_vs_median(scores: dict[str, float | None],
                        lag: float = LAG_BELOW_MEDIAN
                        ) -> dict[str, tuple[float, bool]]
      # muscle -> (pct_vs_median, is_lagging); only muscles with non-None scores
      # pct = (score - median) / median; lagging if pct < -lag
  ```
- Remove `MODIFIER_MIN` / `MODIFIER_MAX` once nothing imports them. Keep `rank_candidates` (unused by new path is fine).

- [ ] **Step 1: Write the failing tests** in `tests/test_myscore.py` (replace modifier-based cases):

```python
def test_muscle_series_scales_by_reference():
    a = [m.ScorePoint(d(1), 50.0), m.ScorePoint(d(2), 50.0, stale=True)]
    assert m.muscle_series([a], 25.0) == [
        m.ScorePoint(d(1), 200.0), m.ScorePoint(d(2), 200.0, stale=True)]
    assert m.muscle_series([a], 0.0) == []
    assert m.muscle_series([[], []], 25.0) == []

def test_my_scores_uses_reference_not_modifier():
    sets = [SetRecord("w1", "bench", d(1), 100, 5, 80.0, "standard"),
            SetRecord("w1", "row", d(1), 100, 5, 60.0, "standard")]
    cfg = [m.MuscleConfig("Chest", ("bench",), 40.0),
           m.MuscleConfig("Back", ("row",), 30.0)]
    out = m.my_scores(sets, cfg, d(1), d(1))
    assert out.muscles["Chest"][0].value == 200.0   # 80/40*100
    assert out.muscles["Back"][0].value == 200.0
    assert out.regions["upper"][0].value == 200.0
    assert out.regions["overall"][0].value == 200.0

def test_balance_vs_median_and_lagging():
    bal = m.balance_vs_median({"A": 100.0, "B": 80.0, "C": 60.0, "D": None})
    assert set(bal) == {"A", "B", "C"}
    assert bal["B"][0] == 0.0                      # median 80
    assert bal["A"][0] == pytest.approx(0.25) and not bal["A"][1]
    assert bal["C"][0] == pytest.approx(-0.25) and bal["C"][1]  # < -15%
    assert m.balance_vs_median({"A": 100.0}) == {"A": (0.0, False)}
    assert m.balance_vs_median({}) == {}

def test_tonal_ratios_and_test_lifts_match_spec():
    assert m.TEST_LIFTS["Hamstrings"] == "Neutral Grip Deadlift"
    assert m.TONAL_RATIOS["Hamstrings"] == pytest.approx(0.558)
    assert m.TONAL_RATIOS["Obliques"] == pytest.approx(0.250)
    assert set(m.TEST_LIFTS) == set(m.TONAL_RATIOS)
    assert "Calves" not in m.TEST_LIFTS
```

Also keep existing `anchor_series` / `points` tests; delete `test_muscle_series_mean_times_modifier_and_flags` and update `test_my_scores_regions_overall_and_unknown_muscle` to use `reference` (Forearms still ignored for regions via `MUSCLE_REGIONS`).

- [ ] **Step 2: Run tests — expect FAIL**

Run: `pytest tests/test_myscore.py -v`
Expected: FAIL on new names / `MuscleConfig` signature.

- [ ] **Step 3: Implement** constants, `MuscleConfig.reference`, `muscle_series`, `my_scores` wiring, `balance_vs_median` in `toneget/metrics.py`.

- [ ] **Step 4: Run tests — expect PASS**

Run: `pytest tests/test_myscore.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add toneget/metrics.py tests/test_myscore.py
git commit -m "$(cat <<'EOF'
feat: scale my-score by untrained reference instead of modifier

EOF
)"
```

---

### Task 2: Storage — bodyweight + reference overrides

**Files:**
- Modify: `toneget/db.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Produces:
  ```python
  # migration 4: DROP score_prefs; CREATE score_ref_overrides(
  #   muscle TEXT PRIMARY KEY, reference_lbs REAL NOT NULL, note TEXT NOT NULL)

  def bodyweight_lbs(conn) -> float | None
  def set_bodyweight_lbs(conn, lbs: float | None) -> None
      # settings key 'bodyweight_lbs'; delete when None

  def save_score_ref_override(conn, muscle: str, reference_lbs: float, note: str) -> None
  def clear_score_ref_override(conn, muscle: str) -> None
  ```
- Remove `save_score_prefs`.

- [ ] **Step 1: Write failing tests** in `tests/test_db.py` (replace migration-3 / `save_score_prefs` cases):

```python
def test_migration_4_score_ref_overrides(conn):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(score_ref_overrides)")]
    assert cols == ["muscle", "reference_lbs", "note"]
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE name='score_prefs'").fetchone() is None

def test_bodyweight_roundtrip(conn):
    assert db.bodyweight_lbs(conn) is None
    db.set_bodyweight_lbs(conn, 230.0)
    assert db.bodyweight_lbs(conn) == 230.0
    db.set_bodyweight_lbs(conn, None)
    assert db.bodyweight_lbs(conn) is None

def test_score_ref_override_upsert_and_clear(conn):
    db.save_score_ref_override(conn, "Obliques", 57.5, "SL Novice calibration")
    db.save_score_ref_override(conn, "Obliques", 60.0, "retune")
    row = conn.execute("SELECT * FROM score_ref_overrides WHERE muscle='Obliques'").fetchone()
    assert row["reference_lbs"] == 60.0 and row["note"] == "retune"
    db.clear_score_ref_override(conn, "Obliques")
    assert conn.execute("SELECT 1 FROM score_ref_overrides").fetchone() is None
```

- [ ] **Step 2: Run — expect FAIL**

Run: `pytest tests/test_db.py::test_migration_4_score_ref_overrides tests/test_db.py::test_bodyweight_roundtrip tests/test_db.py::test_score_ref_override_upsert_and_clear -v`

- [ ] **Step 3: Implement** migration 4 and helpers in `toneget/db.py`.

- [ ] **Step 4: Run — expect PASS** (full `tests/test_db.py` still green).

- [ ] **Step 5: Commit**

```bash
git add toneget/db.py tests/test_db.py
git commit -m "$(cat <<'EOF'
feat: store bodyweight and per-muscle reference overrides

EOF
)"
```

---

### Task 3: Queries — resolve test lifts and build configs

**Files:**
- Modify: `toneget/queries.py` (My strength score section)
- Test: `tests/test_queries.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class MuscleSetting:
      muscle: str
      region: str | None
      test_lift_id: str | None
      test_lift_name: str          # from TEST_LIFTS
      reference: float | None      # effective absolute ref, or None if no BW
      is_override: bool
      note: str | None             # missing lift, excluded, or override reason
      default_reference: float | None  # BW × ratio when BW set

  def score_settings(conn) -> list[MuscleSetting]
  def load_my_scores(conn, today: date) -> tuple[MyScores, list[MuscleSetting], float | None]
      # third value = bodyweight; MyScores empty when BW missing or no counting sets
  ```

Resolution rules (spec): exact name match; if multiple rows prefer `excluded_from_strength = 0`; if still ambiguous or missing/excluded → `test_lift_id is None`, note set, muscle listed as `–` and omitted from `my_scores` configs.

- [ ] **Step 1: Write failing tests** — update existing my-score query tests; add:

```python
def test_load_my_scores_requires_bodyweight(seeded):
    scores, settings, bw = queries.load_my_scores(seeded, date(2026, 3, 31))
    assert bw is None and scores == m.MyScores({}, {})

def test_load_my_scores_with_bodyweight(seeded):
    # ensure seeded movements include names from TEST_LIFTS used in fixture, or insert them
    db.set_bodyweight_lbs(seeded, 200.0)
    scores, settings, bw = queries.load_my_scores(seeded, date(2026, 3, 31))
    assert bw == 200.0
    chest = next(s for s in settings if s.muscle == "Chest")
    assert chest.test_lift_name == "Bench Press"
    assert chest.reference == pytest.approx(200.0 * m.TONAL_RATIOS["Chest"])
    assert not chest.is_override

def test_reference_override_wins(seeded):
    db.set_bodyweight_lbs(seeded, 200.0)
    db.save_score_ref_override(seeded, "Chest", 50.0, "calibration")
    _, settings, _ = queries.load_my_scores(seeded, date(2026, 3, 31))
    chest = next(s for s in settings if s.muscle == "Chest")
    assert chest.reference == 50.0 and chest.is_override and "calibration" in (chest.note or "")
```

Adapt fixture movements in `tests/conftest.py` / seeded data so required test-lift **names** exist for muscles the fixture trains (at least Chest/Bench Press). Extend the fixture only as far as these tests need.

- [ ] **Step 2: Run — expect FAIL**

Run: `pytest tests/test_queries.py -k my_score -v`

- [ ] **Step 3: Implement** `_score_settings` / `load_my_scores` rewrite in `toneget/queries.py`. Drop anchor-ranking path.

- [ ] **Step 4: Run — expect PASS**

Run: `pytest tests/test_queries.py tests/test_myscore.py tests/test_db.py -v`

- [ ] **Step 5: Commit**

```bash
git add toneget/queries.py tests/test_queries.py tests/conftest.py
git commit -m "$(cat <<'EOF'
feat: resolve fixed test lifts and bodyweight for my-score

EOF
)"
```

---

### Task 4: Web + Muscles UI

**Files:**
- Modify: `toneget/web/app.py` (`muscles_mine`, settings POSTs; any Overview Mine path that built `MuscleConfig` from modifiers)
- Modify: `toneget/web/templates/muscles.html`
- Test: `tests/test_web_myscore.py`

**Interfaces:**
- Routes:
  - `POST /settings/bodyweight` — form `bodyweight` (lbs); validate with `BODYWEIGHT_MIN/MAX`; redirect to muscles Mine.
  - `POST /settings/my-score` — replace behaviour: form `muscle`, optional `reference_lbs` + `note` to save override, or `clear=1` to clear. Require non-empty note and `reference_lbs > 0` when saving.
- `muscles_mine`: if no bodyweight → Notice + settings card only (or empty scores + notice). Else ranked rows include `vs_median` (formatted with `−`), `lagging` bool, `test_lift` name; drop `modifier` / anchor dual; call `balance_vs_median` instead of `imbalance` for the callout (remove hi/lo × callout).
- Overview Mine: keep using region series; ensure it unpacks the new `load_my_scores` 3-tuple.

Copy pins from spec:
- Muted line under ranked list: `Latest in range · best e1RM on the test lift over 28 days ÷ untrained reference × 100`
- Balance note example shape: `−28% vs median` (true minus)
- Lagging: warn Badge with text `lagging`
- Bodyweight missing Notice: state the fix (enter bodyweight in the settings card)

- [ ] **Step 1: Write failing web tests** in `tests/test_web_myscore.py` — replace anchor/modifier posts:

```python
def test_bodyweight_required_for_mine(client):
    r = client.get("/muscles?score=mine")
    assert r.status_code == 200
    assert b"bodyweight" in r.data.lower()  # notice or label

def test_save_bodyweight(client, seeded_app):
    r = client.post("/settings/bodyweight", data={"bodyweight": "230"},
                    headers={"Referer": "/muscles?score=mine"})
    assert r.status_code in (302, 303)
    # follow or re-get: scores render

def test_bodyweight_rejects_out_of_range(client):
    assert client.post("/settings/bodyweight", data={"bodyweight": "10"}).status_code == 400
    assert client.post("/settings/bodyweight", data={"bodyweight": "abc"}).status_code == 400

def test_override_requires_note(client):
    # with BW set and Chest available
    assert client.post("/settings/my-score", data={
        "muscle": "Chest", "reference_lbs": "50", "note": ""}).status_code == 400

def test_junk_score_param_is_tonal(client):
    r = client.get("/muscles?score=%3Cscript%3E")
    assert r.status_code == 200
    assert b"<script>" not in r.data
```

Update any Overview Mine tests that assume modifiers.

- [ ] **Step 2: Run — expect FAIL**

Run: `pytest tests/test_web_myscore.py -v`

- [ ] **Step 3: Implement** routes, `muscles_mine` balance rows, template settings card (bodyweight + per-muscle override/clear). Follow design-system FormControls / Badge / existing `rank` markup. Read `design-system/README.md` and Badge/FormControls READMEs before editing the template.

- [ ] **Step 4: Run full suite**

Run: `pytest -v`
Expected: PASS

- [ ] **Step 5: Manual check** — start the app, set bodyweight `230`, open `/muscles?score=mine` at desktop and under 640px. Confirm order roughly matches the sanity table in the spec (Hamstrings high; Shoulders/Quads/Abs/Obliques low; no Obliques spike).

- [ ] **Step 6: Commit**

```bash
git add toneget/web/app.py toneget/web/templates/muscles.html tests/test_web_myscore.py
git commit -m "$(cat <<'EOF'
feat: balanced my-score UI with bodyweight and median lag badges

EOF
)"
```

---

### Task 5: Acceptance validation on owner DB

**Files:** none required (read-only script / REPL). Update the sanity table in the spec only if live numbers disagree enough to change a reference.

- [ ] **Step 1:** With the app or a one-off Python snippet, set bodyweight 230 on `toneget.db` (or compute without writing) and print latest Mine scores per muscle.

- [ ] **Step 2:** Confirm against the owner's list (weak: shoulders, biceps, quads, core; strong: hamstrings, chest, back). Obliques must not dominate. If a muscle fails, stop and propose a test-lift or ratio change in the spec — do not add a modifier.

- [ ] **Step 3:** Commit only if the spec's sanity table needs a numeric refresh (doc-only).

---

## Self-review notes

- Spec coverage: formula, test lifts, ratios (incl. Obliques Novice), bodyweight, overrides, balance/lagging, calves out, toggle, empty states, validation — Tasks 1–5.
- `rank_candidates` left in place intentionally; no callers required.
- Overview Mine 3-tuple unpack is easy to miss — called out in Task 4.
