# 2.6 Build the roadmap

## Inputs

- **work**: [accepted scope](../../docs/scope-and-acceptance.md), draft design, [roadmap](../../docs/roadmap.md).

## Process

Plan setup first. Split the design into modules in dependency order. Write each module as `### [ ] <RELEASE>.<MILESTONE>.<N> M<N> <title> | depends: <ids or none>`, in a new project `0.0.1 M1`. Group modules whose interactions are tested together under a `## Milestone <name>` heading. The modules of the next heading start with the next milestone number, `0.1.<N>`, and `N` goes on. Features and tasks are added later in the loop ([3.2](../../3_development_loop/2_features/skills.md), [3.3](../../3_development_loop/3_tasks/skills.md)). Record the launch command and working directory. Load `architecture-planning` if needed.

A module that must pass on more than one system gets `| platforms: <names>`, using Python `sys.platform` names such as `win32` and `linux`. In a later milestone, new modules start with the first two numbers of the roadmap's `Version:`. A roadmap whose module IDs have only two numbers is from before v0.7: keep its form until it is converted with `work.py renumber`, between two modules.

## Outputs

Use `save_design` to save the full [Design Record](../../docs/design-record.md) of this release. From a shell, write it to a file and pass `--markdown-file <path>`. Link it, the [roadmap](../../docs/roadmap.md) and the visual review files when applicable. Ask for the approval ([Asking the user](../../agent.md#asking-the-user)). After `approve_design`, put the new components into `## Layers` of the [architecture graph](../../tooling/graph.md) as `name (planned)` and describe them under Planned and other parts. Next: [2.7](../7_set_up_project/skills.md).
