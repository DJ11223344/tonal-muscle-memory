# RangeBar

The filter panel at the top of every data page: range preset, From/To dates, overlay, score source, Apply, and a note restating the range.

**Consumer provides:** `form.controls.range-bar[data-autosubmit]` with the groups in this order: `.ctl-range`, `.ctl-group-dates`, `.ctl-group-view`, `.ctl-apply`, `.range-note`. `renderCharts()` wires it: editing a date flips the preset to Custom; changing a select or radio submits immediately.

**Layout:** 2 columns on phones (each group full width, Apply full width); from 900px, one row of `minmax(160px,1.2fr) 2fr 2fr auto`. Controls are 40px tall here. Panel styling = Card (`--panel`, `border`, `radius`, `panel-shadow`).

**Do** always restate the effective range in `.range-note`, in plain words.
