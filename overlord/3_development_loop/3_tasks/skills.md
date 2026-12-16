# 3.3 Tasks

## Inputs

- **ref**: [principles.md](../../_config/principles.md).
- **work**: `docs/modules/M<n>.md`, [roadmap](../../docs/roadmap.md).

## Process

Break each feature into tasks. One task is one observable behavior with its own acceptance test. Tasks in one feature may share a test file where the stack builds every test file separately (Rust integration tests). Add each to the roadmap as `  - [ ] <feature id>.K T <title> | test: <path>` and to `M<n>.md`.

When the work is a comparison that ends in a choice (a library, a format, a rendering path), write an evaluation task instead: `  - [ ] <feature id>.K E <title> | report: <path>`. The report lives in the project, outside `overlord/`. A task has `test:` or `report:`, never both.

## Outputs

Roadmap tasks, each with `test:` or `report:`. Next: [3.4](../4_build_task/skills.md).
