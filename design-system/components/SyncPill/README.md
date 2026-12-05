# SyncPill

A neon status light showing when Tonal data was last synced, with four states.

**Consumer provides:** the state class and a short text (`sync.short`), plus the full sentence in `title`.

| State | Class | Tone |
|---|---|---|
| Synced recently | `.sync-ok` | `c-overall` (emerald), pinging dot |
| Older than expected | `.sync-stale` | `warn` (amber) |
| Last attempt errored | `.sync-failed` | `era-4` (rose) |
| No sync yet | `.sync-never` | `c-other` (slate), no ping |

**Do**
- Set `role="status"`. The words carry the state, so the colour is never the only signal.
- Pair stale/failed with a `.banner-warn` explaining what to do.
- The ping animation is off under `prefers-reduced-motion`; keep it that way.

**Don't**
- Don't use it as a button; it is `cursor: default`.
