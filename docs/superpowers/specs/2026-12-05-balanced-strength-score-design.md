# Balanced strength score — design

Date: 2026-12-05. Status: approved by owner.

Replaces [2026-11-18-my-strength-score-design.md](2026-11-18-my-strength-score-design.md).

## Intent

Put every muscle on one shared scale so the owner can see imbalance and watch
it close. An untrained person at the owner's bodyweight scores **100** on
every muscle. Gaps between muscles are the imbalance; the rate of change of
each muscle shows whether the lagging ones are catching up.

The owner's judgement is the **check**, not an input. They judge shoulders,
biceps, quads and the whole core as weak relative to the rest, and
hamstrings, chest and back as strong. The finished score must match that
shape. Where it doesn't, we look at the test lift or its reference weight —
not a hand-set fudge factor. The previous per-muscle modifier is removed.

Tonal's score stays. The existing `Tonal | Mine` toggle switches between them.
"Mine" is **replaced** by this score; it is not a third option. There are no
saved anchors or modifiers to preserve.

## Goals

- A per-muscle score with full daily history, calculated from sets, where
  100 means Strength Level **Beginner** at the owner's bodyweight and sex
  (Obliques: Novice — documented exception), after Tonal conversion.
- Region scores (Upper, Lower, Core) and an Overall score, built from the
  muscle scores the same way as today.
- A balance view on Muscles: each muscle's distance from the owner's median,
  with a "lagging" badge when more than 15% below.
- Bodyweight and sex entered in settings and editable; defaults when unset
  (200 lb male, 150 lb female; sex defaults to male).
- Optional per-muscle reference overrides, only to correct a reference that
  fails the owner's check, with a written reason.

## Non-goals

- Normalising for age.
- Crediting one movement to several muscles. Each movement still counts only
  for its primary `movements.muscle_group`.
- Changing how Tonal's score is fetched, stored or shown in Tonal mode.
- Storing calculated scores. They are recalculated on every request.
- Bringing calves into regions or Overall until there is a real calf lift.

## Anti-goals

- A score that jumps when the owner adds or drops a program lift. Fixed test
  lifts prevent this.
- A hand-set modifier that only confirms what the owner already believes.
- Losing or hiding Tonal's score.

## Approaches considered

1. **One fixed test lift per muscle (chosen).** Each of the ten scored
   muscles has one documented test lift and a Strength Level by-bodyweight
   standard (men and women, five tiers). Score = best e1RM in the last 28
   days ÷ Beginner reference (Tonal units) × 100. Stable when programs
   change. Work on other lifts for that muscle does not move the score.
2. **A reference for every common lift.** A muscle's score averages the
   recent ratios of every lift that has a reference. All work counts, but
   forty-plus references to curate, and the score shifts when the lift mix
   changes. Rejected (same "jumps" problem as averaging every lift before).
3. **Keep the anchor picker, add a reference to every eligible lift.**
   Flexible, but as much curation as (2) and more to configure. Rejected.

## How the score is calculated

All weights are lbs. Only sets that pass `metrics.counts_for_strength` are
used, with per-set e1RM from `metrics.set_e1rm`. Workouts must not be
deleted, and nothing before the data start is used.

### Formula

For each scored muscle on day *d*:

1. Take the best e1RM on its test lift among counting sets in the 28 days
   ending on *d* (*d* − 27 to *d*). Same sliding window, stale carry-forward
   and estimated back-fill as today (`metrics.anchor_series`).
2. Look up the Strength Level by-bodyweight row for that muscle's mapped
   exercise, sex and bodyweight (linear interpolation between rows; clamp
   outside the table). Convert each tier to Tonal units:
   `tier_ref = SL_total ÷ handles ÷ TONAL_DIFFICULTY` with
   `TONAL_DIFFICULTY = 1.23`. Handles are 2 except Standing Chop (1).
3. `reference` = the Beginner tier_ref (Novice for Obliques), unless an
   override is set (see Settings).
4. `score = (best e1RM ÷ reference) × 100`.

There is **no maximum**. 100 means Beginner at the owner's bodyweight and
sex in Tonal units; stronger lifts go above 100. The UI shows the numeric
score only (no Beginner / Intermediate / Elite labels).

Region score = mean of its muscles' scores. Overall = mean of the regions
that have data. Same combination rules and flags (stale / estimated) as
today. A muscle with no test-lift data at all is left out.

The score **can fall**. A light session, or a PR leaving the 28-day window,
lowers it. Intended: current strength, not all-time best.

### Test lifts

| Muscle | Test lift (Tonal name) | Movement must exist |
| --- | --- | --- |
| Shoulders | Standing Overhead Press | yes |
| Back | Seated Row | yes |
| Hamstrings | Neutral Grip Deadlift (Hex Bar Deadlift standard) | yes |
| Quads | Barbell Front Squat | yes |
| Biceps | Biceps Curl | yes |
| Chest | Bench Press | yes |
| Triceps | Skull Crusher | yes |
| Glutes | Barbell Hip Thrust | yes |
| Abs | Pullover Crunch | yes |
| Obliques | Standing Chop | yes |

Calves have no test lift. They may still appear in Tonal mode; in Mine mode
they are omitted from the ranked list, regions and Overall.

**Resolving test lifts to movements** *(my call).* Match
`movements.name` exactly to the Tonal name in the table above. Resolve the
name to a movement id at load time. If several rows share the name, prefer
the one with `excluded_from_strength = 0`; if still ambiguous, leave that
muscle out with a settings note. Do not hard-code movement UUIDs.

If a test lift is missing from `movements` or is marked
`excluded_from_strength`, that muscle is left out of Mine mode with a note
in settings. The builder does not invent a substitute.

**No data vs no value in range** *(my call).* A muscle whose test lift has
never produced a counting set is omitted from regions, Overall and the
median, and appears in the ranked list as `–`. A muscle that has history
but none inside the selected chart range still has a latest score (from
the full series) for the ranked list; its trend series over the range may
be empty.

### Reference weights

**Source.** Strength Level's **by-bodyweight** tables (not the rounded
summary ratios), for men and women, all five tiers. Beginner is stronger
than ~5% of lifters who have practised the lift for about a month — the
closest published stand-in for "untrained". Tables live in
`toneget/standards.py` with source URLs; lookup interpolates between rows
and clamps outside the published bodyweight range.

**Mapping (Tonal test lift → Strength Level exercise).**

| Muscle | Test lift | SL exercise | Handles | Score-100 tier |
| --- | --- | --- | --- | --- |
| Chest | Bench Press | Bench Press | 2 | Beginner |
| Shoulders | Standing Overhead Press | Shoulder Press | 2 | Beginner |
| Back | Seated Row | Seated Cable Row | 2 | Beginner |
| Hamstrings | Neutral Grip Deadlift | Hex Bar Deadlift | 2 | Beginner |
| Quads | Barbell Front Squat | Front Squat | 2 | Beginner |
| Biceps | Biceps Curl | Barbell Curl | 2 | Beginner |
| Triceps | Skull Crusher | Lying Tricep Extension | 2 | Beginner |
| Glutes | Barbell Hip Thrust | Hip Thrust | 2 | Beginner |
| Abs | Pullover Crunch | Cable Crunch | 2 | Beginner |
| Obliques | Standing Chop | Cable Woodchopper | 1 | **Novice** |

Hamstrings uses the Hex Bar Deadlift standard because Neutral Grip Deadlift
puts the handles at the sides (closer than conventional deadlift). The
Tonal movement name is unchanged.

**Tonal units.** Tonal's `avgWeight` for dual-handle moves is **per handle**.
Strength Level numbers are total load, so:
`reference = SL_total(lift, sex, tier, bw) ÷ handles ÷ TONAL_DIFFICULTY`.

**Tonal difficulty.** Tonal's digital resistance has no momentum and feels
heavier than iron. Tonal's own study: at similar muscle activation, Tonal
weight "equated to anywhere from 16 to 26 percent more weight than the free
weights and cable column." `TONAL_DIFFICULTY = 1.23`. Same for every muscle
(not a per-muscle modifier). Overrides are entered in literal Tonal lb and are **not** divided.

Tonal 2 caps each arm at 125 lb (Tonal 1: 100 lb). The weight is capped but
reps are not. e1RM uses Tonal's `oneRepMax` when present, else
`weight × (1 + reps/30)` for 1–12 reps.

**Obliques.** Cable Woodchopper Beginner fails the owner's check (scores far
too high). Score-100 uses the **Novice** tier instead — documented
exception, not a hand-set modifier.

Abs remains slightly provisional (Cable Crunch data is thin; Pullover
Crunch is not an exact match).

### Regions

Unchanged:

- Upper: Back, Chest, Shoulders, Biceps, Triceps
- Lower: Quads, Glutes, Hamstrings (Calves out)
- Core: Abs, Obliques

### Progress

Existing `metrics.range_change` over the selected date range. Default range
remains "Since baseline".

## Validation against the owner's list

Before calling the score done, run it on `toneget.db` with the owner's
bodyweight and sex and compare the ranking to:

- **Weak:** shoulders, biceps, quads, whole core
- **Strong:** hamstrings, chest, back

Show the owner any disagreement, with the test lift, the e1RM used and the
reference behind it. Fix by changing the test lift or the standard mapping
(and updating this doc), not by reintroducing a modifier.

Owner bodyweight: **230 lb**, sex **male**. Estimated body fat ~28–30%. The
score still uses **total** bodyweight, not lean mass.

### Acceptance (by-bodyweight standards + Tonal difficulty, 230 lb male)

Live check on `toneget.db` (2026-12-05). Matches the owner's list: strong
hamstrings / back / chest; weak shoulders / quads / core.

| Muscle | Ref @230 | Score |
| --- | --- | --- |
| Hamstrings | 114.6 | 109 |
| Back | 55.3 | 104 |
| Triceps | 26.0 | 99 |
| Chest | 68.7 | 98 |
| Obliques | 43.1 | 94 |
| Biceps | 26.0 | 94 |
| Abs | 29.7 | 83 |
| Quads | 71.1 | 74 |
| Shoulders | 41.5 | 69 (stale) |
| Glutes | 76.0 | 67 (stale) |

Upper 93, Lower 83, Core 88, Overall 88.

## Settings storage

Reuse the existing `settings` key/value table (migration 2):

| key | value |
| --- | --- |
| `bodyweight_lbs` | decimal string, e.g. `182.5` |
| `sex` | `male` or `female` (default male when unset) |

Migration 4 replaces `score_prefs` (anchors + modifier) with reference
overrides:

| column | type | notes |
| --- | --- | --- |
| muscle | TEXT PK | muscle-group name |
| reference_lbs | REAL NOT NULL | absolute reference in Tonal `avgWeight` units |
| note | TEXT NOT NULL | why the default was overridden |

When a row exists, use `reference_lbs` instead of the Beginner (or Obliques
Novice) standard. `note` is required and shown in settings. Dropping the row
restores the default. Existing `score_prefs` rows are discarded.

Bodyweight allowed range: 50–500 lbs. When unset, Mine uses the default for
the selected sex (200 lb male, 150 lb female) and shows a muted note.

## UI

### Toggle

Unchanged: `Tonal | Mine` on Overview and Muscles, query param
`score=tonal|mine`, default `tonal`.

### Top bar profile

Sex and bodyweight live in the sticky TopBar (`form.profile`) on every page,
beside the sync pill. Save posts to `/settings/bodyweight` and returns to
the referring page. When bodyweight is unset, the field shows the sex
default and a title tip ("Using default 200 lb – enter yours").

### Overview in Mine mode

Unchanged in structure from the previous My-score design: Overall
`range_change`, strength chart for Overall/Upper/Lower/Core, KPIs and era
cards use Mine numbers. Frozen callouts stay hidden.

### Muscles in Mine mode

- Region chart shows Mine region scores.
- Ranked bars show each muscle's latest Mine score, the % change over the
  range, the test-lift name, and a "stale" badge when that applies. No
  Strength Level tier labels on the page.
- **Balance line** under each bar: distance from the median of all muscles
  that have a score that day, e.g. `Shoulders −28% vs median`. A muscle more
  than 15% below the median gets a `lagging` Badge (warn). The previous
  hi/lo imbalance callout is replaced by this.
- Per-muscle trends show the daily Mine series over the range.
- **Reference overrides** card (Mine mode only): one row per scored muscle
  with test-lift name, default reference, optional override + required note.
  Notes: Hamstrings uses Hex Bar Deadlift standard; Abs may keep a thin-data
  note.

Copy follows design-system Content fundamentals: numbers first, sentence
case, true minus `−` and en dash `–`, empty/error states name the exact fix
as a `code` command. No emoji.

Components: Badge, RankBar, Notice, FormControls, Card, Chart — from
`design-system/`. Tokens only. No new CSS under `toneget/web/static/`.

### Empty states

- No counting sets at all: existing empty-state card.
- A muscle with no test-lift value in range: shown as `–`.

## Constraints

- Pure calculation in `toneget/metrics.py` (no I/O). Loading in `queries.py`,
  writes in `db.py`.
- Performance: still trivial on a Pi; no caching.
- Tests in the existing pytest layout; fixtures extended for bodyweight and
  the fixed test-lift map.
- UI changes follow `AGENTS.md` / `design-system/`.

## Left to the builder

- Exact function names and how `MuscleConfig` is reshaped (modifier →
  reference).
- Chart payload reuse (`chartdata.strength_chart` should mostly work as-is).
- Settings card layout within existing CSS / design-system components.
- How "stale" and "lagging" look on chart lines (or not shown on charts).
- Migration 4 mechanics (drop/recreate vs rename).
- Precise wording of the bodyweight-missing Notice.

## Approaches (summary for the record)

| Approach | Trade-off | Decision |
| --- | --- | --- |
| Fixed test lift + BW reference | Stable; curation of 10 refs; other lifts don't count | **Chosen** |
| Every lift with a reference | All work counts; 40+ refs; mix shifts the score | Rejected |
| Anchors + per-lift references | Flexible; same curation as above; more UI | Rejected |
)
