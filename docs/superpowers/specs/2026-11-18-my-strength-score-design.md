# My strength score — design

Date: 2026-11-18. Status: **replaced** by
[2026-12-05-balanced-strength-score-design.md](2026-12-05-balanced-strength-score-design.md).

## Intent

Tonal's strength score has no shared scale. Today Back reads 1201, Biceps 704
and Quads 785, and the numbers can't be compared across muscles or read as
progress. The owner wants their own score that:

- shows **progress since their baseline**, and
- is **comparable across muscles**, so +12% on Biceps means the same as +12%
  on Back, and the muscle levels line up with how strong the owner judges each
  muscle to be.

The score is built from the owner's own sets, using anchor lifts and a
per-muscle modifier that captures the owner's judgement. For example: "my
back is probably my strongest muscle group, but I don't think it's 25%
stronger than my chest." Tonal's score stays, and a toggle switches between
the two.

## Goals

- A per-muscle score with full daily history, calculated from sets.
- Region scores (Upper, Lower, Core) and an Overall score, built from the
  muscle scores.
- A toggle between Tonal's score and the owner's score on Overview and
  Muscles.
- An owner-editable anchor lift (or two) and a modifier for each muscle,
  with sensible defaults.

## Non-goals

- Normalising for bodyweight, age or sex.
- Crediting one movement to several muscles. Each movement counts only for
  its primary muscle group (`movements.muscle_group`), as it does today.
- Changing how Tonal's score is fetched, stored or shown in Tonal mode.
- Storing calculated scores. They are recalculated on every request.

## Anti-goals

- A score that jumps when the owner adds or drops a lift. This is why anchor
  lifts are used instead of averaging every lift.
- Losing or hiding Tonal's score.

## Approaches considered

1. **Anchor lifts (chosen).** Each muscle's number comes from one or two
   lifts the owner picks: the best e1RM on them over a recent window, times
   the modifier. It's stable when programs change, the comparison between
   muscles rests on real pounds, and the modifiers have a clear meaning. The
   trade-off is that work on other lifts for that muscle doesn't move the
   score.
2. **Every lift, each indexed to its own baseline.** This uses all the data
   and copes with changes in what's trained. But every muscle starts at 100,
   so the comparison between muscles would come entirely from the modifiers.
   Rejected.
3. **Average best e1RM across all lifts for the muscle.** Simplest, but the
   number jumps when lifts are added or dropped, which is the anti-goal.
   Rejected.

The owner picked 1, with defaults.

## How the score is calculated

All weights are lbs. Only sets that count for strength are used: those that
pass `metrics.counts_for_strength`, with per-set e1RM from
`metrics.set_e1rm`. Workouts must not be deleted, and nothing before the
data start is used (same as everywhere else).

**Muscles.** The muscles are the distinct non-null `movements.muscle_group`
values that have at least one counting set: currently Abs, Back, Biceps,
Calves, Chest, Glutes, Hamstrings, Obliques, Quads, Shoulders and Triceps.

**Regions.**
- Upper: Back, Chest, Shoulders, Biceps, Triceps
- Lower: Quads, Glutes, Hamstrings, Calves
- Core: Abs, Obliques

A muscle group not in this table is shown but left out of every region and
of Overall.

**Anchors.** Each muscle has one or two anchor movements. Only movements
whose primary muscle group is that muscle, and that aren't excluded from
strength (`movements.excluded_from_strength`), can be anchors.

**Default anchor**, used when the owner hasn't saved one: the eligible
movement with the most sessions (distinct workouts with a counting set) over
all data from the data start to today. Ties go to the higher best e1RM, then
to the movement name. The whole history uses that one movement; the default
is not chosen per day. If more data later changes the default, the history
is recalculated, just as when the owner changes an anchor. Saving a muscle's
settings stores its current anchor, which locks it. The settings UI marks
unsaved anchors "(default)". *(My call, from the review.)*

**Per-anchor daily value.** For day *d*, take the best e1RM among the
anchor's counting sets in the 28 days ending on *d* (*d* − 27 to *d*).
- If there are none, carry forward the most recent earlier value and mark
  it **stale**. There's no cutoff: a muscle untrained for months keeps its
  last value with the stale badge. *(My call.)*
- **Before the anchor's first session**, the first session's value is used
  back to the data start (*owner decision*), so every series begins at the
  data start and "since baseline" really measures from the baseline. These
  back-filled days are marked **estimated** in tooltips; the builder
  decides how.

*Owner decision:* the score **can fall**. A light session, or a PR leaving
the 28-day window, lowers it. This is intended: it shows current strength,
not the all-time best.

**Muscle score on day *d*** = mean of its anchors' values × modifier. Stale
if any anchor is stale; estimated if any anchor is estimated.

**Region score on day *d*** = mean of its muscles' scores. Because of the
back-fill, every muscle with any anchor data has a value on every day, so
regions don't jump when a muscle first appears. A muscle with no anchor data
at all is left out.

**Overall** = mean of the regions that have at least one muscle with data. A
region with no data (for example, no core work at all) is left out rather
than blocking Overall. *(My call.)*

**Modifier.** One number per muscle, default 1.00, allowed range 0.10 to
5.00. It only scales: because regions average the modified scores, it also
sets how much each muscle counts in its region.

**Progress** is the existing `metrics.range_change` over the selected date
range (start value → end value, %). The default range is "Since baseline",
so the default view answers "progress since my baseline". With no baseline
marker, the range starts at the data start. Nothing new is needed here.

Changing an anchor or modifier rewrites the whole history, which is
intended.

## Settings storage

New migration (3): table `score_prefs`:

| column | type | notes |
|---|---|---|
| muscle | TEXT PK | muscle-group name as in `movements.muscle_group` |
| anchor1 | TEXT NULL | movement id; NULL = use default |
| anchor2 | TEXT NULL | optional second anchor |
| modifier | REAL NOT NULL DEFAULT 1.0 | |

If a saved anchor is no longer eligible (excluded, or its muscle group
changed), fall back to the default and show a note in settings.

## UI

### Toggle

A `Tonal | Mine` segmented control on Overview and Muscles, next to the
existing range and overlay controls. It's carried as the query parameter
`score=tonal|mine` through `keep_params`/`link`, the same way `overlay` is,
so it stays set between pages. Default: `tonal`, which keeps current
behaviour (my call).

### Overview in Mine mode

- The header card "Overall strength score" shows My Overall `range_change`.
- The strength chart shows My Overall/Upper/Lower/Core lines with the same
  colours and the same overlays. The Tonal "frozen" callouts are hidden.
- Upper/lower KPIs and the era cards' overall start/end use My Overall.
- Everything else (volume, lifts, plateaus) is unchanged.

### Muscles in Mine mode

- The region chart shows My region scores.
- Ranked bars show each muscle's latest My score, the % change over the
  range, the anchor name(s), the modifier when it isn't 1.00, and a "stale"
  badge when that applies. The frozen badges and the frozen footnote are
  hidden.
- The imbalance callout is calculated from My scores.
- Per-muscle trends show the daily My-score series over the range (with full
  history, not snapshots), and the snapshot note is hidden.
- A **"My score" settings card**, shown in Mine mode only, with one row per
  muscle: anchor dropdown, optional second-anchor dropdown, modifier input
  and Save. The dropdowns list eligible movements with their session counts.
  Posting follows the existing pattern (same-origin POST, redirect back with
  params kept).

```
Muscles   [ Tonal | Mine ]
Back       ████████████  61   +8%   Seated Row
Chest      ██████████    55   +5%   Bench Press ×0.8
Biceps     ███████       38  +12%   Hammer Curl ×0.75 (stale)
```

### Empty states

A muscle with no anchor value in the range appears in the list as "–". If
there are no counting sets at all, Mine mode shows the existing empty-state
card with copy about needing sets.

## Constraints

- Pure calculation goes in `toneget/metrics.py` (no I/O). Loading goes in
  `queries.py` and writes in `db.py`, following current conventions.
- Performance: a few thousand sets × ~11 muscles × a few hundred days is
  trivial on a Pi, so no caching is needed.
- Tests follow the existing pytest layout (`tests/test_metrics.py` and the
  web tests), with fixtures extended as needed.

## Left to the builder

- Exact code structure, function names and chart payload reuse
  (`chartdata.strength_chart` should mostly work as-is).
- Settings card layout and styling, within the existing CSS.
- How "stale" looks on chart lines (or not shown at all).
