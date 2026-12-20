# Overlord ICM

![Overlord banner](banner.png)

Overlord is an [ICM](https://arxiv.org/html/2603.16021v2) (Interpretable Context Methodology) workflow for coding agents in Claude Code, OpenCode and Codex. It takes a project from requirements to a tested release.

## Install

Requires Python 3.10 or newer (3.11 for Rust maps).

```
python3 path/to/overlord-ICM/overlord/tooling/update.py --install path/to/project
```

`--tool claude-code`, `--tool codex` or `--tool opencode` installs one tool only.

| Tool | Start |
| --- | --- |
| Claude Code | `claude --agent overlord --effort high` |
| OpenCode | the `overlord` agent |
| Codex | `$overlord` at the start of a prompt |

## What you say

| Say | When |
| --- | --- |
| `approve requirements` | Requirements are right |
| `approve design` | Specification and roadmap are right |
| `approve decision <id>` | You accept a comparison's result |
| `approve module` | You tried the finished module |
| `resume` | |
| `next release` | |

## How it works

1. [Intake](overlord/1_intake/skills.md)
2. [Architecture and planning](overlord/2_architecture_and_planning/skills.md)
3. [Development loop](overlord/3_development_loop/skills.md)
4. [Finalization](overlord/4_finalization/skills.md)
5. [Handoff](overlord/5_handoff_and_deployment/skills.md)

Your project gets `docs/specification.md` and `docs/style-guide.md` from [these templates](overlord/templates/). Only serious problems block a module: lost data, a skipped or wrong approval, a crash, or a break in normal use. The rest goes into the roadmap's Backlog. After two failed bug hunts of a module, the agent asks you.

## Versions

`vR.X.Y.Z`. A finished feature raises Z, a signed-off module Y, the last module of a milestone X, and the final milestone, Omega, R. Lower numbers reset to 0.

## Component maps

| File | Shows |
| --- | --- |
| [`overlord/tooling/graph.md`](overlord/tooling/graph.md) | Data flow and layers |
| `overlord/docs/map/<component>.md` | One component |
| `overlord/docs/map/index.html` | Everything, in the browser |

Supported: Rust, Python, JavaScript, TypeScript, Go, C, C++, Java, SQL.

## Commands

From the project root, `python3 overlord/tooling/work.py <command>`:

| Command | Does |
| --- | --- |
| `status --open` | Opens the status page |
| `update` | Updates Overlord (`--source PATH`, `--dry-run`) |
| `handoff --from claude-code --to codex` | Passes the work to another tool |
| `assign --owner "3.4-code=codex gpt-5 high"` | Changes who does a section |
| `assign --approval 3.7=auto` | Lets Overlord sign off modules |
| `redact --dry-run` | Lists old records that hold your home folder; without `--dry-run` it writes `~` there |

## Settings

| File in `overlord/_config/` | Sets |
| --- | --- |
| [`assignments.md`](overlord/_config/assignments.md) | Tool, model and approval per section |
| [`principles.md`](overlord/_config/principles.md) | Coding principles |
| [`checks.json`](overlord/_config/checks.json) | Check time limits |
| [`affected.json`](overlord/_config/affected.json) | `inputs`: changed files to the tests they need, `{"src/page/**": ["test/page-*.test.js"]}`. `runners`: the command for a kind of test file, `{".js": ["node", "--test"]}` |
| [`notifications.json`](overlord/_config/notifications.json) | Desktop notifications |
| [`branches.json`](overlord/_config/branches.json) | `merge_into_dev`: `user` or `auto`. `copilot_review`: `true` asks Copilot to review pull requests (needs `gh`). Merges into `main` always wait for you |

## Files

| Path | Holds |
| --- | --- |
| `docs/specification.md`, `docs/style-guide.md` | Specification and style guide |
| `overlord/docs/roadmap.md` | Plan and Backlog |
| `overlord/docs/status.html` | Status page |

## Uninstall

```
python3 path/to/overlord-ICM/overlord/tooling/update.py --uninstall path/to/project
```

Keeps your code, `docs/` and the records in `overlord/`; `--records` removes the records too. `--dry-run` previews.

## Local models

OpenCode can let a local Ollama model write files: set `OVERLORD_OLLAMA_MODEL` to its tag ([focus.py](overlord/tooling/focus.py)).

## Working on Overlord

```
python3 -m unittest discover -s tests
python3 overlord/tooling/work.py affected --since origin/main
python3 overlord/tooling/update.py --shipped .
```

The second names the tests that a change reaches, in lists under `overlord/docs/affected/`. Run the third after changing a file under `overlord/` or an entry point (`git add` it first).

[MIT License](LICENSE)
