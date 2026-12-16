# 5.3 Hand it over

## Inputs

- **work**: [Handoff](../../docs/handoff.md) and the passing verification `check_id`.

## Process

In [Handoff](../../docs/handoff.md), record the deliverable, setup and usage, verified targets, and known limitations. Include rollback instructions when applicable.

Show the user what is in the release and what is known not to work, and wait for “approve release”, unless this section is on `auto`. Then checkpoint `handoff` with `outcome:"passed"`, `approved:true` and the passing `check_id` to close the cursor. For a failure record `outcome:"failed"` and the exact next action. External delivery requires explicit authorization.

The version has moved on by itself: to the next milestone, such as 0.6.0.0, and after Milestone Omega to the full release, such as 1.0.0.0. When the outline has nothing left and Omega is not planned yet, propose it as the next milestone.

## Outputs

Completed handoff and closed cursor. For the next release or milestone: [Start the Next Release](../../1_intake/established/next_release/skills.md).
