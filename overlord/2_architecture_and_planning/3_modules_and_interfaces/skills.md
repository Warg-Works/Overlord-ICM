# 2.3 Define modules and interfaces

## Inputs

- **work**: `docs/specification.md`, the stack in the [Design Record](../../docs/design-record.md), [architecture graph](../../tooling/graph.md) and, for existing components, their pages in `docs/map/`.

## Process

From `standard` on, write section 7 of the specification (without one: the Design Record). Identify each affected module's components, ownership, interfaces, and dependencies. Keep it coarse: per-feature detail is written in [3.2](../../3_development_loop/2_features/skills.md). Order modules by dependency. Give each component one purpose that fits in one sentence; it becomes the description on its page.

A module earns its place by what it hides. Merge two that always change together, and split one whose purpose needs an “and”.

List the planned extension points: seams the design needs for later modules or releases. After `approve design`, copy their names under `## Project exceptions` in [principles.md](../../_config/principles.md).

## Outputs

Parts and interfaces in section 7 of the specification; approved components in the [architecture graph](../../tooling/graph.md). Next: [2.4](../4_api_and_schemas/skills.md).
