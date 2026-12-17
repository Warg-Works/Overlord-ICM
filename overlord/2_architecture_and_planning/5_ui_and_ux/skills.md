# 2.5 Style guide

What all screens of the project share: identity, colors, type, parts and navigation. It lives in `docs/style-guide.md`, belongs to the project and can be read without Overlord. The [standard document](../../templates/style-guide.md) gives its sections. Each module plans its own screens later ([3.2](../../3_development_loop/2_features/ux_and_ui/skills.md)), so do not design them here.

## Inputs

- **ref**: [ui-ux.md](../../guides/ui-ux.md): what to avoid. [accessibility.md](../../guides/accessibility.md), part 2: what sections 5 to 9 have to provide.
- **work**: `docs/specification.md` (users, main flows, words), [Scope and Acceptance](../../docs/scope-and-acceptance.md), and the logo, pictures, colors or style guide that the user has.

## Process

When the accepted scope has no visual screens or changes, set `Interface: nonvisual` in the design record and go on. The line describes this release, not the stack: a release without screens is nonvisual even when the stack names a UI library. For a native interface, also read [native](./native/skills.md).

**1. Ask once**, unless the project shows it: “Do you have a logo, colors or a style guide?” and “Light, dark or both?”. When they bring a style guide, also ask: “Is it binding, or an example?”. Without any of it, propose two directions that fit the users and the purpose, each with a picture, and let the user choose.

Choose the base of section 1 with it: a public design system for the platform, whose rules hold where the guide says nothing. Do not invent what it has solved, such as the keys of a menu or the states of a field. What gives the product its own face, such as colors, type and shape, comes from the user's brand.

**2. Make the document** at the level of the specification: `python3 overlord/tooling/work.py style --level=LEVEL`, with `--file=PATH` for a style guide that the user brought. From an example take the brand, and the rest from the base. A binding one is converted, not replaced by taste: every value, rule and file that it names is taken over exactly, and `overlord/docs/style-guide-sources.md` says where each part went. For a PDF write its rows yourself, and look at its pages as pictures too. What it does not say, such as a state, the light theme or the licence of a typeface, is added in its spirit and shown to the user as your addition. Where it fails its own contrast, say so and propose the nearest color that passes; do not change it silently.

**3. Write every open section** and delete its mark. Exact values only. Section 2 names the pairs of colors that meet; the tool computes their contrast. Its tables that begin with “Token” become `docs/style-guide.tokens.json`, the format of the W3C's community group that design programs and build tools read. Never write that file by hand. Code takes its values from it, or from a file made from it.

**4. Show it.** Render one page with the palette, the type and the shared parts in their states, and below it the main screen with real content, built from these values and nothing else: `python3 -B overlord/tooling/ui_preview.py path/to/page.html`. It saves `docs/style-guide.png`, and with `--narrow` `docs/style-guide-narrow.png`. Show them in section 12. For native apps, capture the prototype with the platform's tools. When the task is to create or inspect a 3D model, use real 3D geometry and a usable camera.

Open the picture before review. Is the subject recognizable, is the next action obvious, does everything fit, does it look like the identity that the user has? Fix what you see. If you cannot look at pictures, ask the reviewer to check these points.

**5. Check it:** `python3 overlord/tooling/work.py style` names what is open. Set `Interface: visual` in the design record. The user sees the guide and its picture with the design approval at 2.6.

A project from before v0.10 keeps its `overlord/docs/ui-ux-plan.md` until the user wants the standard document; then convert that plan as their own guide.

## Outputs

`docs/style-guide.md` and `docs/style-guide.png` for a visual interface, or `Interface: nonvisual` in the design record. Next: [2.6](../6_roadmap/skills.md).
