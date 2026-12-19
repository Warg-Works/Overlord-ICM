# 2.7 Set up the project

## Inputs

- **ref**: [confirmed plan](../../docs/design-record.md), `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md)).

## Process

First ask once: "Who should run each section (harness, optional model), and which ones may go on without your approval? Default: any, and you approve requirements, design, decisions, modules and the release." Write the answer into [assignments.md](../../_config/assignments.md).

For a compiled stack, time one cold build, then ask once: "How long may one check run?" Set `default_timeout_seconds` and `max_timeout_seconds` in [checks.json](../../_config/checks.json). Also read [native](./native/skills.md).

In a git repository, commit the setup on `main` and make the branch `dev` from it ([Branches](../../agent.md#branches)).

Write the project's pipeline into [pipeline.json](../../_config/pipeline.json): its check steps in order, fast first, such as lint, unit tests, build, end-to-end and security (the audit of dependencies), each with its command and its input folders. Every module gate runs the steps whose inputs changed (`python3 overlord/tooling/pipeline.py`). With a GitHub remote, `python3 overlord/tooling/pipeline.py --github` writes a workflow that runs the same steps on every push and pull request; add the setup of other toolchains where it says.

When the specification asks for accessibility, set up its automatic test now ([how](../../guides/accessibility.md#3-test-it)), so that it runs with every check.

In a later release, keep the existing launch files and rerun the startup check.

With local Ollama, call `overlord_setup` to write the entry point, dependency manifest, startup test and run instructions. Otherwise create those files using the approved design. Run a bounded startup check through that entry point with configured dependencies. A passing setup check is enough to start Stage 3.

## Outputs

Runnable entry point, run instructions, and startup evidence in [Test Results](../../docs/test-results.md). A passing `kind:"startup"` check records setup (version `0.0.0.0`) and moves to [3.1](../../3_development_loop/1_finalize_module_plan/skills.md).
