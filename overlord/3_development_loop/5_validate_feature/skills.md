# 3.5 Validate feature

## Inputs

- **work**: the feature's ticked tasks in the [roadmap](../../docs/roadmap.md).

## Process

Run the test files of the feature's tasks, and nothing else: `overlord_check` with `id:"<feature>"` alone, or `python3 overlord/tooling/work.py check --id=<feature>` ([Test runs](../../agent.md#test-runs)). Then gate: `overlord_work` with `action:"gate"`, `id:"<feature>"`, or `python3 overlord/tooling/work.py gate --id=<feature>`.

When the feature has `look:`, its check also takes pictures of the running program. Before the gate [look at them](./pictures/skills.md).

A feature whose tasks are all evaluations still needs one passing check recorded against the feature ID. Rerun a comparison command for it.

## Outputs

Ticked feature. More unticked features: back to [3.3](../3_tasks/skills.md) or [3.4](../4_build_task/skills.md). All ticked: [3.6](../6_validate_module/skills.md).
