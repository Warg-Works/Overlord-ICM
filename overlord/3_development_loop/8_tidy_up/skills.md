# 3.8 Tidy up

Due when a milestone is complete, before `dev` goes into `main`, and at the start of an existing project if the user wants it (`tidy: due` on a signed module of the roadmap).

## Inputs

- **ref**: [tidy.md](../../guides/tidy.md), [patterns.md](../../guides/patterns.md).
- **work**: the [architecture graph](../../tooling/graph.md) and the pages of the components that `lean` names.

## Process

1. `python3 overlord/tooling/work.py tidy --id=<module>` before any change. It remembers the code as it is now, and returns the changes of the milestone and the places to look at (`lean`).
2. Follow [tidy.md](../../guides/tidy.md): look first, choose at most five, change one at a time.
3. Nothing is worth it: record that, with the reason. Otherwise run the whole suite as a check with `--id=<module>`, have the changes hunted (`hunt --id=<module>`, [3.6](../6_validate_module/skills.md)), and record.

## Outputs

`python3 overlord/tooling/work.py tidy --id=<module> --outcome=passed --markdown-file=PATH` with what was changed, what was left and why, and measurements before and after. The user does not want it: `--outcome=skipped --approved`. Then do what `merge` says ([Branches](../../agent.md#branches)).
