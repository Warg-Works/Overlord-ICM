# 2.5 Style guide

What all screens of the project share: its character, and exact values for colors, type, spacing and the states of shared parts. It lives in `docs/style-guide.md`, belongs to the project and can be read without Overlord. The [standard document](../../templates/style-guide.md) gives its sections. It is text. Each module designs its own pages later, from their content ([3.2](../../3_development_loop/2_features/ux_and_ui/skills.md)), and copies none from here.

The look is decided here and not before. What an earlier step wrote about it counts only when the user said it.

## Inputs

- **ref**: [ui-ux.md](../../guides/ui-ux.md): what gives a design character, what is firm, and what is easily overdone. [Build it in](../../guides/accessibility.md#2-build-it-in): what sections 5 to 9 have to provide.
- **work**: `docs/specification.md` (users, main flows, words), and the logo, pictures, colors or style guide that the user has.

## Process

A release whose modules build screens is visual and makes the style guide now. When this release has no visual screens or changes, set `Interface: nonvisual` in the design record and go on, also when the stack names a UI library. When the first screens come in a later milestone, write below that line which one: its release makes the guide. For a native interface, also read [native](./native/skills.md).

**1. Ask once**, unless the project shows it: “How should it feel, and what do you like that exists already?”, “Do you have a logo, colors or a style guide?” and “Light, dark or both?”. When they bring a style guide, also ask: “Is it binding, or an example?”. What exists already keeps its look unless the user asked for a new one: write that look down, leave out 2, and say in the design record, below `Interface: visual`, by what it is given, such as `Look: given by the pages that exist`.

**2. Draw two directions** before anything else is written, as pictures of the real main page with its real content, from the top to the end. They are really different: in the idea, the arrangement and the manner of drawing, not only in the colors. Make both as good as you can, as [ui-ux.md](../../guides/ui-ux.md#a-design-with-character) says. Of a tool, or any view with a long list or many controls, draw the main screen in the middle of its work, where the two differ in arrangement, density, type and color, and draw it again in the smallest real window that the requirements name (`--width`, `--height`): once at rest, `direction-a-rest.png`, and once with something open, `direction-a-open.png`. With a binding style guide both keep its values. For a site that has to win people say of each what moves in this idea, on the screen and over time, and let the HTML of at least the chosen one show it, since a picture cannot. Leave movement out only for a reason in the content, not to be safe. With less motion set in the system it stands still.

Draw them as HTML in `overlord/docs/look/`, then `python3 -B overlord/tooling/ui_preview.py overlord/docs/look/direction-a.html --output look/direction-a.png`, and the same for `b`. Open both and look at them as [ui-ux.md](../../guides/ui-ux.md#before-you-show-a-screen) says. Take the one that you recommend and write it into the design record, below `Interface: visual`: `Look: direction a, <why>`. The user chooses at [2.6](../6_roadmap/skills.md), after somebody who did not draw them has looked. A session that holds both roles does that look now and lets them choose before it goes on. When 2.6 is on `auto`, your choice stands: tell the user which one and why. Overlord notes that they have to see it before anything goes live. Both stay there, where the user finds them. They show a look and are no plan of the page.

**3. Make the document** at the level of the specification: `python3 overlord/tooling/work.py style --level=LEVEL`, with `--file=PATH` for a style guide that the user brought. From an example take the brand. A binding one is converted, not replaced by taste: every value, rule and file that it names is taken over exactly, and `overlord/docs/style-guide-sources.md` says where each part went. For a PDF write its rows yourself, and look at its pages as pictures too. What it does not say, such as a state, the light theme or the licence of a typeface, is added in its spirit and shown to the user as your addition. Where it fails its own contrast, say so and propose the nearest color that passes; do not change it silently.

**4. Write every open section** from that direction, and delete its mark. First what the design is, then where it would be too much. Forbid only what is [firm](../../guides/ui-ux.md#firm). An application with many controls takes a public design system as its base and does not invent again what that has solved, such as the keys of a menu or the states of a field; what gives it its own face still comes from the direction.

The tables that begin with “Token” become `docs/style-guide.tokens.json`, the format of the W3C's community group that design programs and build tools read. Never write that file by hand. Code takes its values from it, or from a file made from it.

**5. Check it:** `python3 overlord/tooling/work.py style` names what is open. To check contrast and states with your eyes, render the colors, the type and the shared parts on one sheet, without a page: `ui_preview.py` saves it as `docs/style-guide.png`. For native apps, capture the prototype with the platform's tools. When the task is to create or inspect a 3D model, use real 3D geometry and a usable camera. If you cannot look at pictures, let somebody look who can.

Set `Interface: visual` in the design record. The user sees the guide and both directions with the design approval at 2.6.

A project from before v0.10 keeps its `overlord/docs/ui-ux-plan.md` until the user wants the standard document; then convert that plan as their own guide.

## Outputs

`docs/style-guide.md` and the two pictures in `overlord/docs/look/` for a visual interface, or `Interface: nonvisual` in the design record. Next: [2.6](../6_roadmap/skills.md).
