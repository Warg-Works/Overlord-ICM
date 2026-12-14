# 3.1 Finalize module plan

## Inputs

- **ref**: [principles.md](../../_config/principles.md).
- **work**: [roadmap](../../docs/roadmap.md), [feedback](../../docs/feedback.md), [architecture graph](../../tooling/graph.md).

## Process

Run `python3 -B overlord/tooling/work.py gate --verify`. Pull Backlog items targeting this module (or file them under a later one). Re-check the module's `depends:`. If a dependency points to an unbuilt module, reorder the roadmap. Renumber only unstarted modules; never change a started or signed-off ID.

If order or scope changed, run `gate --verify` again, show the roadmap diff, and wait for approval. Otherwise continue.

## Outputs

Updated [roadmap](../../docs/roadmap.md). Next: [3.2](../2_features/skills.md).
