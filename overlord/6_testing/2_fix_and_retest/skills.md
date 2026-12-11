# 6.2 Fix and retest failures

## Inputs

The failed command, working directory, and affected criteria from [Test Results](../../docs/test-results.md).

## Work

Checkpoint a failed run as `testing` with `outcome:"failed"` and the failed run's `check_id`. Start with the first actionable error. Read its enclosing function and the failing assertion. Repair the complete block in the application or test according to scope. Run the focused test, then rerun the original command with `overlord_check` from the recorded directory. Verify baseline evidence before calling a failure pre-existing.

## Outputs

Keep the failure and retest evidence. Stay in Testing while required checks fail. Continue to [6.3](../3_record_results/skills.md) with a fresh passing check.
