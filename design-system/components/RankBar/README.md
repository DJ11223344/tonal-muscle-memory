# RankBar

The per-muscle ranking on the Muscles page: name, a glowing bar coloured by region, the score, a note. Often led by a Callout.

**Consumer provides:** `ul.rank[aria-label]` of `li` with four spans: name, `.bar` (inner span `width:<pct>%` and `background: var(--c-<region>)`), `.val`, `.note`. Bars are `aria-hidden`; the `.val` number carries the data.

**Layout:** `minmax(90px,140px) 1fr 60px minmax(0,170px)`; under 640px the note drops to its own line.

**Callout:** `p.callout` with a 3px `warn` left rule on `warn-bg`, one sentence with the key fact in `strong`. This is the only left-rule panel besides insight KPIs.
