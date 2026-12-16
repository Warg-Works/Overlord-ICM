# 5.3 Hand it over

## Inputs

- **work**: [Handoff](../../docs/handoff.md) and the passing verification `check_id`.

## Process

In [Handoff](../../docs/handoff.md), record the deliverable, setup and usage, verified targets, and known limitations. Include rollback instructions when applicable.

Checkpoint `handoff` with `outcome:"passed"` and the passing `check_id` to close the cursor. For a failure record `outcome:"failed"` and the exact next action. External delivery requires explicit authorization.

The version moves to the next milestone, such as 0.6. Only when the user says that everything in the outline is done, run the checkpoint as `python3 overlord/tooling/work.py checkpoint` with `--full-release --approved`: it becomes 1.0. Ask when the outline has nothing left.

## Outputs

Completed handoff and closed cursor. For the next release or milestone: [Start the Next Release](../../1_intake/established/next_release/skills.md).
