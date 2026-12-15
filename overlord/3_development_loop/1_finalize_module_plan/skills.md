# 3.1 Finalize module plan

## Inputs

- **ref**: [principles.md](../../_config/principles.md).
- **work**: [roadmap](../../docs/roadmap.md), [feedback](../../docs/feedback.md), [architecture graph](../../tooling/graph.md).

## Process

Run `python3 overlord/tooling/work.py gate --verify` (tool: `overlord_work` with `action:"gate"`, `verify:true`). Read the module from the `roadmap_slice` (`python3 overlord/tooling/work.py roadmap`, tool: `overlord_work` with `action:"roadmap"`). Pull Backlog items targeting this module (or file them under a later one). Re-check the module's `depends:`. If a dependency points to an unbuilt module, reorder the roadmap. Renumber only unstarted modules; never change a started or signed-off ID.

If order or scope changed, run `gate --verify` again (same command), show the roadmap diff, and wait for approval. Otherwise continue.

## Outputs

Updated [roadmap](../../docs/roadmap.md). Next: [3.2](../2_features/skills.md).
