# 4.2 Define high-level architecture

Design the smallest set of modules and data flows that satisfies scope. Load `architecture-planning` as needed.

Honor a user-selected or existing stack. If none is selected, pass applicable `stack_needs` to `overlord_work propose_stack`:

- `script` for a simple script or command-line tool.
- `web_ui` for a website or web UI.
- `desktop_ui` for a straightforward desktop UI.
- `native` for compute-heavy or resource-sensitive native work.
- `backend_api` for an application backend.
- `relational_db` for relational storage.

Match every user-facing screen, form or navigation control to a UI category, alongside any backend or storage.

Use the [default technologies](../../tooling/stack-defaults.json) for the chosen categories. Review the stack in the [Design Record](../../docs/design-record.md) before confirming it in [Project Info](../../tooling/info.md#project-info).

Continue to [4.3 Define low-level architecture](../3_low_level_architecture/skills.md).
