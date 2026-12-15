# 2.3 Define modules and interfaces

## Inputs

- **work**: flows and stack in the [Design Record](../../docs/design-record.md), [architecture graph](../../tooling/graph.md).

## Process

Identify each affected module's components, ownership, interfaces, and dependencies. Keep it coarse: per-feature detail is written in [3.2](../../3_development_loop/2_features/skills.md). Order modules by dependency.

List the planned extension points: seams the design needs for later modules or releases. After `approve design`, copy their names under `## Project exceptions` in [principles.md](../../_config/principles.md).

## Outputs

Proposals in the [Design Record](../../docs/design-record.md); approved components in the [architecture graph](../../tooling/graph.md). Next: [2.4](../4_api_and_schemas/skills.md).
