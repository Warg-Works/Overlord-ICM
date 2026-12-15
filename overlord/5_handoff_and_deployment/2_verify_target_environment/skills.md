# 5.2 Verify in the target environment

## Inputs

- **work**: local deliverable and setup instructions in [Handoff](../../docs/handoff.md).

## Process

Use the documented setup and launch paths on the available target. Run a finite startup or behavior check with `overlord_check`. Record the target, actual result, and any gaps in [Handoff](../../docs/handoff.md). Verify each platform the scope names. A platform that could not be verified is a gap, not a pass.

On failure, record a failed handoff checkpoint, fix the issue, and rerun.

## Outputs

Verified target and result in [Handoff](../../docs/handoff.md). Continue to [5.3](../3_hand_over/skills.md) after verification.
