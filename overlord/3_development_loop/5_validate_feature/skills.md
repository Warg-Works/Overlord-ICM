# 3.5 Validate feature

## Inputs

- **work**: the feature's ticked tasks in the [roadmap](../../docs/roadmap.md).

## Process

Run the feature's tests with `overlord_check` (or `work.py check --id <feature> ...`), including changed source and test files. Then `python3 -B overlord/tooling/work.py gate --id <feature>`.

## Outputs

Ticked feature. More unticked features: back to [3.3](../3_tasks/skills.md) or [3.4](../4_build_task/skills.md). All ticked: [3.6](../6_validate_module/skills.md).
