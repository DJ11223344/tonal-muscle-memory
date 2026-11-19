# Visual Refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle the dashboard into a "premium neon" look and rename it to Muscle Memory.

**Architecture:** All styling lives in `toneget/web/static/app.css` (tokens + components) and
`toneget/web/static/charts.js` (Chart.js config reads the CSS tokens). Templates only get
the rename and a few class hooks. No layout or data changes.

**Tech Stack:** Flask + Jinja templates, plain CSS, Chart.js 4 (vendored), pytest.

**Spec:** `docs/superpowers/specs/2026-11-19-visual-refresh-design.md`

## Global Constraints

- Display name is exactly `Muscle Memory`. The package, systemd units, install script and sync CLI stay `toneget` / `ToneGet`.
- No external fonts, CDNs or network assets (`test_overview_with_data` asserts `"cdn" not in html`).
- Palette: emerald `#2ee6a6` (overall/custom/accent), sky `#38bdf8` (upper/coach), violet `#a78bfa` (lower/free), amber `#fbbf24` (core), rose `#fb7185` (era 4); background `#060a14`.
- 5 era colours `--era-0..4`: sky, violet, emerald, amber, rose.
- Colour tokens stay hex (`charts.js` `alpha()` parses `#rrggbb`).

## Review Focus

- Pages with no data (empty DB): restyle must not break the `.empty` card layout. Covered by existing `test_overview_empty_db`; check visually in Task 3.
- Phone width (≤640px): hero gradient text and the score card must wrap without horizontal scroll. Checked in the browser in Task 3.
- 6+ eras: era colours cycle by `% 5` both in the cards and in the chart bands, so card N and band N match. Visual check in Task 3.
- Glow on short/small charts (`chart-short`) must not clip or smear values; glow applies only to line datasets. Checked visually in Task 3.
- Stacked bars with zero-height segments: gradient creation must handle `chartArea` being undefined on first layout (return the flat colour). Implemented in Task 3.

---

### Task 1: Rename to Muscle Memory + template hooks

**Files:**
- Modify: `toneget/web/templates/base.html:6,12`
- Modify: `toneget/web/templates/muscles.html:68`
- Modify: `toneget/web/templates/overview.html` (era `% 4` → `% 5`; KPI value classes)
- Modify: `toneget/web/__main__.py:10`
- Test: `tests/test_web_overview.py`

**Interfaces:**
- Produces: CSS hooks used by Task 2: `.brand-name` (wordmark span inside `.brand`), `.era-0`..`.era-4` on era cards, `.kpi-value.v-upper` / `.kpi-value.v-lower` on the Upper/Lower KPI values.

- [ ] **Step 1: Write the failing tests** in `tests/test_web_overview.py`

```python
def test_app_name_is_muscle_memory(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert "<title>Overview · Muscle Memory</title>" in html
    assert 'class="brand-name">Muscle Memory<' in html
    assert "ToneGet" not in html

def test_kpi_value_colour_hooks(seeded, make_client):
    html = make_client(today=TODAY).get("/?range=all").get_data(as_text=True)
    assert 'class="kpi-value v-upper"' in html and 'class="kpi-value v-lower"' in html
```

Era `% 5` cycling (cards and chart bands matching) is checked visually in Task 3, Step 6.

- [ ] **Step 2: Run** `pytest tests/test_web_overview.py -v` — Expected: the two new tests FAIL.
- [ ] **Step 3: Implement**: title `… · Muscle Memory`; brand `<span class="brand-dot"></span><span class="brand-name">Muscle Memory</span>`; muscles.html copy "so Muscle Memory keeps a daily snapshot"; `__main__.py` prints `Muscle Memory dashboard on …`; era cards `% 5`; add `v-upper`/`v-lower` classes.
- [ ] **Step 4: Run** `pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** `feat: rename dashboard to Muscle Memory`

### Task 2: CSS restyle (`app.css`)

**Files:**
- Modify: `toneget/web/static/app.css`

**Interfaces:**
- Consumes: hooks from Task 1.
- Produces: tokens `--c-*`, `--era-0..4`, `--glow-*` read by Task 3 via `cssVar()`.

- [ ] **Step 1: Tokens** — replace palette with Global Constraints values; add `--era-4`; `--surface-1: #0d1424`, `--surface-2: #141d33`, `--border: #1f2b45`; update header comment to name Muscle Memory.
- [ ] **Step 2: Canvas & cards** — body: two radial glows (sky top-left, violet top-right, ~8–10% alpha) over `--bg`. `.card`, `.kpi`, `.era-card`: translucent gradient surface (`linear-gradient(180deg, rgba(255,255,255,.035), rgba(255,255,255,.01))` over surface), `inset 0 1px 0 rgba(255,255,255,.05)` top highlight, soft drop shadow, radius 14px.
- [ ] **Step 3: Type & accents** — `h2` in `--c-overall`; `.hero .hl` gradient text emerald→sky (`background-clip: text`); `.score-card` emerald border + outer glow, `.score-big` larger (3.2rem) with gradient text; `.kpi-value` 2rem, `.v-upper`/`.v-lower` in series colours; `.brand-name` gradient wordmark; `.nav-link.active` glowing emerald underline.
- [ ] **Step 4: Eras, bars, peaks** — `.era-0..4` set a `--era` custom property; era card top bar, eyebrow and pill tint use it. `.rank .bar span` gets a left-to-right gradient to its colour plus `box-shadow` glow. `.peak-val` uses `--c-upper`; `.peak:hover` glow border. `.btn-primary` emerald.
- [ ] **Step 5: Run** `pytest -q` — Expected: all pass.
- [ ] **Step 6: Commit** `feat: premium neon styling`

### Task 3: Chart glow & gradients (`charts.js`) + visual check

**Files:**
- Modify: `toneget/web/static/charts.js`

**Interfaces:**
- Consumes: tokens from Task 2.

- [ ] **Step 1: Glow plugin** `toneGlow` registered alongside `endLabels`: `beforeDatasetDraw(chart, args)` sets `ctx.shadowColor = alpha(borderColor, 0.55)`, `shadowBlur = 10` for line datasets only; `afterDatasetDraw` restores.
- [ ] **Step 2: Overall area fill** — line dataset whose `ds.color === "overall"`: `fill: "origin"` with a scriptable `backgroundColor(ctx)` returning a vertical gradient `alpha(c,0.22)` → `alpha(c,0)`; return the flat `alpha(c,0.1)` when `chart.chartArea` is undefined. Overall `borderWidth: 3`, others 2.
- [ ] **Step 3: Bar gradients** — scriptable `backgroundColor` per bar dataset: vertical gradient full colour at top → `alpha(c,0.55)` at bottom; same `chartArea` fallback.
- [ ] **Step 4: Eras** — `eraColors` gets `--era-4`, cycle `% 5`; band alpha 0.07 → 0.09; era label `color` = the era colour.
- [ ] **Step 5: Run** `pytest -q` — Expected: all pass.
- [ ] **Step 6: Visual check** — run `python -m toneget.web` against the local DB, open Overview, Muscles, Lifts, a lift detail, Workouts and Markers at desktop and 390px width. Expected: no console errors, glow visible on lines, no horizontal scroll, all text legible.
- [ ] **Step 7: Commit** `feat: glowing chart lines and gradient fills`
