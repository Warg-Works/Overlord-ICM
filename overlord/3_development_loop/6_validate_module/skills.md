# 3.6 Validate module

## Inputs

- **ref**: [principles.md](../../_config/principles.md), [accepted scope](../../docs/scope-and-acceptance.md).
- **work**: the module's ticked features, [roadmap](../../docs/roadmap.md).

## Process

### Test the tests

For logic where a wrong result would go unnoticed (calculations, limits, rules, saving), list 3 to 8 bugs of the kind that really happen, in the module's most important new code: first the kinds under `## Missed so far` in [session-notes.md](../../docs/session-notes.md), then for example a dropped condition, a comparison that is off by one, an error path that cleans up nothing, a retry that does its work twice, as JSON outside the project's source: `[{"file": "...", "old": "...", "new": "...", "name": "..."}]`. Commit first. Then `python3 overlord/tooling/work.py plant --bugs FILE --command=EXECUTABLE --command=ARG` with a test command that is quick. Write a test for each one that survives. One that ends in a build error proves nothing. Avoid bugs that could fill the memory or disk, such as a removed limit.

### Run everything

Run the full suite with `overlord_check` (`id:"<module>"`, `kind:"behavior"`, `command` argv array, `files` = every one of the module's task `test:` paths + changed source paths, best given as folders such as `crates`; the gate refuses a check missing any of them) or `python3 overlord/tooling/work.py check --kind=behavior --id=<module> --command=EXECUTABLE --command=ARG --file=PATH`. If this module closes a milestone, include the milestone's cross-module tests. Have the suite identify the behaviors it actually checked. List tests that were skipped for a missing device as unverified.

For a module with `platforms:`, run this check on each listed system. Commit `overlord/docs/` and the code before switching machines. Gate once at the end: the gate names any platform still missing. The gate rebuilds the component pages. Check that the data flow and layers in the [architecture graph](../../tooling/graph.md) still hold, and give every file in `undescribed` and component in `without_layer` its line. The gate refuses a module when components use each other in a circle, or use one in a layer above them. Look at `worth_a_look` too: these places are often wrong, not always. Then gate: `overlord_work` with `action:"gate"`, `id:"<module>"`, or `python3 overlord/tooling/work.py gate --id=<module>`.

### Review with fresh eyes

After the gate, `python3 overlord/tooling/work.py review --id=<module>` returns what a reviewer needs. Start a sub-agent and give it exactly that, with the instruction to follow the named `read` file. Do not add what you think of the module, where you had doubts or what you expect. Without sub-agents, ask the user to open a new session for it. When `3.6-review` belongs to another harness than the one that built the module, hand it over: that harness follows the named file itself.

Check each finding yourself before you believe it. Save the review, with what became of each finding, as text in a file:

- Nothing real found: `python3 overlord/tooling/work.py review --id=<module> --outcome=passed --markdown-file=PATH`.
- Real defects: the same with `--outcome=failed`. Add the kinds that your tests missed to `## Missed so far`. Reopen the module, add a task for each, build them, gate again, and have the fixes reviewed.
- The user does not want a review: `--outcome=skipped --approved`.

## Outputs

Ticked module, results in `docs/checks/<module id>.md` and the review in `docs/reviews/<module id>.md`. Next: [3.7](../7_user_check/skills.md).
