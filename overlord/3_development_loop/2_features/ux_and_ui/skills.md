# 3.2 UX and UI of the module

For a module with something that a user sees, in a project with an interface. Plan this after the features and before the tasks, so that the tasks can test it.

## Inputs

- **ref**: the style guide, `docs/style-guide.md` (before v0.10 `overlord/docs/ui-ux-plan.md`): colors, type, components, navigation, words, with the values for the code in `docs/style-guide.tokens.json`. When there is none yet, make it first ([2.5](../../../2_architecture_and_planning/5_ui_and_ux/skills.md)). What to avoid: [ui-ux.md](../../../guides/ui-ux.md).
- **work**: the features in `docs/modules/M<n>.md`, the screens that exist already (`docs/pictures/`).

## Process

Write two sections into `docs/modules/M<n>.md`.

### `## User experience`

How it works for the user. For each feature that they see: where they come from, what they want, the steps to it, what they see after each, and how they get back. What happens with nothing there yet, while it loads, when it fails and after a mistake. The way with the keyboard alone, and what a screen reader says at each step ([accessibility](../../../guides/accessibility.md#2-build-it-in)). Count the steps and take away those that help nobody.

### `## User interface`

How it looks. For each screen: what is most important on it, the layout in a wide and a narrow window, its parts and their states (normal, pointed at, focused, selected, disabled, empty, error), and the exact words on buttons and messages. Use the colors, sizes and parts of the style guide. Something new that another module will need too belongs into the style guide, with a note in the brief.

Make a picture of the main screen with real content, not with placeholders: an HTML page through `python3 -B overlord/tooling/ui_preview.py PATH --output modules/M<n>-ui.png`, or the app's own parts. Without `--output` it would replace the picture of the style guide. Open it and look at it as a stranger would: is the next step clear, does everything fit, does it belong to the rest of the app? Go over its texts and controls as [ui-ux.md](../../../guides/ui-ux.md#before-you-show-a-screen) says. Correct it, save it as `docs/modules/M<n>-ui.png` and link it in the brief.

Give every feature that the user sees its `look:` states in the roadmap, from the states above ([3.5](../../5_validate_feature/pictures/skills.md)).

## Outputs

`python3 overlord/tooling/work.py module_ui --id=<module>`. A module without anything to see: `--outcome=skipped --markdown="why"`. When the user approves plans, show the picture with the plan. Next: [3.3](../../3_tasks/skills.md).
