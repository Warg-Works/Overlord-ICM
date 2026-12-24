# 1.3 Interview, purpose and functional requirements

## Inputs

- **ref**: [The interview](../../guides/specification.md#2-the-interview), [a document that the user brought](../../guides/specification.md#3-a-document-that-the-user-brought).
- **work**: `docs/specification.md`, the project brief, the user's own documents.

## Process

A project from before v0.10 without a specification: [Stage 1](../skills.md) says how it goes on.

Convert the user's document first, if there is one. Then hold the interview, only about what is still open. Write the answers into the document after each round, so that nothing is lost when the session ends.

Write the sections 1, 2 and 3.1, and from `standard` on 5 and 17. The notes `<!-- write: ... -->` say what belongs there. Delete a note when its section says all that.

A functional requirement is one sentence about what can be observed from outside, with a check that names a situation and its result:

```
- **FR-1**: A visitor can book a seat for a show that is not sold out.
  - Check: With one seat left, two visitors book at the same moment. One gets the seat, the other reads that the show is sold out.
  - From: user
```

`From` says whose idea it was ([why](../../guides/specification.md#2-the-interview)): `user`, or `proposed` by you.

What the user wants later goes into the list too, and its ID under “3.3 Not in this release”.

## Outputs

These sections, written. Next: [1.4](../4_nonfunctional_requirements/skills.md).
