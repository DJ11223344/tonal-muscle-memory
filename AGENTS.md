# AGENTS.md

## Design system (required for all UI work)

`design-system/` is the source of truth for how Muscle Memory looks and reads. Any change that touches UI (Flask templates in `toneget/web/templates/`, CSS, chart rendering, chart colours, copy shown to users) must follow it.

### Before building or changing UI

1. Read `design-system/README.md`. It covers voice and copy rules, colour roles, glow, type, spacing, radii, controls, charts, motion and layout.
2. For each component you use or change, read `design-system/components/<Name>/README.md`, and open its `preview.html` for the reference markup.
3. Check `design-system/tokens.css` (or `tokens.json`) for the token names you need.

### Rules

- **Reuse components first.** Available: Badge, Button, Card, Chart, Cover, DataTable, EraCard, FormControls, Hero, KpiTile, Legend, Notice, PeakTile, PlateauList, RangeBar, RankBar, SegmentedControl, SyncPill, TopBar. Use their class names and markup as documented. Only build something new when none fits, and build it from tokens in the same style.
- **Tokens only.** No hard-coded colours, font sizes, spacing, radii or shadows. Use the CSS custom properties from `tokens.css`. Chart colours come only from the `--c-<series>` tokens.
- **Colour roles are fixed.** Overall = emerald, Upper = sky, Lower = violet, Core = dashed. Don't add a cyan or a second green. Don't use `c-other` as text colour. The emerald-to-sky gradient is only for hero facts, the wordmark and the logo.
- **Panels:** use `--panel`, `border`, `radius` and `panel-shadow`. Don't nest panels.
- **Glow** marks important things only. Never use it as decoration. Bars stay crisp.
- **Type:** Space Grotesk (`display`) for headings, labels, nav, buttons and big numbers, with tabular numerals. The system sans (`sans`) for body text, tables and chart ticks.
- **Accessibility:** every interactive element gets the 2px `highlight` focus ring. Every chart ships a "Data table" disclosure. Respect `prefers-reduced-motion`.
- **Motion:** almost none. No page or chart animations.
- **Copy:** follow "Content fundamentals" in the design-system README. Numbers come first. Use sentence case; uppercase only through the designated styles. Use the true minus `−` and the en dash `–`. Empty and error states state the exact fix as a `code` command. No emoji.
- **Icons:** there is no icon set. If an icon is unavoidable, use a single-path 24×24 Material Design Icons SVG filled with a token colour.
- **Self-hosted:** vendor fonts and scripts locally. No runtime CDNs. Ship `design-system/licenses/SpaceGrotesk-OFL.txt` with the font.

### Wiring into the app

- The app serves the design system straight from the repo's `design-system/` folder at `/ds/` (the `design_system` route in `toneget/web/app.py`). Only `tokens.css`, `components/bundle.css`, `components/bundle.js` and the `fonts/`, `assets/` and `licenses/` folders are exposed; READMEs and previews are not.
- `toneget/web/templates/base.html` loads `tokens.css`, then `components/bundle.css`, and the logo mark as the favicon. It loads `components/bundle.js` after the vendored Chart.js 4, `chartjs-adapter-date-fns` and `chartjs-plugin-annotation` in `toneget/web/static/vendor/`, then calls `MuscleMemory.wireNav()` and `MuscleMemory.renderCharts()`. In templates, link these files with `url_for('design_system', filename=...)`.
- There is no app-side copy of the styles, chart script or font. Make style, chart and component changes in `design-system/` (including the component README) so the app and the system stay in sync. Don't add new CSS or JS under `toneget/web/static/`.

### Verifying UI changes

Run the app and look at the changed pages at desktop width and under 640px. Compare them against the relevant component `preview.html`.
