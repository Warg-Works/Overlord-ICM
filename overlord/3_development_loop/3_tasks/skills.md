# 3.3 Tasks

## Inputs

- **ref**: [principles.md](../../_config/principles.md).
- **work**: `docs/modules/M<n>.md`, [roadmap](../../docs/roadmap.md).

## Process

Break each feature into tasks. One task is one observable behavior with its own acceptance test. Tasks in one feature may share a test file where the stack builds every test file separately (Rust integration tests). Add each to the roadmap as `  - [ ] M<n>.F.K T <title> | test: <path>` and to `M<n>.md`. A feature with `flow:` gets one task whose test goes through that flow end to end, from the real entry point (the interface, the command or the API) to what the user gets, marked with the same `| flow: <name>`; the feature's gate refuses it otherwise. With a specification, each test names the requirements it checks in a comment, `@spec FR-2` (several: `@spec FR-2, NFR-1`), and the code that builds a functional requirement gets the same comment, so that a search for the ID finds both. Before any code `resume` checks that the specification, `M<n>.md` and the tests agree on the module's `covers:`; the module's gate checks that its code cites them and that every citation is a real ID.

When the work is a comparison that ends in a choice (a library, a format, a rendering path), write an evaluation task instead: `  - [ ] M<n>.F.K E <title> | report: <path>`. The report lives in the project, outside `overlord/`. A task has `test:` or `report:`, never both.

While you plan, no test runs that the project had before the module ([when a trial version is worth it](../4_build_task/skills.md#all-tasks)).

When the user wants to approve plans (`3-plan` in [assignments.md](../../_config/assignments.md)), `resume` says so after the last task is written: show features and tasks in a few lines with a link to `M<n>.md`, and after “approve plan” run `python3 overlord/tooling/work.py approve_plan --id=M<n> --approved`.

Then run `python3 overlord/tooling/work.py weigh --id=M<n>`. It records the module's path from its plan: light when it has at most 2 features and 6 tasks and names nothing risky (stored data, security, the network, money, deleting, a public interface), otherwise full. On the light path each feature runs its tests once (the check of its last task counts when it ran them all), the module gets one quality check and no separate review. Tell the user the path in one line. A module that only shows things (pages, texts, looks) and names nothing risky takes the light path whatever its size: `--light --markdown "<why>"`. `--full` always works; any other `--light` against the plan needs their word and `--approved`.

## Outputs

Roadmap tasks, each with `test:` or `report:`. Next: [3.4](../4_build_task/skills.md).
