# Stage 2: Architecture and Planning

Turn the confirmed scope into an approved design and roadmap, then set up a runnable project.

1. [2.1 Map the main user flows](./1_user_flows/skills.md)
2. [2.2 Define high-level architecture](./2_high_level_architecture/skills.md)
3. [2.3 Define modules and interfaces](./3_modules_and_interfaces/skills.md)
4. [2.4 Define APIs and schemas](./4_api_and_schemas/skills.md)
5. [2.5 Write the style guide](./5_ui_and_ux/skills.md)
6. [2.6 Build the roadmap](./6_roadmap/skills.md)
7. [2.7 Set up the project](./7_set_up_project/skills.md)

2.1 to 2.6 can belong to different models: the architecture, the style guide, the roadmap. `resume` says so. Finish what comes before, save the design so far and go to that step with `python3 overlord/tooling/work.py design_step --step 2.5 --markdown-file PATH`, then [hand over](../agent.md#handoff). When one model does everything, go straight to `save_design`.

In a later release (session type `Next Release`), write a Design Record for this release only. Link earlier ones (`docs/releases/v<RELEASE>.<MILESTONE>/design-record.md`) where this release builds on them; do not copy them. What exists already is in the [architecture graph](../tooling/graph.md) and its component pages. Extend the graph and roadmap, and keep what earlier releases built.

Exit: `approve design`, then a passing 2.7 startup check. Then start [Stage 3](../3_development_loop/skills.md).
