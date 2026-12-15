# 2.5 Design the UI and UX

## Inputs

- **work**: [Scope and Acceptance](../../docs/scope-and-acceptance.md), flows in the [Design Record](../../docs/design-record.md).

## Process

Use the accepted scope. When it contains no visual screens or changes, set `Interface: nonvisual` in the design record. The line describes this release, not the stack: a release without screens is nonvisual even when the stack names a UI library. For a native interface, also read [native](./native/skills.md).

For a visual interface, load `ui-ux` when available. Save `overlord/docs/ui-ux-plan.md` with these exact `##` headings:

- **User journeys**. Name the users and their top tasks. Trace entry, actions, outcome, and recovery. Link requirement IDs.
- **Screens and states**. For each key screen, specify layout, primary action, navigation, and applicable empty, loading, success, error, and disabled states. Specify narrow and wide layouts or the smallest and typical desktop window sizes.
- **Visual system**. Choose a visual direction tied to the product. Specify type, color roles, spacing, components, and real imagery or assets where useful. Link relevant references and state what to borrow.
- **Accessibility**. Specify keyboard path, focus order and return, control labels, target size, readable contrast and resizing. Include platform conventions that affect the tasks.
- **Acceptance**. Describe what a reviewer should see and be able to do at each target size, including the main keyboard path and a failure recovery.

Render the key screens and states with representative content. Keep the product's main subject visible and its primary controls nearby. When the task is to create or inspect a 3D model, prototype the subject with real 3D geometry and a usable camera. Carry that scene into implementation and use a capture from the running scene for review.

For an HTML prototype, call `overlord_ui_preview` with its `path`, or run `python3 -B overlord/tooling/ui_preview.py path/to/mockup.html`. Use `narrow:true` or `--narrow` for a second viewport. For native apps, capture the prototype with the platform's tools. Save the primary capture as `overlord/docs/ui-ux-preview.png` and embed it with descriptive alt text.

Open the capture before review. Check that the subject is recognizable, the next action is obvious, and content and controls fit at the planned sizes. Fix what you observe. If image inspection is unavailable, send the actual capture to the reviewer and ask them to check those points.

Run `python3 -B overlord/tooling/ui_plan.py` to check the review files. Set `Interface: visual` in the design record. Review the actual preview and plan with the design approval at 2.6.

## Outputs

`overlord/docs/ui-ux-plan.md` and `overlord/docs/ui-ux-preview.png` for a visual interface, or `Interface: nonvisual` in the design record. Next: [2.6](../6_roadmap/skills.md).
