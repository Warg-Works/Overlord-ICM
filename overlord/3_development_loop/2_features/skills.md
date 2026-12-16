# 3.2 Features

## Inputs

- **ref**: [principles.md](../../_config/principles.md).
- **work**: [roadmap](../../docs/roadmap.md), [architecture graph](../../tooling/graph.md) and the pages of the components this module touches (`docs/map/<component>.md`), this module's part of the [Design Record](../../docs/design-record.md).

## Process

List the module's features. Write them to `docs/modules/M<n>.md` and to the roadmap as `- [ ] M<n>.F F <title>`. A feature that the user can see gets `| look: <states>`, such as `| look: empty, filled, error, dark, small window`: a test saves a picture of each, and you look at them before the feature passes ([3.5](../5_validate_feature/pictures/skills.md)). Put how the module works and its interfaces in `M<n>.md`; change the Design Record only where an approved decision changes. Add new components to `## Layers` in the graph as planned.

## Outputs

`docs/modules/M<n>.md`, roadmap features, updated graph. Next: the [UX and UI of the module](./ux_and_ui/skills.md) when the project has an interface, then [3.3](../3_tasks/skills.md).
