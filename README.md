# Overlord ICM

![Overlord banner](banner.png)

Overlord is an [ICM](https://arxiv.org/html/2603.16021v2) (Interpretable Context Methodology) workflow for coding agents in Claude Code, OpenCode and Codex. It takes a project from requirements to a tested release.

## Install

Requires Python 3.10 or newer (3.11 for Rust maps).

```
python3 path/to/overlord-ICM/overlord/tooling/update.py --install path/to/project
```

`--tool claude-code`, `--tool codex` or `--tool opencode` installs one tool only.

`.gitignore` keeps Overlord out of your commits, so Git doesn't back up the roadmap and records. To commit them with your project, add `--in-git`, or say that you work in a team when Overlord asks.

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

## Commands

From the project root, `python3 overlord/tooling/work.py <command>`:

| Command | Does |
| --- | --- |
| `status --open` | Opens the status page |
| `update` | Updates Overlord (`--source PATH`, `--dry-run`) |
| `merge` | Before a branch goes into `dev`: brings `dev` in, so that Overlord's files don't conflict on GitHub |
| `handoff --from claude-code --to codex` | Passes the work to another tool |
| `assign --owner "3.4-code=codex gpt-5 high"` | Changes who does a section |
| `assign --approval 3.7=auto` | Lets Overlord sign off modules |
| `in_git --on` | Commits Overlord with your project. `--off` keeps it out, as long as no branch has it |
| `redact --dry-run` | Lists old records that hold your home folder; without `--dry-run` it writes `~` there |

## Settings

| File in `overlord/_config/` | Sets |
| --- | --- |
| [`assignments.md`](overlord/_config/assignments.md) | Tool, model and approval per section |
| [`principles.md`](overlord/_config/principles.md) | Coding principles |
| [`checks.json`](overlord/_config/checks.json) | Checks have no time limit. `stop_after_silent_minutes`: stops one that writes nothing for so long, `30` or `"never"`. `batch`: test files run in several processes, as many at once as the computer has room for; `{"alone": {"tests/timing/*": "measures time"}}` names those that run by themselves, `false` turns it off. `crash_reports`: `true` lets the system report and dump what crashes in a test, which is off |
| [`limits.json`](overlord/_config/limits.json) | Failed tries of a task before the fixer takes over (`builder_tries`), the fixer's patches a round (`fixer_patches`) and rounds (`fixer_rounds`), failed bug hunts of a module before fixing and hunting again is weighed against going on (`failed_hunts`), and the most hunts a module gets (`max_hunts`): when the last fails, its findings become a follow-up module |
| [`affected.json`](overlord/_config/affected.json) | `inputs`: changed files to the tests they need, `{"src/page/**": ["test/page-*.test.js"]}`. `runners`: the command for a kind of test file, `{".js": ["node", "--test"]}` |
| [`notifications.json`](overlord/_config/notifications.json) | Desktop notifications |
| [`branches.json`](overlord/_config/branches.json) | `merge_into_dev`: `user` or `auto`. `copilot_review`: `true` asks Copilot to review pull requests (needs `gh`). Merges into `main` always wait for you |

## Files

| Path | Holds |
| --- | --- |
| `docs/specification.md`, `docs/style-guide.md` | Specification and style guide |
| `overlord/docs/roadmap.md` | Plan and Backlog |
| `overlord/docs/status.html` | Status page |
| `overlord/docs/map/index.html` | Component map (Rust, Python, JavaScript, TypeScript, Go, C, C++, Java, SQL) |

## Uninstall

```
python3 path/to/overlord-ICM/overlord/tooling/update.py --uninstall path/to/project
```

Your code, `docs/` and the records in `overlord/` stay; `--records` removes the records too. `--dry-run` previews.

## Local models

OpenCode can let a local Ollama model write files: set `OVERLORD_OLLAMA_MODEL` to its tag.

## Working on Overlord

```
python3 -m unittest discover -s tests
python3 overlord/tooling/work.py affected --since origin/main   # the tests that a change reaches
python3 overlord/tooling/update.py --shipped .                  # after a change of Overlord's files; git add them first
```

[MIT License](LICENSE)
