# Logos

`muscle-memory-mark.svg`: the flexed-arm mark ("arm-flex" from Material Design Icons, Apache License 2.0), filled with a fixed linear gradient from `#2ee6a6` (`c-overall`) at bottom-left to `#38bdf8` (`c-upper`) at top-right. Use it as the favicon and anywhere the mark appears as an image.

- It is the one logo: there is no separate wordmark file. The wordmark is live text (see TopBar: "Tonal - Muscle Memory", with "Muscle Memory" in the same gradient).
- In the app's top bar the same path is inlined so its gradient stops can read `var(--c-overall)` / `var(--c-upper)`, with a 6px emerald `drop-shadow` glow. Reuse that inline version in UI; use this file for `<img>`, favicons and exports.
- Place it on `bg` or `surface-1` only. Never flatten it to one colour, recolour it, or put it on a light ground.
