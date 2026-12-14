# Overlord ICM

![Overlord banner](banner.png)

## About

Overlord is my take on a drop-in ICM (Interpretable Context Methodology) for software projects. Think of it as a choose-your-own-adventure workflow for a coding agent. One agent reads the instructions for the current step, records decisions, and loads specialist guidance when it needs it. See [the ICM paper](https://arxiv.org/html/2603.16021v2) for the methodology.

## Getting Started

Copy `overlord/` into your project root and have `python3` available. Copy the matching entry point alongside it:

| Harness | Also copy | Start |
| --- | --- | --- |
| OpenCode | [`.opencode/`](.opencode/) | Select the `overlord` agent and describe your project, or type `Start`. |
| Claude Code | [`.claude/`](.claude/) | Run `claude --agent overlord` from the project root, then describe your project. |
| Codex CLI or Codex desktop | [`.agents/`](.agents/) | Open the project and start a prompt with `$overlord` and your goal. |

All three entry points use the [shared agent prompt](overlord/agent.md). OpenCode uses `overlord_intake` for requirements, `overlord_work` for design, roadmap gates and resume, and `overlord_checkpoint` to save testing, validation and handoff results. Claude Code and Codex call the Python helpers from the shell. Also copy [`.opencode/skills/`](.opencode/skills/) if you want their adapters to read the six specialist skill files on demand.

**Upgrading from v0.1:** v0.1 projects mid-run are not migrated to the v0.2 stages and roadmap. For a new project, replace `overlord/` entirely with the v0.2 copy instead of merging the two.

Review the saved requirements draft and say `approve requirements`. When no stack is specified, review the applicable defaults in the saved design. Say `approve design` to confirm the design and stack before implementation. Say `approve module` after checking each module Overlord builds. Say `Resume` to pick up saved work and continue an approved project from its saved step. Overlord retries a stalled step once per change in work or check status. At setup, `overlord_setup` lets local Ollama create the launch files and suggest a startup check. Use `overlord_check` (or `work.py check` from a terminal) to run project checks from their documented directory and record evidence for checkpoints.

OpenCode exposes `overlord_file` for its active Ollama model. From a shell, set `OVERLORD_OLLAMA_MODEL` to its exact active model tag to enable focused file generation. The optional [file writer](overlord/tooling/focus.py) sends the named references to Ollama on loopback. The [slice planner](overlord/tooling/focus_plan.py) saves resumable work under `overlord/docs/focus-plans/`. Run the project checks separately to verify its output.

## Process

For visual projects, Step 2.5 saves a UI/UX plan and rendered preview in `overlord/docs/`. OpenCode can capture a local HTML mockup with `overlord_ui_preview`. The same tool is available from the terminal as `python3 -B overlord/tooling/ui_preview.py path/to/mockup.html`. It uses installed Chromium. Review the rendered subject, actions, and layout before building. Validation checks them in the running app, along with the planned keyboard and recovery paths.

1. [Intake](overlord/1_intake/skills.md): brief, requirements and confirmed scope.
2. [Architecture and Planning](overlord/2_architecture_and_planning/skills.md): flows, modules, interfaces, UI, the [roadmap](overlord/docs/roadmap.md), then project setup.
3. [Development Loop](overlord/3_development_loop/skills.md): build the roadmap one module at a time.
4. [Finalization](overlord/4_finalization/skills.md): full test suite, fixes, validation against scope.
5. [Handoff and Deployment](overlord/5_handoff_and_deployment/skills.md): local handoff; external deployment needs explicit authorization.

### Development loop

For each module in the roadmap: finalize its plan (3.1), write its features (3.2) and tasks (3.3), then build each task test-first (3.4): a failing check, then a passing one. Validate each feature (3.5) and the module with the full suite (3.6). At 3.7 you try the module. Feedback adds items and reopens it. `approve module` signs it off and starts the next. Only `work.py gate` ticks a roadmap box, and only with matching check evidence. `gate --verify` catches a hand-ticked box.

### Versioning

Every roadmap item's ID is its version, `MASTER.MAJOR.MINOR.TASK`:

| Part | Meaning | Rule |
|---|---|---|
| MASTER | project release | `0` during development; `1` at first handoff; +1 per later release |
| MAJOR | module | module number in roadmap order, starting at 1 |
| MINOR | feature | feature number within its module, starting at 1 |
| TASK | task | task number within its feature, starting at 1 |

`0.2.3.4` is module 2, feature 3, task 4. `0.0.0.0` means the project is set up. The current version is the last item the gate passed.

### Tests

`python3 -m unittest discover -s tests -v`

## Project records

- [`overlord/tooling/info.md`](overlord/tooling/info.md) holds the project profile, resume cursor, and implementation log.
- [`overlord/tooling/graph.md`](overlord/tooling/graph.md) maps the architecture with a Mermaid diagram and component index.
- [`overlord/docs/roadmap.md`](overlord/docs/roadmap.md) holds the versioned plan and gate evidence.
- [`overlord/_config/assignments.md`](overlord/_config/assignments.md) says which harness and model runs each step (default: any). Harnesses take turns: when the next step belongs to another, the agent logs a note in [`overlord/docs/handoff-log.md`](overlord/docs/handoff-log.md) and stops; open that harness and say resume.
- [`overlord/docs/`](overlord/docs/) holds requirements, design notes, test and validation results, and handoff notes.

Each stage lists its inputs and outputs so a new session can load the current work and resume from its recorded checks.
