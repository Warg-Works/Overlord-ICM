# 5.1 Prepare the deliverable

## Inputs

- **ref**: approved scope.
- **work**: validated deliverable, [Validation Results](../../docs/validation-results.md).

## Process

The writer brings the README, changelog, release notes and [Handoff](../../docs/handoff.md) up to date from the finished work, by the README rule of [3.6](../../3_development_loop/6_validate_module/document/skills.md); the planner does the rest of Stage 5. Prepare the agreed source or package using its documented commands. What users get holds neither tests nor Overlord. When Overlord is in git, `.gitattributes` keeps it out of `git archive` and of the source downloads of a release on GitHub; add its lines if somebody copied it by hand and they are missing, and the tests the same way in every project. Every other package has its own settings. List what is in each one, such as with `git archive HEAD | tar -t`, `npm pack --dry-run`, `cargo package --list`, or the files of an installer or an image: no `overlord/`, `.claude/agents/overlord.md`, `.agents/skills/overlord/` or `.opencode/`. In git, tests stay on every branch, and Overlord too where it is in git. Record setup, configuration names, and where to find the deliverable in [Handoff](../../docs/handoff.md). For a native project also read [native](./native/skills.md).

## Outputs

A local deliverable with reproducible instructions. Continue to [5.2](../2_verify_target_environment/skills.md).
