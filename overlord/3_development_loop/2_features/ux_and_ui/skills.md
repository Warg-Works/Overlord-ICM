# 3.2 UX and UI of the module

For a module with something that a user sees, in a project with an interface. Plan this after the features and before the tasks, so that the tasks can test it.

## Inputs

- **ref**: the style guide, `docs/style-guide.md` (before v0.10 `overlord/docs/ui-ux-plan.md`): the character, colors, type, components, navigation, words, with the values for the code in `docs/style-guide.tokens.json`. How to design: [ui-ux.md](../../../guides/ui-ux.md).
- **work**: the features in `docs/modules/M<n>.md`, the screens that exist already (`docs/pictures/`).

## Process

Write two sections into `docs/modules/M<n>.md`.

### `## User experience`

How it works for the user. For each feature that they see: where they come from, what they want, the steps to it, what they see after each, and how they get back. What happens with nothing there yet, while it loads, when it fails and after a mistake. The way with the keyboard alone, and what a screen reader says at each step ([accessibility](../../../guides/accessibility.md#2-build-it-in)). Count the steps and take away those that help nobody.

### `## User interface`

How it looks. Design each page for itself, from its content and the idea of the style guide: how does this content become a part of the idea? The guide gives values and character, no arrangement, and a picture of a direction is a beginning, not a plan. Before the first screens of a product there are two directions; without them, and without a style guide that the user approved, make them now ([2.5](../../../2_architecture_and_planning/5_ui_and_ux/skills.md), 2).

For each screen: what is most important on it, the arrangement in a wide and a narrow window, its parts and their states (normal, pointed at, focused, selected, disabled, empty, error), what moves, and the exact words on buttons and messages. Something new that another module will need too belongs into the style guide, with a note in the brief.

Make a picture of the main screen with real content, not with placeholders, and from the top to the end: an HTML page through `python3 -B overlord/tooling/ui_preview.py PATH --output modules/M<n>-ui.png`, or the app's own parts. Without `--output` it would replace the picture of the style guide. Open it and look at it as a stranger would: is the next step clear, does everything fit, does it belong to the rest? Does the idea reach the end, or do the lower parts turn into rows of text? Go over its texts and controls as [ui-ux.md](../../../guides/ui-ux.md#before-you-show-a-screen) says. Correct it, save it as `docs/modules/M<n>-ui.png` and link it in the brief.

**What people see already stays**, and keeps its look, unless the user asked for the change. No requirement that an agent proposed is a reason to take something away. When the plan does change the look of something that exists, or takes something away that people see, save a picture of it before and one of the plan as `overlord/docs/look/M<n>-<change>-before.png` and `M<n>-<change>-after.png`: each change has its own two. Whoever approves the plan or the module sees both. Where that is nobody, since it is on `auto`, go on, and note that the user has not seen it: `python3 overlord/tooling/work.py wait --id M<n> --for look --markdown "<what changes>: look/M<n>-<change>-before.png, look/M<n>-<change>-after.png"`. When the page is built, put its real picture in the place of the plan. Name the change and link both pictures in every report until the user has looked; then `--for look --outcome passed --markdown "<their words>"`, and what they don't like goes back or into a repair. Only the release and what goes live wait for that.

Give every feature that the user sees its `look:` states in the roadmap, from the states above ([3.5](../../5_validate_feature/pictures/skills.md)).

## Outputs

`python3 overlord/tooling/work.py module_ui --id=<module>`. A module without anything to see: `--outcome=skipped --markdown="why"`. When the user approves plans, show the picture with the plan. Next: [3.3](../../3_tasks/skills.md).
