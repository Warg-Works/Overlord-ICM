# Established Project Discovery

Stay read-only. For unfamiliar areas, load the `codebase-review` skill. If it is unavailable, read the applicable project instructions, relevant entry points, and existing checks.

Record current behavior, affected modules, relevant checks, and file evidence in [Established Session Notes](../../../docs/established-session-notes.md). Update [graph.md](../../../tooling/graph.md) with verified architecture when useful. In a project with a root `Cargo.toml`, run `python3 overlord/tooling/work.py map` first and read the pages it writes instead of the source.
When the route is first-time discovery of an established project, write [roadmap.md](../../../docs/roadmap.md) from the existing code. List each existing module as `### [x] <MASTER>.<N> M<N> <name> | depends: <ids or none> | gate: baseline | signoff: baseline`, with MASTER the project's current release (or 1). Set `Version:` to that release.

Continue in the route that called discovery.
