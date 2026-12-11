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

All three entry points use the [shared agent prompt](overlord/agent.md). OpenCode uses `overlord_intake` for requirements, `overlord_work` for design and resume, and `overlord_checkpoint` to save verified work. Claude Code and Codex call the Python helpers from the shell. Also copy [`.opencode/skills/`](.opencode/skills/) if you want their adapters to read the six specialist skill files on demand.

Review the saved requirements draft and say `approve requirements`. When no stack is specified, review the applicable defaults in the saved design. Say `approve design` to confirm the design and stack before implementation. Say `Resume` to pick up saved work. In OpenCode, say `Finish the approved plan` to continue an approved new project from its saved step. Overlord retries a stalled step once per change in work or check status. At setup, `overlord_setup` lets local Ollama create the launch files and suggest a startup check. Use `overlord_check` (or `work.py check` from a terminal) to run project checks from their documented directory and record evidence for checkpoints.

OpenCode exposes `overlord_file` for its active Ollama model. From a shell, set `OVERLORD_OLLAMA_MODEL` to its exact active model tag to enable focused file generation. The optional [file writer](overlord/tooling/focus.py) sends the named references to Ollama on loopback. The [slice planner](overlord/tooling/focus_plan.py) saves resumable work under `overlord/docs/focus-plans/`. Run the project checks separately to verify its output.

## Process

For visual projects, Step 4.6 saves a UI/UX plan and rendered preview in `overlord/docs/`. OpenCode can capture a local HTML mockup with `overlord_ui_preview`. The same tool is available from the terminal as `python3 -B overlord/tooling/ui_preview.py path/to/mockup.html`. It uses installed Chromium. Review the rendered subject, actions, and layout before implementation. Validation checks them in the running app, along with the planned keyboard and recovery paths.

1. Intake
2. Project Brief
3. Requirements and Scope
4. Design
5. Implementation
6. Testing
7. Validation
8. Release and Handoff, when applicable

## Project records

- [`overlord/tooling/info.md`](overlord/tooling/info.md) holds the project profile, resume cursor, and implementation log.
- [`overlord/tooling/graph.md`](overlord/tooling/graph.md) maps the architecture with a Mermaid diagram and component index.
- [`overlord/docs/`](overlord/docs/) holds requirements, design notes, test and validation results, and handoff notes.

Each stage lists its inputs and outputs so a new session can load the current work and resume from its recorded checks.
