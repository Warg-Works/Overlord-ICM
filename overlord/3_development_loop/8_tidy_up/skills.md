# 3.8 Tidy up

Due when a milestone is complete, before `dev` goes into `main`, and at the start of an existing project if the user wants it (`tidy: due` on a signed module of the roadmap).

## Inputs

- **ref**: [tidy.md](../../guides/tidy.md), [patterns.md](../../guides/patterns.md).
- **work**: the [architecture graph](../../tooling/graph.md) and the pages of the components that `lean` names.

## Process

1. `python3 overlord/tooling/work.py tidy --id=<module>` before any change. It remembers the code as it is now, and returns the changes of the milestone and the places to look at (`lean`).
2. Follow [tidy.md](../../guides/tidy.md): look first, choose at most five, change one at a time.
3. Have a quality check of the changes done (`quality --id=<module>`, [3.6](../6_validate_module/skills.md)). Nothing is worth it: go on, and say why in the record.
4. Run the whole suite once, as no module did: `python3 overlord/tooling/work.py check --id=<module>`. Repair what fails and run the same command again: it runs only what failed. Where [pipeline.json](../../_config/pipeline.json) has steps for a milestone, it runs these. After the last module of the roadmap Stage 4 does it.

## Outputs

`python3 overlord/tooling/work.py tidy --id=<module> --outcome=passed --markdown-file=PATH` with what was changed, what was left and why, and measurements before and after. The user does not want it: `--outcome=skipped --approved`. Then do what `merge` says ([Branches](../../agent.md#branches)).
