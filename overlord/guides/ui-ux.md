# UI and UX

For the [style guide](../2_architecture_and_planning/5_ui_and_ux/skills.md) and the [screens of a module](../3_development_loop/2_features/ux_and_ui/skills.md), in every kind of interface. Base the picture on priority tasks and realistic content. Review it at the planned sizes. Check that the main action is obvious, controls stay near the area they affect, important help appears when needed, and the user can recover from mistakes.

## A design with character

- **One idea carries it.** It comes from the subject, the place, the name or the users, so that it would fit no other product. A stranger remembers it.
- **It reaches the end.** Look at the whole page, not only the first screen. Each part gets the form that fits its content: names, prices, a way to somewhere and questions are different things. Where several parts in a row are a heading with rows of text, design them again.
- **Names and headings have a typeface of their own**, chosen for the idea and kept as a file of the project: a system font is another one on every computer. Running text can take it, and a tool that should look like its system.
- **Own pictures.** Without pictures from the user make them: SVG drawings, patterns, large type, or the picture tool of your harness when it has one. Never an empty frame.
- **A site** has to make somebody want something. It may be large, colorful and surprising.
- **A tool with many controls** has to help with the work for hours. Its character lies in type, color, density, icons, words and how fast it answers. The work gets the room; drawings fit where there is no work yet, such as an empty screen or the first start.

## Before you show a screen

Go over every text and every control on it:

1. **Once.** Is it said or offered somewhere else already, also in the title, in a neighbour such as a terminal, or on the next screen? Keep the one place where it is needed.
2. **Needed.** Does it change what the user decides or does next? If not, it goes.
3. **Together and alike.** Settings of one kind stand side by side, with the same kind of control and the same words for the same choices. Two approvals are never a button here and a list there.
4. **Short.** A label has one to three words, the usual ones: “Agent handoff: Auto, Need approval”, not “Passing the work on: Ask me with one click, By itself”. A sentence only where a word could be misunderstood.
5. **Set for its place.** A fact of the brief stays true, and its form follows the picture: in “Friday, 9 pm” the comma goes when each has a line of its own.

## Firm

- Everything can be read: [contrast and size](accessibility.md#2-build-it-in), also on a picture.
- Everything works with the keyboard alone and on a phone, where the product runs there. Less motion in the system's settings is respected.
- No invented facts, numbers, customers or quotes, and no filler or hype such as “quite”, “real”, “epic” and “awesome”.
- No control that does nothing, and no sign that something is live, such as a pulsing dot, when it is not.

## Don't overdo

All of this is good in its place. The picture decides, not this list. Leave none of it out only to be safe.

| | Good | Too much |
|---|---|---|
| Color gradients | A sky, light, depth, one strong surface | On every surface, or in place of an idea |
| Shadows | Something lies above the rest, or paper on paper | Under everything |
| Movement | It shows what happened, or one large moment that belongs to the idea | Everything slides in, or one has to wait for it |
| Cards, borders, rounded corners | Things of one kind that are compared, picked or moved | Each paragraph in a box, boxes in boxes, a colored edge on every card |
| Dividers | Long tables and lists | Between things that space separates already |
| Color pairs that one sees often, such as cream with orange or purple with cyan | They come from the subject or the brand | They are there because nobody chose |
| Capitals, italics, unusual typefaces | A name, a poster, a short heading | Whole sentences, small text, several at once |
| Big pictures | They show the thing itself, or make somebody want it | They push away what people came for |
| Tags, labels above headings, numbers, arrows, icons | They say something that the words don't | Decoration beside words that say it already |
| Diagrams, dithering, ASCII art | They explain, or belong to the style | A sentence would be clearer |

## Consider when useful

Choose the patterns that address a real user need and fit the platform.

- **Loading and freshness** — Use layout-matched skeleton loaders, BlurHash image placeholders, pre-rendering, or stale-while-revalidate when they improve perceived speed.
- **Actions and recovery** — Use optimistic updates where failures can be rolled back, undo toasts for reversible actions, and idempotency keys for writes that may be retried.
- **Navigation and motion** — Consider a command menu, contextual shortcut hints, view transitions, swipe-to-dismiss sheets, interruptible animations, and predictive back on supported platforms.
- **Mobile and accessibility** — Use hit slop to make small targets easier to tap, respect safe-area insets, and support one-time code autofill where applicable.
- **Type and shape** — Use tabular numbers for aligned or changing figures, balanced headlines for multiline titles, and continuous corners where they fit the design.
