# 1.5 Confirm requirements

## Inputs

- **ref**: [The second reader](../../guides/specification.md#4-the-second-reader).
- **work**: `docs/specification.md`.

## Process

A project from before v0.10 without a specification: [Stage 1](../skills.md) says how it goes on.

Run `python3 overlord/tooling/work.py spec`. It names what is still open. From `standard` on let a second agent read it, correct it, and record the result. When nothing is open, the same command moves the cursor here.

Show the user the link to the document and, in at most ten lines: what it will do, what it will not do, what is in this release, and everything that you decided for them (`proposed` in the result). Ask for the approval ([Asking the user](../../agent.md#asking-the-user)). Their changes go into the document, also those that they made in the file themselves. Then run `work.py spec` again: an approval counts only for the text that this command saw last.

On approval, Overlord notes in [Scope and Acceptance](../../docs/scope-and-acceptance.md) which wording of each requirement the user accepted. The requirements themselves stay only in the specification.

## Outputs

Approved part 1 of the specification. Next: [2.1](../../2_architecture_and_planning/1_user_flows/skills.md).
