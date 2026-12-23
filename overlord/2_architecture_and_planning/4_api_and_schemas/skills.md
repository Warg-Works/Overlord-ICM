# 2.4 Define APIs and schemas

## Inputs

- **work**: `docs/specification.md` (without one: the [Design Record](../../docs/design-record.md)).

## Process

From `standard` on, add a record for each interface to section 7 ([example](../../guides/specification.md#6-an-example)) and write section 8; for `technical` also 12 and 14, with the choice of [proofs](../../guides/specification.md#1-the-level). What others depend on is written so exactly that two teams could build the two sides apart.

Record affected interfaces, callers, inputs, results, and errors. Include authorization and compatibility as needed, or record a skip when there are no affected APIs.

Document relevant data shapes, ownership, validation, compatibility, and migration. Record a skip when no schema or contract changes.

## Outputs

Interfaces and data shapes in the specification. Next: [2.5](../5_ui_and_ux/skills.md).
