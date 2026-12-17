# 4.3 Validate against scope

## Inputs

- **ref**: `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md)).
- **work**: working deliverable and [Test Results](../../docs/test-results.md).

## Process

Use the documented app entry point and representative data. Walk the main flows from the intended user's perspective. Run `overlord_check` in this phase. When output shows only counts, read the executed tests to identify what they assert. Verify any uncovered behavior directly.

For visual work, inspect the running app at the planned sizes. Compare the main subject, control hierarchy, and readability with the approved preview. Exercise the recovery paths. When the specification asks for accessibility, [test it](../../guides/accessibility.md#3-test-it) in all main flows, and write an accessibility statement for a public product. If motion is part of the task, inspect it in motion and verify that pause holds the intended state. Record captures and observations. Fix visible problems that fail acceptance and rerun the relevant check before passing validation.

For each accepted ID, record the observed result, evidence and any unmet or unverified behavior in [Validation Results](../../docs/validation-results.md). Include the environment and any blocked checks.

## Outputs

Expected and observed outcomes in [Validation Results](../../docs/validation-results.md).

Checkpoint `validation` as `passed` with the passing behavior `check_id` and the scope evidence when all accepted requirements are met. The cursor moves to [Stage 5](../../5_handoff_and_deployment/skills.md).

For an unmet or unverified requirement, checkpoint `validation` as `failed` with the gap. Fix it ([4.2](../2_fix_and_retest/skills.md)) and rerun from this step. If a fix would change accepted scope, seek user approval first.
