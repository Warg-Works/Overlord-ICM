# 6.3 Record results

## Inputs

The full behavior suite result and [accepted scope](../../docs/scope-and-acceptance.md).

## Work

Record the check, working directory, and covered criteria in [Test Results](../../docs/test-results.md). Document blocked and untested targets. Keep Testing open when an accepted criterion lacks coverage.

## Outputs

When the latest behavior check passes, checkpoint `testing` with `outcome:"passed"`, its `check_id`, and the results summary. Continue to [Validation](../../7_validation/skills.md) after the checkpoint advances the cursor.
