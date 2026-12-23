# 1.2 Project brief and level of the specification

## Inputs

- **ref**: [The level](../../guides/specification.md#1-the-level), [a document that the user brought](../../guides/specification.md#3-a-document-that-the-user-brought).
- **work**: the user’s description, and any outline, specification or design that they have.

## Process

Use the user’s description. Ask “What should the project do?” only if the goal is missing. Capture a name, audience, or stack if supplied. Carry concrete requirements into 1.3 without asking for them again.

Then ask two things in one call, with the question of `ask_team` when the result has it:

1. “How thorough should the specification be?” Prototype, standard or technical. Recommend one for this project and say why.
2. “Do you have a document already?” An outline, a specification, notes, or none. Look into the project for one first. Ask them to put the file into the project, such as into `docs/`.

Run `python3 overlord/tooling/work.py spec --level=LEVEL`, with `--file=PATH` for each document that they have. It writes `docs/specification.md` with the sections of this level. Record their documents under `Reference documents` in [Project Info](../../tooling/info.md#project-info).

Say which model fits the level and whether it differs from the one that is working. If the user wants to change, `assign` the steps `1`, `2-arch` and `2.6` and [hand over](../../agent.md#handoff) now, before anything is written.

If their document covers more than one release, all of it goes into the specification. Ask which part this release delivers; write the rest in 3.1 and 3.2 too, and put its IDs under “3.3 Not in this release”.

For an engine, simulation, library or command-line tool in a compiled language, also read [native](./native/skills.md).

## Outputs

Brief (goal, name, audience, stack) and `docs/specification.md` with its open sections. Next: [1.3](../3_functional_requirements/skills.md).
