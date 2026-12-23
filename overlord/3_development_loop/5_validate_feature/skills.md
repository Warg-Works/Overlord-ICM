# 3.5 Validate feature

## Inputs

- **work**: the feature's ticked tasks in the [roadmap](../../docs/roadmap.md).

## Process

Run the feature's tests with `overlord_check` (`id:"<feature>"`, `kind:"behavior"`, `command` argv array, `files` = every one of the feature's task `test:` paths + source paths; the gate refuses a check missing any of them) or `python3 overlord/tooling/work.py check --kind=behavior --id=<feature> --command=EXECUTABLE --command=ARG --file=PATH`. Then gate: `overlord_work` with `action:"gate"`, `id:"<feature>"`, or `python3 overlord/tooling/work.py gate --id=<feature>`.

When the feature has `look:`, its check also takes pictures of the running program. Before the gate [look at them](./pictures/skills.md).

Add only the tests that `python3 overlord/tooling/work.py affected --since <commit before the feature>` names as `closest`: they are one step of use away from the change. Everything else that it affects runs once, at the end of the module ([3.6](../6_validate_module/skills.md#run-the-affected-tests)). Run it here only when a change to the schema, shared base code, dependencies or settings gives reason for doubt, and say why in one line.

A feature whose tasks are all evaluations still needs one passing check recorded against the feature ID. Rerun a comparison command for it.

## Outputs

Ticked feature. More unticked features: back to [3.3](../3_tasks/skills.md) or [3.4](../4_build_task/skills.md). All ticked: [3.6](../6_validate_module/skills.md).
