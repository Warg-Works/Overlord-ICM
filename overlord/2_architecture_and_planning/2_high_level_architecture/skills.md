# 2.2 Define high-level architecture

## Inputs

- **work**: `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md) and the flows in the [Design Record](../../docs/design-record.md)).

## Process

Write the sections 6 and 11 of `docs/specification.md`, and what else this level asks of the whole system: 9, 10, 13. Design the smallest set of parts and data flows that satisfies scope. Follow [architecture.md](../../guides/architecture.md): find the few hard parts, propose the plain option and at most two [patterns](../../guides/patterns.md) for each, let a second agent argue against it once, and decide. For an engine, simulation, library or command-line tool in a compiled language, also read [native](./native/skills.md).

Honor a user-selected or existing stack. If none is selected, pass applicable `stack_needs` to `overlord_work propose_stack`:

- `script`: a quick script, or machine learning (Python).
- `cli`: a command-line tool, and `native`: a native program (Rust).
- `web_ui`: pages (React, TypeScript).
- `desktop_ui`: a desktop app (Rust with Tauri, React for the screens).
- A server is one of two. Give the reason in one sentence, in the decision on the stack. `backend_api` (FastAPI): an ordinary site or API that mostly reads and writes a database, or one that uses Python's data and AI libraries. `backend_heavy` (Rust): heavy computing, very many open connections, tight response times, or proofs of the code.
- Data gets the simplest that fits, never a database just to have one. Nothing is saved: none. Settings or little data with one writer: a file such as JSON; write a new file and swap it in, so that a crash never ruins the old one. A local app with more data or searching: `local_db` (SQLite). A server with users or several writers: `relational_db` (PostgreSQL).

Match every user-facing screen, form or navigation control to a UI category, alongside any backend or storage.

Keep three lists, and write “None” where there is nothing. They go where [Stage 2](../skills.md) says:

- `## Patterns`: the table from [architecture.md](../../guides/architecture.md), with the plain option that was rejected and why.
- `## Decisions`: each choice that would be costly to reverse, with an ID that stays in the next releases ([form and place](../../guides/specification.md#5-while-it-is-being-built)).
- `## Assumptions`: what the design takes for granted, such as a graphics API or one user at a time, and what happens if it is wrong.

Review the stack in the [Design Record](../../docs/design-record.md) before confirming it in [Project Info](../../tooling/info.md#project-info).

## Outputs

Stack in the [Design Record](../../docs/design-record.md) and [Project Info](../../tooling/info.md#project-info). Next: [2.3](../3_modules_and_interfaces/skills.md).
