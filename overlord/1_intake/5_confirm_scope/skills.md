# 1.5 Confirm requirements

## Inputs

- **ref**: [specification.md](../../guides/specification.md), part 4.
- **work**: `docs/specification.md`.

## Process

Run `python3 overlord/tooling/work.py spec`. It names what is still open. From `standard` on let somebody read it cold, correct it, and record the reading. When nothing is open, the same command moves the cursor here.

Show the user the link to the document and, in at most ten lines: what it will do, what it will not do, what is in this release, and everything that you decided for them. Ask for the approval ([Asking the user](../../agent.md#asking-the-user)). Their changes go into the document, also those that they made in the file themselves. Then run `work.py spec` again: an approval counts for the text as it was at that moment.

On approval, Overlord copies the requirements of this release with their checks to [Scope and Acceptance](../../docs/scope-and-acceptance.md), which its tools read. Do not edit that copy.

## Outputs

Approved part 1 of the specification. Next: [2.1](../../2_architecture_and_planning/1_user_flows/skills.md).
