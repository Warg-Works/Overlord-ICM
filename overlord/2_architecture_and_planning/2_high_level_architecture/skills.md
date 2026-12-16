# 2.2 Define high-level architecture

## Inputs

- **work**: [Scope and Acceptance](../../docs/scope-and-acceptance.md), flows in the [Design Record](../../docs/design-record.md).

## Process

Design the smallest set of modules and data flows that satisfies scope. Follow [architecture.md](../../guides/architecture.md): find the few hard parts, propose the plain option and at most two [patterns](../../guides/patterns.md) for each, let a second agent argue against it once, and decide. For an engine, simulation, library or command-line tool in a compiled language, also read [native](./native/skills.md).

Honor a user-selected or existing stack. If none is selected, pass applicable `stack_needs` to `overlord_work propose_stack`:

- `script` for a simple script or command-line tool.
- `web_ui` for a website or web UI.
- `desktop_ui` for a straightforward desktop UI.
- `native` for compute-heavy or resource-sensitive native work.
- `backend_api` for an application backend.
- `relational_db` for relational storage.

Match every user-facing screen, form or navigation control to a UI category, alongside any backend or storage.

Use the [default technologies](../../tooling/stack-defaults.json) for the chosen categories. Keep three lists in the Design Record, and write “None” where there is nothing:

- `## Patterns`: the table from [architecture.md](../../guides/architecture.md), with the plain option that was rejected and why.
- `## Decisions`: each choice that would be costly to reverse. What was chosen, why, the best alternative that was rejected, and when to look at it again.
- `## Assumptions`: what the design takes for granted, such as a graphics API or one user at a time, and what happens if it is wrong.

Review the stack in the [Design Record](../../docs/design-record.md) before confirming it in [Project Info](../../tooling/info.md#project-info).

## Outputs

Stack in the [Design Record](../../docs/design-record.md) and [Project Info](../../tooling/info.md#project-info). Next: [2.3](../3_modules_and_interfaces/skills.md).
