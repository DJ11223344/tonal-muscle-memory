# TopBar

The sticky app header: logo lockup, main nav, Relative-score profile (sex + bodyweight), sync pill and (under 940px) a Menu button that folds the nav and profile into a drawer.

**Consumer provides:** the nav links (mark the current one `.nav-link.active`), the sync state (see SyncPill), the profile form values (sex + bodyweight), and, once the DOM is ready, `MuscleMemory.wireNav()` (adds `.js` to `<html>` and wires the toggle, Escape and outside-click close) and `MuscleMemory.wireProfile()` (auto-saves the profile).

**Auto-save.** The profile has no Save button. `wireProfile(root?, delayMs = 1000)` submits the form when Sex changes, 1 second after the last Bodyweight keystroke, or at once on Enter or blur. Invalid or unchanged values never submit. While the request is in flight the form gets `aria-busy="true"` and dims. The server redirects back to the current page, so the metrics refresh.

**Structure**
- `header.topbar` > `a.brand` (inline arm-flex SVG with its own `linearGradient` from `--c-overall` to `--c-upper`, then `.brand-text`: `.brand-name` = `.brand-tonal` "Tonal" + `.brand-sep` " - " + `.brand-mm` "Muscle Memory", and `.brand-tag`).
- `div.nav-menu#main-nav` holding `nav.nav` of `a.nav-link`, then `form.profile` with FormControls: Sex select and Bodyweight (lb) number (see FormControls). No submit button.
- `.sync-pill`, then `button.nav-toggle[aria-controls=main-nav][aria-expanded]`.

**Layout**
- 1400px and up: one row. Brand, nav links, a 1px `border` divider, the profile with labels inline beside their fields, then the sync pill on the right.
- 940–1399px: brand and sync pill on the first row; nav links left and profile right on a full-width second row.
- Under 940px: the Menu drawer holds the nav links, a divider, then the profile with stacked labels in two columns.

**Do**
- Keep the bar at `rgba(6,10,20,.78)` with `backdrop-filter: blur(10px)` so the page glows show through.
- Show exactly one `.active` link; it gets `nav-active-glow` (emerald underline), or a 3px left bar in the mobile drawer.
- Mobile nav links and the drawer profile fields are 44px tall touch targets.
- Keep `.profile` compact on desktop (narrow fields, inline labels) so it lines up with the nav links.

**Don't**
- Don't recolour the logo flat; it is always the emerald-to-sky gradient.
- Don't put RangeBar filters (date range, overlay, score toggle) in the top bar; those stay in the RangeBar.
