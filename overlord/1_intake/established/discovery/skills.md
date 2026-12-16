# Established Project Discovery

Stay read-only. For unfamiliar areas, load the `codebase-review` skill. If it is unavailable, read the applicable project instructions, relevant entry points, and existing checks.

Record current behavior, affected modules, relevant checks, and file evidence in [Established Session Notes](../../../docs/established-session-notes.md). Update [graph.md](../../../tooling/graph.md) with verified architecture when useful. Run `python3 overlord/tooling/work.py map` first and read the pages it writes instead of the source. It reads Rust, Python, JavaScript, TypeScript, Go, C, C++, Java and SQL; for other languages it says so, and you write the graph by hand.
When the route is first-time discovery of an established project, write [roadmap.md](../../../docs/roadmap.md) from the existing code. List each existing module as `### [x] M<N> <name> | depends: <names or none> | gate: baseline | signoff: baseline`, and set `Version:` to the project's current version with four numbers, such as `1.4.2.0`, or `0.0.0.0` when it has none.

Continue in the route that called discovery.
