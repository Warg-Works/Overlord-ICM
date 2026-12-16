# 3.6 Validate module

## Inputs

- **ref**: [principles.md](../../_config/principles.md), [accepted scope](../../docs/scope-and-acceptance.md).
- **work**: the module's ticked features, [roadmap](../../docs/roadmap.md).

## Process

Run the full suite with `overlord_check` (`id:"<module>"`, `kind:"behavior"`, `command` argv array, `files` = every one of the module's task `test:` paths + changed source paths, best given as folders such as `crates`; the gate refuses a check missing any of them) or `python3 overlord/tooling/work.py check --kind=behavior --id=<module> --command=EXECUTABLE --command=ARG --file=PATH`. If this module closes a milestone, include the milestone's cross-module tests. Have the suite identify the behaviors it actually checked. List tests that were skipped for a missing device as unverified.

For a module with `platforms:`, run this check on each listed system. Commit `overlord/docs/` and the code before switching machines. Gate once at the end: the gate names any platform still missing. The gate rebuilds the component pages. Check that the data flow and layers in the [architecture graph](../../tooling/graph.md) still hold, and give every file in `undescribed` and component in `without_layer` its line. Then gate: `overlord_work` with `action:"gate"`, `id:"<module>"`, or `python3 overlord/tooling/work.py gate --id=<module>`.

## Outputs

Ticked module and results in `docs/checks/<module id>.md`. Next: [3.7](../7_user_check/skills.md).
