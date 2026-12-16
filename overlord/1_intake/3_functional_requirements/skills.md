# 1.3 Interview, purpose and functional requirements

## Inputs

- **ref**: [specification.md](../../guides/specification.md), parts 2 and 3.
- **work**: `docs/specification.md`, the project brief, the user's own documents.

## Process

Convert the user's document first, if there is one. Then hold the interview, only about what is still open. Write the answers into the document after each round, so that nothing is lost when the session ends.

Write the sections 1, 2 and 3.1, and from `standard` on 5 and 17. The marks `<!-- write: ... -->` say what belongs there. Delete a mark when its section says all that.

A functional requirement is one sentence about what can be observed from outside, with a check that names a situation and its result:

```
- **FR-1**: A visitor can book a seat for a show that is not sold out.
  - Check: With one seat left, two visitors book at the same moment. One gets the seat, the other reads that the show is sold out.
```

What the user wants later goes into the list too, and its ID under “3.3 Not in this release”.

## Outputs

These sections without open marks. Next: [1.4](../4_nonfunctional_requirements/skills.md).
