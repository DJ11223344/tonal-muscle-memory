# EraCard

One card per training era (a phase that starts at a marker with "Starts an era" ticked), in `.era-grid` (auto-fit, 220px min).

**Consumer provides:** `article.era-card.era-<i % 5>` with an eyebrow ("Era n · Mon YY – Mon YY" or "– present"), an `h3` era name, a `.pill` (workouts · volume) and a muted before → after score line.

**Colour:** `era-0..4` cycle (sky, violet, emerald, amber, rose). The same colour shades that era's band on every chart, and tints the card's glowing 3px top bar, eyebrow and pill (14%). Keep card order and chart order the same so colours match.
