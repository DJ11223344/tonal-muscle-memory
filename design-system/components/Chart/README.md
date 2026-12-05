# Chart

Every chart is a Chart.js 4 canvas described by JSON. `MuscleMemory.renderCharts()` (the app's `renderCharts()`) turns each `canvas[data-chart="<id>"]` into a styled chart from `<script type="application/json" id="<id>-data">`, and adds a collapsible accessible data table under it.

**Consumer provides:** Chart.js 4, `chartjs-adapter-date-fns` and `chartjs-plugin-annotation` loaded before the call; a `.chart-box` (`.chart-tall` 300–380px, `.chart-mid` 240–260px, `.chart-short` 200–220px) holding the canvas with `role="img"` and an `aria-label`; and the config:

| Key | Meaning |
|---|---|
| `type` | `"line"` or `"bar"` |
| `datasets[]` | `{label, color, data:[{x:"YYYY-MM-DD", y}]}`; `color` is a series key read from `--c-<key>`; optional `dash`, `points`, `step` |
| `unit` | time unit (`"month"` centres monthly bars mid-month) |
| `xmin`/`xmax`, `yZero`, `yLabel`, `stacked` | axis options |
| `endLabels` / `alignEnd` | value labels at line ends (hidden under 560px) |
| `eras[]`, `eraLabels` | shaded bands in `era-0..4` at 9% alpha |
| `markers[]`, `callouts[]` | dashed marker lines; `warn`-bordered callouts |

**Look (automatic):** lines glow (`toneGlow` shadow at 60%), Overall is 3px with a 22%-to-0 area gradient, others 2px; bars use a 100%-to-72% vertical gradient with `radius-xs` tops; gridlines in `grid`, ticks in `text-muted` at 11px; tooltips on `surface-2`. With no data the chart becomes "No data in this range."

**Don't** set colours in the config; add a `--c-<key>` token instead.
