# 2.7 Set up the project

## Inputs

- **ref**: [confirmed plan](../../docs/design-record.md), `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md)).

## Process

First ask once: "Who should run each section (harness, optional model), and which ones may go on without your approval? Default: any, and you approve requirements, design, decisions, modules and the release." Write the answer into [assignments.md](../../_config/assignments.md).

For a compiled stack, also read [native](./native/skills.md). A check has no time limit, also not for a cold build.

The project gets a Git repository: when `resume` has `no_git`, do what it says. Commit the setup on `main` and make the branch `dev` from it ([Branches](../../agent.md#branches)). When Git lacks the user's name and email, ask for them.

Write the project's pipeline into [pipeline.json](../../_config/pipeline.json): its check steps in order, fast first, such as lint, unit tests, build, end-to-end and security (the audit of dependencies), each with its command and its input folders. Quick steps that run no tests (lint, type check, build, the audit of dependencies) get `"when": "module"`: every module gate runs those whose inputs changed. Test steps stay at `milestone`, the default: the whole pipeline runs once at the end of a milestone (3.8, after the last module Stage 4), while the loop runs only [the tests of what it builds](../../agent.md#test-runs). All of it runs on the user's computer: Overlord sets up no workflow on a server. Each step gives what a clean computer would: it uses no tool caches that hide problems (such as `ruff check --no-cache`) and runs on the committed state, without unsaved files.

Tests run in several processes at once ([how](#tests-in-batches)), so each process gets its own database, port, folder, container and image names from the start: take a free port from the system or count from `OVERLORD_BATCH`, name the database after it, and write only below `TMPDIR`. Under one fixed image name a run can test the code of another module, and a clean-up removes only what its own run made, never all that has a shared label. A pipeline step names its test files or, for pytest, its folders.

What tests start in Podman or Docker gets `--rm` and the options in `OVERLORD_LABELS`, which every check of a module sets: `podman run --rm $OVERLORD_LABELS ...`. A pod and each container in it get them, and one pod holds only one module: with anything else in it, it stays. After the merge of the module `work.py cleanup` removes what is left of it, with the volumes that have no name. A server that takes long to start serves all runs of its module: look for a running one with `--filter label=overlord.module=M<n>` before you start another.

A script, a container or a runner without named files runs as one command. `OVERLORD_JOBS` tells it how many workers it may start, and it has to pass that on: into a container with `-e OVERLORD_JOBS`, to the runner as `--workers`, `--maxWorkers` or `--test-threads`, or in the runner's settings, such as `workers: Number(process.env.OVERLORD_JOBS) || undefined` for Playwright. Otherwise it takes the whole computer. Builds with Cargo and CMake and `pytest -n auto` hear it by themselves, and `make -j` starts nothing more while the computer is full. A user who wants a fixed limit gets `"cores": 8` and `"nice": 10` in [checks.json](../../_config/checks.json): every check keeps to them, so put no `nice` or `taskset` before a command.

A test that crashes a program on purpose leaves no crash report on the computer. A container that a service starts (Docker, Compose, Podman's socket) needs `--ulimit core=1:1` for that.

When the specification asks for accessibility, set up its automatic test now ([how](../../guides/accessibility.md#3-test-it)), so that it runs with every check.

In a later release, keep the existing launch files and rerun the startup check.

With local Ollama, call `overlord_setup` to write the entry point, dependency manifest, startup test and run instructions. Otherwise create those files using the approved design. Run a bounded startup check through that entry point with configured dependencies. A passing setup check is enough to start Stage 3.

## Tests in batches

A check or a step of the pipeline that names several test files, or runs pytest on a folder, runs them in batches: several processes, as many at once as the computer has room for beside the user and their other sessions. `running_check` says how far it is. From a shell `python3 overlord/tooling/batch.py COMMAND...` does the same. Any other command runs as one, and `OVERLORD_JOBS` tells it how many workers it may start. To end a run, interrupt it or `kill` its process, never with `-9`: the tests then get 20 seconds to take down what they started, such as containers.

A file that fails beside others runs once more alone. When it passes then, the check fails all the same: the test shares a database, a port, a folder or a name with others. Repair that. `OVERLORD_BATCH` is a number that no other run on this computer has at that time, and `TMPDIR` a folder of its own. Only what cannot run beside others, such as a test that measures time, goes into [checks.json](../../_config/checks.json) with its reason: `"batch": {"alone": {"tests/timing/*": "measures time"}}`. When most tests of a project are not ready for it, `"batch": false` turns it off: tell the user, and put the repair into the Backlog.

One whole build at a time: a test that builds the program builds it once for all its cases, in the project's own build folder or a cache that the tests share. A build folder of its own is only for a test of just that, such as whether a build keeps something private; it then waits for the one before. Five release builds at once fill the memory of any computer.

## Outputs

Runnable entry point, run instructions, and startup evidence in [Test Results](../../docs/test-results.md). A passing `kind:"startup"` check records setup (version `0.0.0`) and moves to [3.1](../../3_development_loop/1_finalize_module_plan/skills.md).
