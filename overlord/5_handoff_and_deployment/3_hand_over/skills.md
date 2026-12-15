# 5.3 Hand it over

## Inputs

- **work**: [Handoff](../../docs/handoff.md) and the passing verification `check_id`.

## Process

In [Handoff](../../docs/handoff.md), record the deliverable, setup and usage, verified targets, and known limitations. Include rollback instructions when applicable.

Checkpoint `handoff` with `outcome:"passed"` and the passing `check_id` to close the cursor. For a failure record `outcome:"failed"` and the exact next action. External delivery requires explicit authorization.

## Outputs

Completed handoff and closed cursor. For the next release or milestone: [Start the Next Release](../../1_intake/established/next_release/skills.md).
