# 3.4 Build task (TDD)

## Inputs

- **ref**: [principles.md](../../_config/principles.md). Only when the task needs it: the interface and the criterion in `docs/specification.md` (without one: [Design Record](../../docs/design-record.md) and [Scope and Acceptance](../../docs/scope-and-acceptance.md)).
- **work**: the next unticked task in the `roadmap_slice`, its feature in `docs/modules/M<n>.md`, the page of each component it changes (`docs/map/<component>.md`), and the current check result when resuming.

## Process

Per task:

Check (tool): `overlord_check` with `id:"<item>"`, `kind:"behavior"`, `command` as an argv array, and `files` = test + source paths. A folder stands for every project file below it.
Check (shell): `python3 overlord/tooling/work.py check --kind=behavior --id=<item> --command=EXECUTABLE --command=ARG --file=PATH` (one option per argv item or file).
Gate (tool): `overlord_work` with `action:"gate"`, `id:"<item>"`. Gate (shell): `python3 overlord/tooling/work.py gate --id=<item>`.

Each half has its own row in [assignments.md](../../_config/assignments.md): `3.4-test` until the task's red is recorded, then `3.4-code`. An evaluation belongs to `3.4-decide`. When the tests belong to another harness or model than the code, `resume` asks for the tests of the whole feature first, so that the work passes once. Give each of them a file or target of its own then, so that the missing code of one does not keep the others from running. Whoever writes the code changes no test: a wrong one goes back.

### Test

1. Write the task's test (its `test:` path).
2. Check with `<item>` = the task ID. It must fail (red). With the tests of several tasks written, one check does it for all: `<item>` = their feature or module, and a command that ends with their test files. Each file runs by itself, with Playwright only to its first failure. After a mistake in one test only its file runs again. `recorded` says why each test failed, which has to be the missing code; `not_recorded` names what does not count: a test that passes already or did not run, or a file that two tasks share. The command begins with pytest, unittest, `node --test`, vitest, jest or Playwright itself; any other, such as `cargo test`, `go test`, `make` or `npm test`, needs a check for each task.

### Code

3. Write the least code to pass.
4. Check again. It must pass (green).
5. Refactor against `principles.md`, then check again.
6. Gate the task. From a shell, `--gate --commit` on the last check does this and the commit in one step, if the user wants commits. In a git repository the gate returns `commit`: commit the code, and where they are in git the roadmap, check log and component pages, with that message before the next task. `uncommitted` names gated tasks that were skipped.

### Evaluation task (`report:`)

Follow [compare and decide](./evaluation/skills.md) instead of the two halves above.

### All tasks

For a web app also read [web app](./web_app/skills.md). For an engine, simulation, library or command-line tool in a compiled language also read [native](./native/skills.md). When the task reads or writes a database, also read [stored data](./database/skills.md).

Build one behavior through the real app. Write a finite test that reads the change back with independent data. Give `overlord_check` the test command as an argument array and both test and source paths in `files`.

Start every source file with one line that says what it does, and describe each main type or table in a comment right above it. The component pages show both, so the next reader can skip the file. Use the usual form of the language: a docstring in Python, `/** */` in JavaScript, TypeScript and Java, `// Package x ...` in Go, `//!` and `///` in Rust, `/* */` or `//` in C and C++, `--` in SQL.

For visual work, follow the style guide (`docs/style-guide.md`, before v0.10 `overlord/docs/ui-ux-plan.md`) and `## User interface` in the brief. Keep the planned states and keyboard paths with each screen.

Run only the task's test ([Test runs](../../agent.md#test-runs)). A test that has to build the whole program builds it once for all its cases, one build at a time ([how](../../2_architecture_and_planning/7_set_up_project/skills.md#tests-in-batches)).

The planner writes all failing tests of a module before any of its code, from the criteria and without seeing code; the builder then makes them pass. They need no trial version of the module that shows they can be met: on the light path build none, and otherwise only for a technique that is unclear or risky, of that part alone, in `scratch`, with only its new tests: their neighbours run once, at the end of the module. Mutation testing comes only once the code is there: before that every test fails anyway. Never change a test to make it pass: the gate refuses a test that changed since it last failed, and a feature or module whose tests lost tests or gained skips since their task passed. When a test is wrong by the specification, run `python3 overlord/tooling/work.py dispute --id=<task> --markdown "<why>"`: a fresh reviewer, who wrote neither, decides from the specification, and the user when it is unclear. A test of a finished task can be made wrong only by a later decision: leave it as it is, write the decision down, and dispute the test with `--markdown "D-<n>: <why>"` before you change or remove anything. After the reviewer's "test wrong", change it, run `check --id <task>` and close the dispute with `--outcome passed`; the task stays ticked when the changed test passes. When the design itself cannot work as written, do not work around it: report the deviation with `python3 overlord/tooling/work.py deviate --id=M<n> --markdown "<what>"`, and the planner decides. After `builder_tries` failed tries `resume` hands the task to the fixer, a fresh session with a stronger model, which tries up to `fixer_patches` patches a round. After `fixer_rounds` failed rounds the approval of 3.4-fix decides: `user` waits for the user, whose yes to another round is `gate --id <task> --approved`; `auto` (and `risky` for a module that names nothing risky) takes the recommended choice that `resume` names and records it. The numbers are in [limits.json](../../_config/limits.json): 2, 3 and 2 unless the project changed them.

On failure, read the first relevant error and the full enclosing function or block. Edit that block in one change. Rerun only the failed tests (`check --rerun`, or `rerun:true` with `overlord_check`), then the task's check before gating: a rerun of a task never counts for its gate.

With local Ollama, give `overlord_file` the path, task and relevant dependencies. For additions, omit `lines` and `function_name`. Use them to replace existing code during repairs.

From the project root, use `python3 overlord/tooling/focus.py FILE TASK --read PATH`. For a multi-file slice, use `python3 overlord/tooling/focus_plan.py --name SLICE --task TASK --read PATH`. Resume with `--name SLICE`. Run the resulting tests with `overlord_check`.

## Outputs

Source and tests, a ticked task, its checks in `docs/checks/<module id>.md`, and current component pages. Next unticked task: stay in 3.4. Feature tasks all ticked: [3.5](../5_validate_feature/skills.md).
