# Hero

The Overview headline: a range chip, a two-tone sentence, and the glowing score card.

**Consumer provides:** the range text for the eyebrow chip, the headline parts, and the score with its change.

**Headline formula:** `<span> on Tonal: <n> Workouts, <n> lbs & <n> Eras`.
- `.hl-lead` (the span) in `text-primary`; `.hl` (the facts) in the emerald-to-sky gradient (`--grad-hl`).
- Span uses the largest unit that reads well: "1.4 Years" (one decimal), "3 Months", "12 Days".
- Drop "& n Eras" when no eras overlap the range; use singulars ("1 Workout").

**Score card:** `score-glow` halo, `c-overall` 50% border, the number in `score-big` with the `score-top` to `c-overall` gradient. Right-aligned on desktop, full width and left-aligned under 640px.

**Don't** put more than one score card on a page; it is the page's single focal point.
