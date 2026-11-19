# Visual refresh: "premium neon" dashboard look

## Intent

Make the dashboard catch attention and feel premium, taking cues from the
`g1yfbn6wdazh1.jpeg` infographic (deep near-black canvas, saturated glowing
series, gradient highlights). It is inspiration, not a clone.

## Goals

- A darker, deeper background with subtle depth (radial glows), and cards with a faint lit edge.
- A saturated "neon" palette whose hues stay far enough apart to tell series
  apart, including for red-green colour-blind viewers. End labels stay on the lines.
- Glowing chart lines, a gradient area fill under Overall, and gradient-filled bars.
- Colour-coded era cards and era bands (same colour on card and chart), with up to 5 era colours.
- Hero headline with a gradient highlight; the score card gets a glowing border; KPI numbers are bigger and bolder.
- Section headings (h2) tinted with the accent colour.
- Every page picks this up, because they all share `app.css` and `charts.js`.

- Rename the app to **Muscle Memory** wherever the dashboard shows its name
  (page titles, brand in the top bar, Muscles page copy, dashboard startup
  message). The brand mark gets a gradient wordmark.

## Non-goals

- No rename of the Python package (`toneget`), systemd units, install script
  or sync CLI; those stay `toneget`, so existing Pi installs keep working.

- No layout restructure and no new data or sections.
- No external fonts or CDNs. The app runs self-hosted on a Pi, so it keeps
  the system font stack.

## Anti-goals

- Series that can't be told apart (the cyan-next-to-emerald problem in the reference).
- Glow so heavy it blurs values or makes text hard to read.

## Approaches

- **A. Close match to the reference palette** (neon cyan / emerald / violet).
  It is the most striking, but Upper (cyan) and Overall (emerald) are hard to
  tell apart with red-green colour blindness.
- **B. Neon but distinguishable: chosen by Darren.** Same glow and
  saturation, with hues spread across the wheel.

## Design

**Palette (tokens in `app.css`, read by `charts.js`):**

| Token | Use | Colour |
|---|---|---|
| `--bg` | page | `#060a14` + cyan/violet radial glows |
| `--c-overall` / `--c-custom` / accent | Overall, Custom | emerald `#2ee6a6` |
| `--c-upper` / `--c-coach` | Upper, Coach | sky `#38bdf8` |
| `--c-lower` / `--c-free` | Lower, Free lift | violet `#a78bfa` |
| `--c-core` | Core | amber `#fbbf24` |
| `--era-0..4` | eras | sky, violet, emerald, amber, rose `#fb7185` |

Exact hex values are the builder's call. Overall vs. Upper is separated by
lightness as well as hue, and Overall is drawn thickest.

**Charts (`charts.js`):**
- A small plugin adds a coloured shadow (glow) to line datasets.
- Overall gets a vertical gradient area fill fading to transparent.
- Bars get a vertical gradient (full colour at the top, ~55% at the base).
- Era bands are tinted a bit stronger, with era labels in the era's colour.
- Era colours cycle through 5 instead of 4 (`overview.html` uses `% 5`).

**CSS:**
- Cards get a translucent gradient surface, a 1px border with a faint top highlight, and a soft shadow.
- `.hl` in the hero uses an emerald→sky gradient text clip.
- `.score-card` gets an emerald border glow; the score number gets a gradient and subtle text glow.
- KPI values are larger. Upper/Lower KPI values are coloured with their series colour.
- `h2` card titles are in accent emerald. Era cards get a coloured top bar, eyebrow and pill tint.
- Muscle rank bars get a gradient and glow.
- Nav active state gets a glowing underline.

**Left to the builder:** exact hex values, glow radii, shadow strengths,
and small template class hooks needed to colour things (e.g. KPI value classes).

## Round 2: font + insight cards (requested after the first review)

**Why:** a cooler typeface, and the Overview KPI row repeated information
(Volume and Workouts are in the headline; Upper and Lower scores are on the
chart). Darren wants those cards to say something new, including
what to improve, not just wins.

**Font: Space Grotesk** (variable, latin subset, OFL), vendored at
`toneget/web/static/vendor/fonts/` with its licence, loaded by `@font-face`.
It is used as the display font (headings, brand, nav, KPI/score/peak numbers,
eyebrows). Body text, tables and chart ticks keep the system stack for
readability. Still no runtime CDN.

**KPI row:** Sets and Reps & time stay. Volume, Workouts, Upper and Lower are
replaced by four insight cards. Each card shows a headline item, and up to two
runners-up on a sub line ("there can be more than one"). Two are wins (emerald and sky);
two are "needs work" (amber and rose), so they read differently at a glance.

| Card | Definition | Scope |
|---|---|---|
| Biggest gainer | Strength lifts with ≥2 sessions in range: % change from first to latest session-best e1RM, same as the Lifts page "change". Top by %; only positive values. | selected range |
| Recent PRs | Sessions in the last 30 days where a lift's session-best e1RM beat every earlier session of that lift (all history). Count of PRs + most recent lift and date. | last 30 days to today |
| Slipping | Lifts with ≥2 sessions in range whose latest session-best e1RM is below their best in range: % below peak. Biggest drop first. | selected range |
| Weakest link | Lowest per-muscle score (Tonal latest snapshot, or My score when Mine is selected), shown as % of the strongest muscle. | latest |

**Two "right now" cards** are added too:

| Card | Definition |
|---|---|
| This month | Volume (lbs) for the current calendar month to date; sub line: last month's total for comparison. Independent of the selected range. |
| Daily average | Minutes trained per calendar day over the last 30 days (rest days count as 0), shown as `Xh Ym` or `Ym`; sub line: average session length. |

That makes 8 cards: a 4-column grid on wide screens (row 1: This month,
Daily average, Sets, Reps & time; row 2: the four insights), 2 columns on phones.

**Headline** follows the reference: `<span> on Tonal: <n> Workouts, <n> lbs & <n> Eras`.
- The first part is plain white text, and the rest is the gradient.
- Span = first workout in the range → range end. It uses the largest unit that
  reads well: "1.4 Years" (≥ 1 year, one decimal place), "3 Months" (≥ 1 month), "12 Days".
- "& n Eras" is left out when no eras overlap the range, giving "… 62 Workouts & 411.8k lbs".
- Singular forms are used ("1 Workout", "1 Era").

Excluded lifts are ignored everywhere. Each card links to the relevant lift
or the Muscles page. With no qualifying data, a card shows "–" and a short
reason (e.g. "No lift slipped. Nice.").

## Verification

Run the existing tests, launch the web app against the local DB, and check the
Overview, Muscles, Lifts and Workouts pages in the browser at desktop and
phone width.
