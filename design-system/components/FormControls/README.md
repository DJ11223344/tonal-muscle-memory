# FormControls

Selects, date/text/number inputs, checkboxes and the inline error, all at 36px (40px inside the RangeBar).

**Consumer provides:** a `label.ctl` wrapping `span.ctl-label` + the control, so every field has a visible label. Lay fields out in `.form-grid` (auto-fit, 180px min) or `.controls`.

**Tokens:** `surface-1` fill, `border` hairline, `radius-md`, `text-primary` value; the label is the `kpi-label` style in `text-muted`. Focus is 2px solid `highlight`. Checkboxes use `accent-color: var(--c-accent)` at 18px.

**Errors:** `.error` in `danger-text` on a 8% tint with a 35% border. Say what to fix, in one line.

**Don't** rely on the 1.3:1 `border` to show where a field is; the label and the `surface-1` fill do that work.
