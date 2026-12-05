# DataTable

`table.data` in `.table-wrap` (scrolls sideways on phones). Used for Lifts, Workouts and every chart's data view.

**Consumer provides:** headers (sortable ones as links; the sorted one gets `.sorted`), and `td.num` / `th.num` on numeric columns so they right-align with tabular numerals.

**Tokens:** cells 8px 10px, `border` bottom rule, `table` text style; headers in the `eyebrow` style, `text-muted`; row hover `surface-2`. Positive change `.pos` in `highlight`, negative `.neg` in `neg`, always with a sign (+ / −) so colour isn't the only cue.
