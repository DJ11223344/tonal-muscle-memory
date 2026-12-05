# SegmentedControl

Two forms of one pattern: pick one of a few options.

- **`.seg` (form radios):** inside `fieldset.seg-ctl` with a `legend.ctl-label`. The checked option inverts to a `text-primary` fill with `surface-1` ink (16.4:1). Use for a setting that submits with a form (Score: Tonal / Relative).
- **`.seg-tabs` (links):** a `surface-2` track holding `a.seg-btn`; the `.active` one lifts to `surface-1`. Use for a view switch that changes the URL (Week / Month).

**Consumer provides:** the options (2 to 4, short words) and which one is current. Keep real `<input type="radio">`s in `.seg` so keyboard and screen readers work; focus shows a 2px `text-primary` inner outline.
