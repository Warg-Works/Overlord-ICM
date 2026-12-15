# 3.4 Build task (TDD)

## Inputs

- **ref**: [principles.md](../../_config/principles.md), [confirmed plan](../../docs/design-record.md), [accepted scope](../../docs/scope-and-acceptance.md).
- **work**: the next unticked task in the [roadmap](../../docs/roadmap.md), and the current check result when resuming.

## Process

Per task:

Check (tool): `overlord_check` with `id:"<item>"`, `kind:"behavior"`, `command` as an argv array, and `files` = test + source paths.
Check (shell): `python3 overlord/tooling/work.py check --kind=behavior --id=<item> --command=EXECUTABLE --command=ARG --file=PATH` (one option per argv item or file).
Gate (tool): `overlord_work` with `action:"gate"`, `id:"<item>"`. Gate (shell): `python3 overlord/tooling/work.py gate --id=<item>`.

Each half has its own row in [assignments.md](../../_config/assignments.md): `3.4-test` until the task's red is recorded, then `3.4-code`.

### Test

1. Write the task's test (its `test:` path).
2. Check with `<item>` = the task ID. It must fail (red).

### Code

3. Write the least code to pass.
4. Check again. It must pass (green).
5. Refactor against `principles.md`, then check again.
6. Gate the task. If the project is a git repo, commit `v<id>: <title>`.

### Evaluation task (`report:`)

1. Run every candidate on the same workload with a script or benchmark kept in the project.
2. Write the report at the task's `report:` path with these headings: Candidates, Workload, Measurements, Decision, Revisit when.
3. Check with `<item>` = the task ID, the comparison command, and `files` = the report + the comparison sources. It must pass.
4. Give the user the decision in one line with a link to the report and wait. Only after "approve decision <id>", gate with approval: `overlord_work` with `action:"gate"`, `id:"<item>"`, `approved:true`, or `python3 overlord/tooling/work.py gate --id=<item> --approved`.

### All tasks

For a web app also read [web app](./web_app/skills.md). For an engine, simulation, library or command-line tool in a compiled language also read [native](./native/skills.md).

Build one behavior through the real app. Write a finite test that reads the change back with independent data. Give `overlord_check` the test command as an argument array and both test and source paths in `files`.

For visual work, follow the approved UI/UX plan and preview linked in the design record. Keep the planned states and keyboard paths with each screen.

On failure, read the first relevant error and the full enclosing function or block. Edit that block in one change. Rerun the failing test, then earlier checks for the flow before gating.

With local Ollama, give `overlord_file` the path, task and relevant dependencies. For additions, omit `lines` and `function_name`. Use them to replace existing code during repairs.

From the project root, use `python3 overlord/tooling/focus.py FILE TASK --read PATH`. For a multi-file slice, use `python3 overlord/tooling/focus_plan.py --name SLICE --task TASK --read PATH`. Resume with `--name SLICE`. Run the resulting tests with `overlord_check`.

## Outputs

Source and tests, a ticked task, its checks in `docs/checks/<module id>.md`, and a verified slice in the [implementation log](../../tooling/info.md#log). Next unticked task: stay in 3.4. Feature tasks all ticked: [3.5](../5_validate_feature/skills.md).
