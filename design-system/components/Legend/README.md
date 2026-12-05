# Legend

The series key that sits in a card head, right of the h2, above a Chart.

**Consumer provides:** `ul.legend[aria-label]` of `li` > `span.swatch.sw-<series>` + label, in the same order as the datasets.

**Series swatches:** `sw-overall`, `sw-upper`, `sw-lower`, `sw-core` (add `.sw-dash` for Core, matching its dashed line), `sw-coach`, `sw-free`, `sw-custom`, `sw-other`.

**Do** keep labels to one or two words in `text-secondary`. Series hues (emerald, sky, violet, amber) are spread around the wheel so they hold up with red-green colour blindness; Overall is also thickest and Core is dashed, so colour is never the only cue.
