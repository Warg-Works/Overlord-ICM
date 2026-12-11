# 4.7 Plan implementation

## Inputs

[Accepted scope](../../docs/scope-and-acceptance.md) and the draft design.

## Work

Plan setup first. Split each flow into independently testable behaviors in dependency order. Give each slice an observable result and acceptance criterion. Record the launch command and working directory. Load `architecture-planning` if needed.

## Outputs

Use `save_design` to save the full [Design Record](../../docs/design-record.md). Link it and the visual review files when applicable. Wait for `approve design`. After `approve_design`, mark approved module and component changes Planned in the [architecture graph](../../tooling/graph.md) and continue to [5.1](../../5_implementation/1_set_up_project/skills.md).
