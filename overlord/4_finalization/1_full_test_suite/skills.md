# 4.1 Run the full test suite

## Inputs

- **ref**: `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md)).
- **work**: implemented project and its tests.

## Process

Run `python3 overlord/tooling/work.py gate --verify` (tool: `overlord_work` with `action:"gate"`, `verify:true`). Any problem it lists is a blocker: report it to the user and do not continue Stage 4 until it is resolved. Run the full behavioral suite once with `python3 overlord/tooling/work.py check`, without a command: it runs the steps of [pipeline.json](../../_config/pipeline.json) when there are some for a milestone, and the checkpoint does not repeat them. Cover accepted user flows and expected failures. Run client builds and browser checks when applicable. Read the exit code and assertions. Verify persisted state directly when scope requires it. An import verifies loading only. For a native project also read [native](./native/skills.md).

For screenshots or large binary outputs, compare bytes or a bounded pixel metric and report a short failure message. A deep assertion can allocate a full diff of both files on failure.

Record the check, working directory, and covered criteria in [Test Results](../../docs/test-results.md). Document blocked and untested targets. Keep this stage open when an accepted criterion lacks coverage.

## Outputs

Command, working directory, result, and covered criteria in [Test Results](../../docs/test-results.md). On failure: [4.2](../2_fix_and_retest/skills.md). When the latest behavior check passes, checkpoint `testing` with `outcome:"passed"`, its `check_id`, and the results summary, then [4.3](../3_validate_against_scope/skills.md).
