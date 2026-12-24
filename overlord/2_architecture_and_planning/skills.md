# Stage 2: Architecture and Planning

Write part 2 of the [specification](../guides/specification.md): how it is built. Then order the work, and set up a runnable project.

1. [2.1 Map the main user flows](./1_user_flows/skills.md)
2. [2.2 Define high-level architecture](./2_high_level_architecture/skills.md)
3. [2.3 Define modules and interfaces](./3_modules_and_interfaces/skills.md)
4. [2.4 Define APIs and schemas](./4_api_and_schemas/skills.md)
5. [2.5 Write the style guide](./5_ui_and_ux/skills.md)
6. [2.6 Build the roadmap](./6_roadmap/skills.md)
7. [2.7 Set up the project](./7_set_up_project/skills.md)

2.1 to 2.6 can belong to different models: the architecture, the style guide, the roadmap. `resume` says so. Finish what comes before, save the design so far and go to that step with `python3 overlord/tooling/work.py design_step --step 2.5 --markdown-file PATH`, then [hand over](../agent.md#handoff). Where [assignments.md](../_config/assignments.md) names no harness, one session does everything and goes straight to `save_design`. Leave the look to 2.5: whoever plans before it writes down only what the user said about it.

In a later release (session type `Next Release`), write a Design Record for this release only. Link earlier ones (`docs/releases/v<version>/design-record.md`) where this release builds on them; do not copy them. What exists already is in the [architecture graph](../tooling/graph.md) and its component pages. Extend the graph and roadmap, and keep what earlier releases built.

The design has one home: the specification, for the whole product and for good. The [Design Record](../docs/design-record.md) holds only what concerns this release: `Interface: visual` or `nonvisual`, the stack, the entry point and launch command, which sections of the specification are new or changed, and the table `## Patterns` with `## Decisions` and `## Assumptions` as links to sections 11 and 15. Do not write anything twice. A project from before v0.10 without a specification keeps the whole design in the Design Record.

Exit: `approve design`, then a passing 2.7 startup check. Then start [Stage 3](../3_development_loop/skills.md).
