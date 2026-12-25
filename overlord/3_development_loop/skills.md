# Stage 3: Development Loop

Build the project one module at a time, gated by the [roadmap](../docs/roadmap.md).

For the next unticked module: finalize its plan (3.1), write its features (3.2), its [UX and UI](./2_features/ux_and_ui/skills.md) if users see something of it, and its tasks (3.3), then build each task test-first (3.4). When a feature's tasks are ticked, validate the feature (3.5). When all features are ticked, have the quality check done, write the documentation, run the tests that its changes affect and let fresh eyes review it (3.6). Show the user the module and let it wait (3.7) while you go on ([Asking the user](../agent.md#asking-the-user)). Feedback adds items and reopens the module at 3.1; approval signs it off and starts the next module at 3.1. Only `work.py gate` ticks a roadmap box. Items have names, `M27`, `M27.9` and `M27.9.1`, that never change. Each signed-off module is a pre-release of its milestone ([Versions](../agent.md#versions)).

A task with `report:` is an evaluation: a comparison that ends in a decision the user approves ([3.3](./3_tasks/skills.md), [3.4](./4_build_task/skills.md)). Work from the `roadmap_slice` that resume returns. Each module's checks are recorded in `docs/checks/<module id>.md`.

1. [3.1 Finalize module plan](./1_finalize_module_plan/skills.md)
2. [3.2 Features](./2_features/skills.md)
3. [3.3 Tasks](./3_tasks/skills.md)
4. [3.4 Build task](./4_build_task/skills.md)
5. [3.5 Validate feature](./5_validate_feature/skills.md)
6. [3.6 Validate module](./6_validate_module/skills.md)
7. [3.7 User check](./7_user_check/skills.md)
8. [3.8 Tidy up](./8_tidy_up/skills.md), only after the last module of a milestone

Exit: the last module is signed off. Then start [Stage 4](../4_finalization/skills.md).
