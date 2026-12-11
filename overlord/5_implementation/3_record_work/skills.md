# 5.3 Record the work

## Inputs

[Accepted scope](../../docs/scope-and-acceptance.md), completed slices, and the full behavior suite result.

## Work

Run the full suite with `overlord_check` and include the changed source and test files. Have the suite identify the behaviors it actually checked. Update the [architecture graph](../../tooling/graph.md) if boundaries or interfaces changed.

## Outputs

When all accepted behavior passes, call `overlord_checkpoint` with a summary and `finish_implementation:true`. From the shell, checkpoint `implementation` with the passing ID, changed files and summary. Follow the saved cursor into [Testing](../../6_testing/skills.md).
