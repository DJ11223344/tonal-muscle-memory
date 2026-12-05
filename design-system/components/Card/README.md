# Card

The base panel. Everything on a page sits in a card, a KPI tile, or the hero.

**Consumer provides:** a `section.card` with a `.card-head` (an `h2` plus an optional `p.muted` explanation or a control on the right), then content.

**Tokens:** background `--panel` (a faint white sheen over `surface-1`), 1px `border`, `radius` (14px), `panel-shadow`; padding 20px 22px (14px on phones).

**Variants**
- `.card-head.sub`: a second heading (h3) inside the same card, 18px above.
- `.card.empty`: centred empty state: an `h1` that says what's missing and a `p` that says how to get it (often with a `code` command).
- `.hint.card`: a one-line instructional card in `text-secondary`.

**Don't** nest cards, or add a coloured left border (only Callout and insight KPIs carry a side rule).
