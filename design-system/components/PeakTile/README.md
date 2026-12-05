# PeakTile

A linked tile for a lift's best e1RM in range, in `.peak-grid` (auto-fill, 170px min).

**Consumer provides:** `a.peak` to the lift page, with `.peak-name`, `.peak-val` (the e1RM to one decimal + `lb`) and a muted line showing the set behind it as `weight × reps = e1RM` (e.g. `21 × 15 = 32.1`). When the lift is below its all-time best, append ` · 94% of best`. Never show a bare "At peak": the number is the point.

**Tokens:** 2.5% white fill, `border`, `radius-lg`; value in `peak-value` style, `c-upper`. Hover: `c-upper` border and `peak-hover-glow`.
