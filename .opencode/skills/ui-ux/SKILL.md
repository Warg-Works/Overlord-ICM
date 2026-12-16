---
name: ui-ux
description: "Plan and visually review screen layouts, task flows, interaction states, and accessibility for graphical apps."
opencode/autoinvoke: false
---
# UI/UX

Use [Overlord’s visual planning step](../../../overlord/2_architecture_and_planning/5_ui_and_ux/skills.md) when available. Base the preview on priority tasks and realistic content. Review it at the planned sizes. Check that the main action is obvious, controls stay near the area they affect, important help appears when needed, and the user can recover from mistakes.

## Do not

- Add tags, pills, or eyebrow labels that give users no information or control.
- Repeat information, ramble, or explain what the interface already makes clear. Keep UI descriptions and subtitles short. Avoid all-caps subtitles and periods in titles.
- Invent statistics or copy that presents unverified claims as fact. Avoid filler and hype words such as “quite,” “real,” “epic,” and “awesome.”
- Overuse italics for emphasis, Instrument Serif, or monospace fonts. Avoid mixing several text shades or opacities within the same message.
- Add numbering without a meaningful order. Avoid decorating labels with leading numbers such as `1)`, bullet separators, code-style breadcrumbs, or arrows.
- Use colors, icons, accents, or highlights without a clear meaning. Avoid arbitrary icons and inconsistent color themes.
- Overuse gradients, especially purple, cyan, or orange backgrounds. Avoid defaulting to cream with orange accents.
- Overuse dividers, nested bordered containers, rounded borders, squircles, or buttons with two clipped corners.
- Turn everything into a card. Avoid stacking content in one crowded card or giving every card a colored accent or left border.
- Add diagrams where text or a list would be clearer. Use dithering or ASCII art only when it fits the interface’s style.
- Add pulsing dots without a meaningful live status, especially in green, cyan, orange, or red.
- Overdesign simple interactions or rely on generic, overused UI templates.

## Consider when useful

Choose the patterns that address a real user need and fit the platform.

- **Loading and freshness** — Use layout-matched skeleton loaders, BlurHash image placeholders, pre-rendering, or stale-while-revalidate when they improve perceived speed.
- **Actions and recovery** — Use optimistic updates where failures can be rolled back, undo toasts for reversible actions, and idempotency keys for writes that may be retried.
- **Navigation and motion** — Consider a command menu, contextual shortcut hints, view transitions, swipe-to-dismiss sheets, interruptible animations, and predictive back on supported platforms.
- **Mobile and accessibility** — Use hit slop to make small targets easier to tap, respect safe-area insets, and support one-time code autofill where applicable.
- **Type and shape** — Use tabular numbers for aligned or changing figures, balanced headlines for multiline titles, and continuous corners where they fit the design.
