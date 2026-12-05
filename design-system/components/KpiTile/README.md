# KpiTile

A label, one big number, and a sub-line. Tiles sit in `.kpis`: 2 columns on phones, 4 from 900px.

**Consumer provides:** `p.kpi-label`, `p.kpi-value` (a number, optionally a `small` unit), `p.kpi-sub` (what it's compared to or which lift), and optionally `p.kpi-more` with up to two runners-up.

**Tone** is set by one class, which colours the value (and, on `.insight`, the label and a glowing 3px left rule):
| Class | Tone | Meaning |
|---|---|---|
| (none) | `text-primary` | plain count |
| `.kpi-now` | `c-overall` | "right now" figures (This month, Daily average) |
| `.insight.kpi-win` | `c-overall` | a win: Biggest gainer |
| `.insight.kpi-pr` | `c-upper` | a win: Recent PRs |
| `.insight.kpi-warn` | `warn` | needs work: Slipping |
| `.insight.kpi-bad` | `era-4` | needs work: Weakest link (value may be a word; it wraps) |

**Do**
- Make each insight say something new, including what to improve, not only wins.
- With no data, show "–" and a short reason in the sub-line ("No lift slipped. Nice.").
- Link the sub-line to the lift or the Muscles page.

**Don't** repeat a number already in the Hero headline.
