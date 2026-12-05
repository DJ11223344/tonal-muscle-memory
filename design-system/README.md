Muscle Memory is a self-hosted dashboard ("Telemetry for your Tonal workouts") that turns Tonal strength data into scores, eras, peaks and insights. Its look is **premium neon**: a near-black canvas with soft radial glows, translucent lit-edge panels, and saturated series colours that glow but stay distinguishable. Dark only.

## Content fundamentals

- **Voice:** a straight-talking training log. Short, factual, second person ("your strength scores"), with an occasional dry nudge on empty states: "No lift slipped. Nice.", "No new bests in 30 days. Time to push one."
- **Say what to improve, not only wins.** Insight tiles pair two wins (Biggest gainer, Recent PRs) with two needs-work items (Slipping, Weakest link).
- **Numbers first.** Lead with the figure, then context: "+18%" over "Bench Press"; "vs 98.4k lbs last month".
- **Formats:** compact large numbers (`98.4k`, `1.2M`), `lbs` for volume, `lb` for a single load, `e1RM` for estimated one-rep max, durations as `1h 20m`, dates `5 Dec 2026` (short: `02 Dec`, eras `Jan 26`). Use the true minus `−` and en dash `–` for ranges; `–` alone means "no value".
- **Singulars matter:** "1 Workout", "1 Era".
- **Casing:** sentence case for copy and h1; UPPERCASE only via the `section-title`, `sub-title`, `eyebrow`, `kpi-label` and `badge` styles (write the text in sentence case; CSS uppercases it).
- **Empty and error states** say what's missing and the exact fix, with the command in `code`: "Run `python -m toneget.sync` to import your workouts."
- **Naming:** the product is "Muscle Memory"; in the header it reads "Tonal - Muscle Memory". Footer always says "Unofficial; not affiliated with Tonal."
- No emoji.

## Visual foundations

**Canvas.** Page `bg` (`#060a14`) under three radial glows, fixed: sky (`c-upper` at 10%) top-left, violet (`c-lower` at 9%) top-right, emerald (`c-overall` at 5%) bottom. Content max width 1440px, gutters `space-24` (`space-16` under 640px), sections `space-18` apart.

**Panels.** Every card, KPI tile, era card and the RangeBar uses `--panel` (a 3.5%-to-0.8% white sheen over `surface-1`), a 1px `border`, `radius` (14px) and `panel-shadow` (lit top edge + soft drop). Raised fills inside panels use `surface-2`. Don't nest panels.

**Colour roles.**
- Text: `text-primary` for content and numbers, `text-secondary` for sub-lines and legends, `text-muted` for labels, eyebrows and ticks. All three pass 4.5:1 on `bg`, `surface-1` and `surface-2`.
- Accent: `c-overall` emerald is the brand colour: h2 titles, links (`highlight`), focus, active nav, the score. The signature gradient is emerald to sky (`--grad-hl`), for the hero facts, the "Muscle Memory" wordmark and the logo only.
- Series: Overall `c-overall`, Upper `c-upper`, Lower `c-lower`, Core `c-core` (dashed). Workout types reuse them: Coach = sky, Free lift = violet, Custom = emerald, Other = `c-other` slate. Hues are spread around the wheel for red-green colour-vision deficiency, and Overall is also the thickest line, so never introduce a cyan or a second green.
- Meaning: wins in `c-overall` / `c-upper`; needs-work in `warn` (amber) and `era-4` (rose). `warn-bg` tints amber notices.
- Eras: `era-0..4` cycle sky, violet, emerald, amber, rose, the same on cards and chart bands.
- Never use `c-other` as text (3.9:1); it is for marks.

**Glow.** Glow signals the important thing, never decoration: line datasets get a 60% shadow of their own colour (blur 12 on Overall, 8 elsewhere); the score card gets `score-glow`; the primary button gets `primary-glow`; the active nav gets `nav-active-glow`; status dots ping. Bars stay crisp. If a glow blurs a value or hurts legibility, remove it.

**Type.** Two families. **Space Grotesk** (`display`, the vendored variable font, weights 300 to 700) for headings, brand, nav, buttons, labels and all big numbers. The system sans stack (`sans`) for body, tables and chart ticks, for readability. `mono` for commands. Big numbers use tabular numerals. Styles: `score-big`, `page-title`, `kpi-value`, `peak-value`, `brand`, `era-title`, `nav`, `section-title`, `sub-title`, `eyebrow`, `kpi-label`, `badge`; text `body` (15px / 1.45), `table`, `kpi-sub`, `caption`, `chart-tick`, `code`. Several display styles specify 800; the variable font tops out at 700, so they render at 700.

**Spacing & radii.** Spacing is the source's pixel steps, not a strict grid: `space-4` through `space-24`, plus `space-40` page bottom. Radii by role: `radius-xs` 3px swatches and bar tops, `radius-sm` 6px pills, `radius-md` 8px controls, `radius-lg` 10px tiles and banners, `radius` 14px panels, `radius-pill` for status pills and badges.

**Controls.** 36px tall (40px in the RangeBar, 44px menu links on mobile). Focus ring: 2px solid `highlight`, offset 1px, on every interactive element. The 1px `border` (1.3:1) is decorative; fields read by their label and `surface-1` fill. `on-primary` on the bottom of the primary gradient is 3.7:1 (source value), so keep primary labels short and 600 weight.

**Charts.** Chart.js 4 via `MuscleMemory.renderCharts()` (see Chart). Colours come only from `--c-<series>` tokens; gridlines `grid`; ticks `text-muted` 11px; tooltips `surface-2`. Overall gets a gradient area fill; bars a top-to-base gradient. Every chart ships a "Data table" disclosure for accessibility.

**Motion.** Almost none: the sync dot's 2.2s ping (off under `prefers-reduced-motion`), 0.15s border/shadow transitions on hover, and the menu icon morph. No page or chart animation.

**Layout.** KPI grid 2 columns, 4 from 900px. Nav and profile collapse to a Menu drawer under 940px. Charts use fluid `clamp()` heights. Don't restructure pages per breakpoint beyond that.

## Iconography

There is no icon set. The only pictogram is the logo mark, `assets/Logos/muscle-memory-mark.svg` (Material Design Icons "arm-flex", Apache 2.0) in the emerald-to-sky gradient. UI meaning is carried by words, colour swatches, status dots and the CSS hamburger. If an icon is ever needed, take it from Material Design Icons (pictogrammers.com) as a single-path 24×24 SVG to match, and fill it with a token colour. No emoji.

## Using this system in the app

- Load `tokens.css` then `components/bundle.css`: together they replace `toneget/web/static/app.css` one-to-one (the app's short names `--display`, `--font`, `--mono`, `--panel`, `--grad-hl` are mapped in `bundle.css`).
- Load `components/bundle.js` after Chart.js 4, `chartjs-adapter-date-fns` and `chartjs-plugin-annotation`; it exposes `window.MuscleMemory.renderCharts()` and `.wireNav()` (the old global `renderCharts()` still works).
- The app is self-hosted on a Pi: vendor fonts and scripts locally; no runtime CDNs in production.
- Space Grotesk is SIL OFL 1.1; the licence is at `licenses/SpaceGrotesk-OFL.txt` and must ship with the font.
