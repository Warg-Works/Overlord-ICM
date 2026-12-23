# 2.7 Set up the project

## Inputs

- **ref**: [confirmed plan](../../docs/design-record.md), `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md)).

## Process

First ask once: "Who should run each section (harness, optional model), and which ones may go on without your approval? Default: any, and you approve requirements, design, decisions, modules and the release." Write the answer into [assignments.md](../../_config/assignments.md).

For a compiled stack, time one cold build, then ask once: "How long may one check run?" Set `default_timeout_seconds` and `max_timeout_seconds` in [checks.json](../../_config/checks.json). Also read [native](./native/skills.md).

In a git repository, commit the setup on `main` and make the branch `dev` from it ([Branches](../../agent.md#branches)).

Write the project's pipeline into [pipeline.json](../../_config/pipeline.json): its check steps in order, fast first, such as lint, unit tests, build, end-to-end and security (the audit of dependencies), each with its command and its input folders. Quick steps that run no tests (lint, type check, build, the audit of dependencies) get `"when": "module"`: every module gate runs those whose inputs changed. Test steps stay at `milestone`, the default: the whole pipeline runs at the tidying up (3.8) and in Stage 4, while the loop runs only the tests that a change affects. All of it runs on the user's computer: Overlord sets up no workflow on a server. Each step gives what a clean computer would: it uses no tool caches that hide problems (such as `ruff check --no-cache`) and runs on the committed state, without unsaved files.

When the specification asks for accessibility, set up its automatic test now ([how](../../guides/accessibility.md#3-test-it)), so that it runs with every check.

In a later release, keep the existing launch files and rerun the startup check.

With local Ollama, call `overlord_setup` to write the entry point, dependency manifest, startup test and run instructions. Otherwise create those files using the approved design. Run a bounded startup check through that entry point with configured dependencies. A passing setup check is enough to start Stage 3.

## Outputs

Runnable entry point, run instructions, and startup evidence in [Test Results](../../docs/test-results.md). A passing `kind:"startup"` check records setup (version `0.0.0`) and moves to [3.1](../../3_development_loop/1_finalize_module_plan/skills.md).
