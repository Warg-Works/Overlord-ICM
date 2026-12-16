# 3.5 Validate feature

## Inputs

- **work**: the feature's ticked tasks in the [roadmap](../../docs/roadmap.md).

## Process

Run the feature's tests with `overlord_check` (`id:"<feature>"`, `kind:"behavior"`, `command` argv array, `files` = every one of the feature's task `test:` paths + source paths; the gate refuses a check missing any of them) or `python3 overlord/tooling/work.py check --kind=behavior --id=<feature> --command=EXECUTABLE --command=ARG --file=PATH`. Then gate: `overlord_work` with `action:"gate"`, `id:"<feature>"`, or `python3 overlord/tooling/work.py gate --id=<feature>`.

When the feature has `look:`, its check also takes pictures of the running program. Before the gate [look at them](./pictures/skills.md).

When the feature changed code that other components use, run the commands of `python3 overlord/tooling/work.py affected --since <commit before the feature>` too. What breaks there is cheaper to fix now than at the full suite.

A feature whose tasks are all evaluations still needs one passing check recorded against the feature ID. Rerun a comparison command for it.

## Outputs

Ticked feature. More unticked features: back to [3.3](../3_tasks/skills.md) or [3.4](../4_build_task/skills.md). All ticked: [3.6](../6_validate_module/skills.md).
