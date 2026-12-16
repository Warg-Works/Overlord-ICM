# 2.5 Style guide

What all screens of the project share: direction, colors, type, parts and navigation. Each module plans its own screens later ([3.2](../../3_development_loop/2_features/ux_and_ui/skills.md)), so do not design them here.

## Inputs

- **work**: [Scope and Acceptance](../../docs/scope-and-acceptance.md), flows in the [Design Record](../../docs/design-record.md).

## Process

Use the accepted scope. When it contains no visual screens or changes, set `Interface: nonvisual` in the design record. The line describes this release, not the stack: a release without screens is nonvisual even when the stack names a UI library. For a native interface, also read [native](./native/skills.md).

For a visual interface, also follow [ui-ux.md](../../guides/ui-ux.md). Save `overlord/docs/ui-ux-plan.md` with these exact `##` headings:

- **User journeys**. Name the users and their top tasks. Trace entry, actions, outcome, and recovery. Link requirement IDs.
- **Navigation and shared parts**. The main areas and how the user moves between them, the frame around every screen, and the parts that all modules use (buttons, fields, lists, dialogs, messages) with their states: normal, pointed at, focused, disabled, empty, loading, error. Narrow and wide layouts, or the smallest and the usual window size.
- **Visual system**. Choose a visual direction tied to the product. Give the palette with exact values and what each color is for, in light and dark when both exist, then type, sizes, spacing, corners, icons and real imagery or assets. Start from the colors, logo or style guide that the user has. Link relevant references and state what to borrow.
- **Accessibility**. Specify keyboard path, focus order and return, control labels, target size, readable contrast and resizing. Include platform conventions that affect the tasks.
- **Acceptance**. Describe what a reviewer should see and be able to do at each target size, including the main keyboard path and a failure recovery.

Render one page with the palette, the type and the shared parts in their states, and below it the main screen with representative content. Keep the product's main subject visible and its primary controls nearby. When the task is to create or inspect a 3D model, prototype the subject with real 3D geometry and a usable camera. Carry that scene into implementation and use a capture from the running scene for review.

For an HTML prototype, call `overlord_ui_preview` with its `path`, or run `python3 -B overlord/tooling/ui_preview.py path/to/mockup.html`. Use `narrow:true` or `--narrow` for a second viewport. For native apps, capture the prototype with the platform's tools. Save the primary capture as `overlord/docs/ui-ux-preview.png` and embed it with descriptive alt text.

Open the capture before review. Check that the subject is recognizable, the next action is obvious, and content and controls fit at the planned sizes. Fix what you observe. If image inspection is unavailable, send the actual capture to the reviewer and ask them to check those points.

Run `python3 -B overlord/tooling/ui_plan.py` to check the review files. Set `Interface: visual` in the design record. Review the actual preview and plan with the design approval at 2.6.

## Outputs

`overlord/docs/ui-ux-plan.md` and `overlord/docs/ui-ux-preview.png` for a visual interface, or `Interface: nonvisual` in the design record. Next: [2.6](../6_roadmap/skills.md).
