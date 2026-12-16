# 2.6 Build the roadmap

## Inputs

- **work**: [accepted scope](../../docs/scope-and-acceptance.md), draft design, [roadmap](../../docs/roadmap.md).

## Process

Plan setup first. Split the design into modules in dependency order. Write each module as `### [ ] 0.N M<N> <title> | depends: <ids or none>`. Group modules whose interactions are tested together under a `## Milestone <name>` heading. Features and tasks are added later in the loop ([3.2](../../3_development_loop/2_features/skills.md), [3.3](../../3_development_loop/3_tasks/skills.md)). Record the launch command and working directory. Load `architecture-planning` if needed.

A module that must pass on more than one system gets `| platforms: <names>`, using Python `sys.platform` names such as `win32` and `linux`. In a later release, number new modules `<MASTER>.N` with the MASTER of the roadmap's `Version:` and continue N.

## Outputs

Use `save_design` to save the full [Design Record](../../docs/design-record.md) of this release. From a shell, write it to a file and pass `--markdown-file <path>`. Link it, the [roadmap](../../docs/roadmap.md) and the visual review files when applicable. Ask for the approval ([Asking the user](../../agent.md#asking-the-user)). After `approve_design`, put the new components into `## Layers` of the [architecture graph](../../tooling/graph.md) as `name (planned)` and describe them under Planned and other parts. Next: [2.7](../7_set_up_project/skills.md).
