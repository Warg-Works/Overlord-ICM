# 3.2 Features

## Inputs

- **ref**: [principles.md](../../_config/principles.md).
- **work**: [roadmap](../../docs/roadmap.md), [architecture graph](../../tooling/graph.md) and the pages of the components this module touches (`docs/map/<component>.md`), the sections of `docs/specification.md` that this module touches (without one: its part of the [Design Record](../../docs/design-record.md)).

## Process

List the module's features. Write them to `docs/modules/M<n>.md` and to the roadmap as `- [ ] M<n>.F F <title>`. A feature that users go through as one of the flows in section 5 of the specification gets `| flow: <its name>`. A feature that the user can see gets `| look: <states>`, such as `| look: empty, filled, error, dark, small window`: a test saves a picture of each, and you look at them before the feature passes ([3.5](../5_validate_feature/pictures/skills.md)). Put how the module works and its interfaces in `M<n>.md`; change the specification (without one: the Design Record) only where an approved decision changes. When the module brings a new important part, choose its structure with [architecture.md](../../guides/architecture.md), at most two parts and one round, and write the result under `## Patterns` in `M<n>.md`. Otherwise write `None` there. Add new components to `## Layers` in the graph as planned.

## Outputs

`docs/modules/M<n>.md`, roadmap features, updated graph. Next: the [UX and UI of the module](./ux_and_ui/skills.md) when the project has an interface, then [3.3](../3_tasks/skills.md).
