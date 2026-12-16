# Start the Next Release

Use when the cursor is Complete after a handoff and the user asks for the next release or milestone.

## Inputs

- **work**: [roadmap](../../../docs/roadmap.md), `Reference documents` in [Project Info](../../../tooling/info.md#project-info).

## Process

Run `python3 overlord/tooling/work.py next_release` (tool: `overlord_work` with `action:"next_release"`). It copies the finished release's requirements draft, scope, design record, validation results and handoff to `overlord/docs/releases/v<RELEASE>.<MILESTONE>/`, clears them, and reopens intake at [1.3](../../3_functional_requirements/skills.md). It is refused while a workflow is Active or Blocked.

Take this release's requirements from the user's request and the reference documents. Requirement IDs continue after the earlier releases. The architecture graph, component pages, roadmap and check logs carry over, and Stage 2 extends them. The design record starts empty: the finished one stays in its release folder.

## Outputs

Active cursor at 1.3 with session type `Next Release`. Continue through [Stage 1](../../skills.md).
