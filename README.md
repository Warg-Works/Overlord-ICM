# Overlord ICM

![Overlord banner](banner.png)

Overlord is an [ICM](https://arxiv.org/html/2603.16021v2) (Interpretable Context Methodology) workflow for coding agents in Claude Code, OpenCode and Codex. It takes a project from requirements to a tested release in fixed steps. The agent reads the instructions of the current step, records decisions and progress in plain files, and loads a guide only when the step needs it. Work is planned in a roadmap you approve, built test first, and counts as done only with a recorded check. A new session continues with `resume`.

## Install

You need Python 3.10 or newer. Maps of Rust code need 3.11.

```
python3 path/to/overlord-ICM/overlord/tooling/update.py --install path/to/project
```

This adds Overlord to a new or existing project and replaces nothing. `--tool claude-code`, `--tool codex` or `--tool opencode` limits it to one tool's entry point. Copying `overlord/` and the tool's folder by hand works too.

| Tool | Folder | Start |
| --- | --- | --- |
| Claude Code | [`.claude/`](.claude/) | `claude --agent overlord --effort high`, then describe your project |
| OpenCode | [`.opencode/`](.opencode/) | Choose the `overlord` agent |
| Codex | [`.agents/`](.agents/) | Begin a prompt with `$overlord` |

All tools follow the same [agent prompt](overlord/agent.md) and [guides](overlord/guides/).

## What you say

The agent waits for these replies. Claude Code shows them as a question form.

| Say | When |
| --- | --- |
| `approve requirements` | The requirements are right |
| `approve design` | Specification, style guide and roadmap are right. Building starts |
| `approve decision <id>` | You accept the result of a comparison, such as a library |
| `approve module` | You tried a finished module. Anything else you say becomes tasks |
| `resume` | Continue saved work |
| `next release` | Start the next release after a handoff |

If you tell it to go on without you, modules it signs off are marked `review: pending` until you approve them.

## How it works

1. [Intake](overlord/1_intake/skills.md): interview, requirements and their checks.
2. [Architecture and planning](overlord/2_architecture_and_planning/skills.md): design, roadmap, project setup. The first release with screens also gets a style guide.
3. [Development loop](overlord/3_development_loop/skills.md): one module at a time.
4. [Finalization](overlord/4_finalization/skills.md): full suite, fixes, each requirement checked.
5. [Handoff](overlord/5_handoff_and_deployment/skills.md): a verified local handoff. Deploying elsewhere needs your go-ahead.

The specification (`docs/specification.md`) and style guide (`docs/style-guide.md`) belong to your project and have the same sections everywhere ([specification](overlord/templates/specification.md), [style guide](overlord/templates/style-guide.md)). The specification has three levels, prototype, standard and technical, and can be raised later. Screens must meet WCAG 2.2 AA ([accessibility](overlord/guides/accessibility.md)).

In the loop, each task starts with a failing test. A finished module is hunted for bugs, documented, and reviewed by an agent that did not build it; then you try it. Only serious problems block: lost data, a skipped or wrong approval, a crash, or something that breaks in normal use. The rest goes into the roadmap's Backlog. After two failed hunts of a module, the agent asks you.

In git, each module has its own branch. It goes into `dev` when approved, and `dev` into `main` when a milestone is done.

## Versions

Work has fixed names: milestones A, B, C, then Omega, the final check before a release; modules `M1`; features `M1.2`; tasks `M1.2.3`.

The version is `vR.X.Y.Z`. A finished feature raises Z, a signed-off module Y, the last module of a milestone X, and Omega R. The numbers after it reset to 0.

## Component maps

Overlord maps Rust, Python, JavaScript, TypeScript, Go, C, C++, Java and SQL from the source:

| File | Shows |
| --- | --- |
| [`overlord/tooling/graph.md`](overlord/tooling/graph.md) | Data flow and layers. Written partly by hand |
| `overlord/docs/map/<component>.md` | One component: files, tests, neighbours, main types |
| `overlord/docs/map/index.html` | All of it in the browser, as layers or as a web |

Every gate rebuilds the maps.

## Status page

`overlord/docs/status.html` shows what waits for you and the progress of each milestone. `python3 overlord/tooling/work.py status --open` opens it. A desktop notification appears when something waits for you.

## Commands

The agent runs these from the project root as `python3 overlord/tooling/work.py <command>`.

| Command | Does |
| --- | --- |
| `resume` | Shows the saved step and what comes next |
| `roadmap` | Shows the current module |
| `gate --verify` | Lists ticked items without valid evidence |
| `spec`, `style` | Lists what is open in the specification or style guide |
| `affected` | Names components a change can break, and the tests to run first |
| `plant` | Plants bugs to test the tests |
| `lean` | Names likely bloat |
| `handoff --from claude-code --to codex` | Passes the current step to another tool |
| `assign --owner "3.4-code=codex gpt-5 high"` | Changes who does which section. `--approval 3.7=auto` lets Overlord sign off modules |
| `map` | Rebuilds the component maps |
| `compact` | Shortens check logs |

## Settings

| File in `overlord/_config/` | Sets |
| --- | --- |
| [`principles.md`](overlord/_config/principles.md) | Coding principles |
| [`assignments.md`](overlord/_config/assignments.md) | Which tool and model does each section, and which approvals are yours (`user`) or Overlord's (`auto`) |
| [`checks.json`](overlord/_config/checks.json) | Check time limits: 25 seconds by default, 300 at most |
| [`notifications.json`](overlord/_config/notifications.json) | Desktop notifications on or off |
| [`branches.json`](overlord/_config/branches.json) | `"merge_into_dev": "auto"` lets Overlord merge finished modules into `dev` once the server checks pass. `"copilot_review": true` has GitHub Copilot review its pull requests (needs `gh`). Merges into `main` always wait for you |

## Where things live

| Path | Holds |
| --- | --- |
| `overlord/tooling/info.md` | Project profile and the saved step |
| `docs/specification.md`, `docs/style-guide.md` | Your specification and style guide |
| `overlord/docs/roadmap.md` | The plan, with evidence for every ticked box, and the Backlog |
| `overlord/docs/modules/`, `checks/`, `reviews/` | Briefs, check logs and reviews, one file per module |
| `overlord/docs/session-notes.md` | Your standing instructions and what the agent learned about the project |
| `overlord/docs/releases/` | Finished releases |

## Update

Ask the agent to update Overlord, or run `python3 overlord/tooling/work.py update`, preferably between modules. `--source PATH` uses a local copy; `--dry-run` only shows what would change. Your settings and records stay. If you changed a workflow file, the update stops and names it. Nothing is committed.

## Uninstall

```
python3 path/to/overlord-ICM/overlord/tooling/update.py --uninstall path/to/project
```

Your code, `docs/` and the records in `overlord/` stay; `--records` removes the records too. `--dry-run` shows what would go. Nothing is committed.

## Local models

In OpenCode a local Ollama model can write files. Set `OVERLORD_OLLAMA_MODEL` to the model's tag; see [focus.py](overlord/tooling/focus.py).

## Working on Overlord

Run `python3 -m unittest discover -s tests`. After changing a file under `overlord/` or an entry point, `git add` it and run `python3 overlord/tooling/update.py --shipped .` to update `overlord/tooling/shipped.txt`.

[MIT License](LICENSE)
