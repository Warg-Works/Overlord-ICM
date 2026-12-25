# 3.5 Look at what was built

For a feature with `| look: <states>` in the roadmap. A passing test does not say that a screen looks right. You do, with your own eyes.

## Take the pictures

A test of the feature opens the real program, brings it into each state and saves `overlord/docs/pictures/<feature>/<state>.png`, such as `M2.3/dark.png`. Use realistic content: long names, many rows, an empty list. Take a page that scrolls whole, and its first window too: a long picture is shrunk when somebody opens it. The feature's check has to run this test, so the pictures are always from the code that is checked. Git ignores them.

- **Website or web app**: Playwright, as a development dependency of the project. With `channel: "msedge"` or `"chrome"` it uses the installed browser and downloads none. `page.screenshot({ path, fullPage: true })`, `page.setViewportSize(...)` for a small window, `colorScheme: "dark"` for the dark look.
- **Tauri**: its pages in a browser through the development server, and the app itself through `tauri-driver` (not on macOS).
- **Electron**: Playwright's `_electron.launch({ args: ["."] })`, then the same on its first window.
- **Any other program**: its own way to save a frame, or a picture test that the project has already. A program without any gets a command for it. Do not take a picture of the whole desktop: it can show private things of the user.

Wait for what the state shows, never for a fixed time. Turn animations off for the picture. What moves gets a test that it happens once, ends, and stands still with less motion switched on; one that repeats, what the style guide says of it. No test holds a movement to exact places or times, which a designer still changes, and no other test demands that nothing moves.

## Look

Open every picture itself with your image tool, not only its name or size. Compare it with the style guide (`docs/style-guide.md`, before v0.10 `overlord/docs/ui-ux-plan.md`) and `## User interface` in the brief, and ask:

1. Is it clear at a glance what this is, and what to do next?
2. Is anything cut off, overlapping, empty, misaligned or crowded? Does long text fit?
3. Can everything be read, in the light and the dark look?
4. Does it still work in the small window?
5. Read every word. Is each text and control said once, needed, with its like, short and set for its place ([ui-ux.md](../../../guides/ui-ux.md#before-you-show-a-screen))?
6. Does it look good? Does it have the character and the idea of the style guide, from the top to the end?
7. Is anything on it dull or generic, so that it could stand in any other product? In a tool: does it look cared for, and leave the room to the work?
8. Where section 9 of the style guide names a movement: does somebody who uses the program see it, from its beginning to its end? Answer from a row of pictures while the page scrolls at the pace of a visitor, or while the program is used, with animations on, and not from the tests. A scene that is nearly done before one looks at it begins too early.

Let 6 and 7 be answered by somebody who did not make it: a sub-agent that gets the pictures, the style guide and these questions, and nothing else; without sub-agents answer them yourself, last and from the pictures alone. What they find counts like every other finding. What concerns a later feature goes to that feature in the module's plan, where its builder reads it.

Repair what you find and run the check again. Then write in a file what you saw and what you changed, one line for each state, and record it: `python3 overlord/tooling/work.py look --id=<feature> --markdown-file=PATH`. Gate the feature. New pictures after a later change need another look. Equal ones do not.

If you cannot see pictures, say so. Hand the step to a harness that can, or ask the user to look at them, and write down what they said.
