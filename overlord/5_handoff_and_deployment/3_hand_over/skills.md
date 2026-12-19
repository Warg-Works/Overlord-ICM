# 5.3 Hand it over

## Inputs

- **work**: [Handoff](../../docs/handoff.md) and the passing verification `check_id`.

## Process

In [Handoff](../../docs/handoff.md), record the deliverable, setup and usage, verified targets, and known limitations. Include rollback instructions when applicable. Hand over the build that passed Stage 4, never a new one: record its file name and SHA-256 there.

When the project is deployed somewhere, it goes to staging first and to production after that, each with a written plan to roll back, and each only with the user's yes to exactly that step.

Show the user what is in the release and what is known not to work, and wait for “approve release”, unless this section is on `auto`. Then checkpoint `handoff` with `outcome:"passed"`, `approved:true` and the passing `check_id` to close the cursor. For a failure record `outcome:"failed"` and the exact next action. External delivery requires explicit authorization.

The version has moved on by itself: to the next milestone, such as 0.6.0.0, and after Milestone Omega to the full release, such as 1.0.0.0. When the outline has nothing left and Omega is not planned yet, propose it as the next milestone.

Is the project finished, with no next release planned? Then offer once to take Overlord out of it: `python3 OVERLORD/overlord/tooling/update.py --uninstall PROJECT`, run from another copy of Overlord (`git clone https://github.com/Warg-Works/overlord-ICM.git`), first with `--dry-run`. With `--records` the roadmap, reviews and notes go too. Git keeps all of it, so it can come back.

## Outputs

Completed handoff and closed cursor. For the next release or milestone: [Start the Next Release](../../1_intake/established/next_release/skills.md).
