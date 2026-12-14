# 3.6 Validate module

## Inputs

- **ref**: [principles.md](../../_config/principles.md), [accepted scope](../../docs/scope-and-acceptance.md).
- **work**: the module's ticked features, [roadmap](../../docs/roadmap.md).

## Process

Run the full suite with `overlord_check` using `--id <module>` and include the changed source and test files. If this module closes a milestone, include the milestone's cross-module tests. Have the suite identify the behaviors it actually checked. Update the [architecture graph](../../tooling/graph.md) if boundaries or interfaces changed. Then `python3 -B overlord/tooling/work.py gate --id <module>`.

## Outputs

Ticked module and results in [Test Results](../../docs/test-results.md). Next: [3.7](../7_user_check/skills.md).
