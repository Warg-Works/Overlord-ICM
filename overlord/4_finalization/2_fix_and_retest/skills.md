# 4.2 Fix and retest failures

## Inputs

- **work**: the failed command, working directory, and affected criteria from [Test Results](../../docs/test-results.md).

## Process

Checkpoint a failed run as `testing` with `outcome:"failed"` and the failed run's `check_id`. Start with the first actionable error. Read its enclosing function and the failing assertion. Repair the complete block in the application or test according to scope. Run the focused test, then rerun the original command with `overlord_check` from the recorded directory. Verify baseline evidence before calling a failure pre-existing. Do not reopen signed-off modules. For a defect of one of them, write under `## Missed so far` in [session-notes.md](../../docs/session-notes.md) which test should have caught it.

## Outputs

Keep the failure and retest evidence. Stay in Stage 4 while required checks fail. Continue to [4.1](../1_full_test_suite/skills.md) with a fresh passing check.
