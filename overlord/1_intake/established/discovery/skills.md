# Established Project Discovery

Stay read-only. For unfamiliar areas, follow [read-a-codebase.md](../../../guides/read-a-codebase.md).

Record current behavior, affected modules, relevant checks, and file evidence in [Established Session Notes](../../../docs/established-session-notes.md). Update [graph.md](../../../tooling/graph.md) with verified architecture when useful. Run `python3 overlord/tooling/work.py map` first and read the pages it writes instead of the source. It reads Rust, Python, JavaScript, TypeScript, Go, C, C++, Java and SQL; for other languages it says so, and you write the graph by hand.
When the route is first-time discovery of an established project, write [roadmap.md](../../../docs/roadmap.md) from the existing code. List each existing module as `### [x] M<N> <name> | depends: <names or none> | gate: baseline | signoff: baseline`, and set `Version:` to the project's current version with four numbers, such as `1.4.2.0`, or `0.0.0.0` when it has none.

At first-time discovery, ask once: “Should I look for unused, repeated and overgrown code before we start?”

- **Look and show me** (recommended): run `python3 overlord/tooling/work.py lean`, follow the first two parts of [tidy.md](../../../guides/tidy.md), show the user what you would do, and put what they want later into the Backlog of the roadmap. Change nothing.
- **Look and tidy up:** add `| tidy: due` to the last existing module in the roadmap, after `signoff: baseline`. The development loop then begins with [3.8](../../../3_development_loop/8_tidy_up/skills.md), before any new work.
- **Not now:** go on.

Ask once as well, when the project has no `docs/specification.md`: “Should I write down how this project works, as a specification?” It is worth it when more than a small change is coming. Yes: ask for the level, run `python3 overlord/tooling/work.py spec --level=LEVEL` with `--file=PATH` for each document that exists, and follow [specification.md](../../../guides/specification.md). What the code does already is described from the code, and such requirements get `- Done: before`. Where the code and an old document differ, ask which is right.

Continue in the route that called discovery.
