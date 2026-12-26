# Settings, commands and files

## Commands

From the root of your project, `python3 overlord/tooling/work.py <command>`:

| Command | Does |
| --- | --- |
| `status --open` | Opens the status page |
| `update` | Updates Overlord (`--source PATH`, `--dry-run`). While a module is being built it waits and comes before the next one (`--now`, `--cancel`). `--dry-run` names that module |
| `move --to FOLDER` | Takes the project to a new folder, with its open work and module folders. The old folder stays and says where the project is (`--dry-run` previews) |
| `merge` | Before a branch goes into `dev`: brings `dev` in, so that Overlord's files don't conflict on GitHub. `--approved --markdown "YOUR WORDS"` writes down your yes to exactly this merge, `--cancel` takes it back |
| `wait --id M5 --markdown "QUESTION"` | Lets a module, feature or task wait for you, for something outside (`--for outside`) or for another one (`--for M4`), while the rest goes on. `--outcome passed --markdown "ANSWER"` ends it. `--outcome merged`: a finished module is in `dev`, where Git cannot tell |
| `rule --markdown "Ask before a new library"` | Keeps what you want from now on in front of every agent, in this project or `--everywhere`. `--cancel` takes it back |
| `cleanup` | Removes what finished modules left behind. `--dry-run` lists what goes, what it asks about and what stays, with sizes and reasons. `--approved --file NAME` removes what it asked about |
| `handoff --from claude-code --to codex` | Passes the work to another tool |
| `assign --owner "3.4-code=codex gpt-5 high"` | Changes who does a section |
| `assign --owner "second-hunter=opencode opus high"` | Names who does the quality check of a module when the provider of the first tester (the role `hunter`) refuses, or its usage limit is reached: a model of another provider. With `none`, as at first, Overlord asks you then |
| `assign --approval 3.7=auto` | Lets Overlord sign off modules |
| `issues` | Lists what people reported on GitHub, and sends the plan there. `--id 12` shows one, `--take 12 --approved` puts it into the Backlog, `--decline 12 --approved` hides it until it changes. `--set reported_issues=on` changes a setting |
| `limits --set max_hunts=2` | Changes a limit of `limits.json`; a higher one needs your yes, `--approved`. Without `--set` it lists each with its value, default, range and meaning |
| `in_git --on` | Commits Overlord with your project. `--off` keeps it out, as long as no branch has it |
| `spec --decisions-to-files` | Gives each decision of an older specification a file of its own (`--dry-run` previews) |
| `redact --dry-run` | Lists old records that hold your home folder; without `--dry-run` it writes `~` there |

## Settings

| File in `overlord/_config/` | Sets |
| --- | --- |
| [`assignments.md`](../overlord/_config/assignments.md) | Tool, model and approval per section |
| [`principles.md`](../overlord/_config/principles.md) | Coding principles |
| [`checks.json`](../overlord/_config/checks.json) | Checks have no time limit. `stop_after_silent_minutes`: stops one that writes nothing for so long, `30` or `"never"`. `batch`: test files run in several processes, as many at once as the computer has room for; `{"alone": {"tests/timing/*": "measures time"}}` names those that run by themselves, `false` turns it off. `crash_reports`: `true` lets the system report and dump what crashes in a test, which is off. `cores`: how many threads of the processor all checks of this project may use, such as `8`; without it as many as are free. macOS can't hold a program to that: there Overlord starts no more test files or workers at once, and a program that ignores this number takes more. `nice`: how far they step back behind your other programs, `0` to `19`, `5` without it. `records`: files, folders or patterns that a check writes or that only hold measurements, `["evidence", "bench/*.json"]`; a change there asks for no new check. Never one: source code, scripts, settings, build files, files without an ending, the test of a task, and what a check names itself |
| [`limits.json`](../overlord/_config/limits.json) | Failed tries of a task before the fixer takes over (`builder_tries`), the fixer's patches a round (`fixer_patches`) and rounds (`fixer_rounds`), failed quality checks of a module before fixing and checking again is weighed against going on (`failed_hunts`), and the most quality checks a module gets (`max_hunts`): when the last fails, its findings become a follow-up module, which has to be done before the milestone goes into `main`. Where data or access is at risk, the modules that use what is wrong wait for it |
| [`affected.json`](../overlord/_config/affected.json) | `inputs`: changed files to the tests they need, `{"src/page/**": ["test/page-*.test.js"]}`. `runners`: the command for a kind of test file, `{".js": ["node", "--test"]}` |
| [`notifications.json`](../overlord/_config/notifications.json) | Desktop notifications |
| [`branches.json`](../overlord/_config/branches.json) | `merge_into_dev`: `user` or `auto`. `copilot_review`: `true` asks Copilot to review pull requests (needs `gh`). Merges into `main` always wait for you. `parallel_modules`: `true` lets several modules be built at the same time, each on a branch of its own; needs Overlord in Git. `git`: `false` when the project shall have no Git repository; nobody asks about one again then |
| [`pipeline.json`](../overlord/_config/pipeline.json) | `steps`: your project's checks in order, such as lint, tests and build, `{"name": "lint", "command": ["npm", "run", "lint"], "inputs": ["src"], "when": "module"}`. `"module"`: before each module is finished; `"milestone"`: when a milestone is |
| [`cleanup.json`](../overlord/_config/cleanup.json) | `finished_modules`: `auto` removes merged branches, their worktrees, containers and temporary folders on this computer, `ask` asks you first, `off` keeps them. A temporary folder with a Git repository in it is only removed when you say so: Overlord asks once, with its size, and says whether it may hold work that is nowhere else. When something in it changed since then, it asks again. `server_branches`: the same for those branches on the server; `ask` asks you once. `builds`: `ask` offers folders such as `node_modules` and `target` that nobody used for `unused_days`; `off` doesn't |
| [`issues.json`](../overlord/_config/issues.json) | For projects on GitHub (needs `gh`), both `off` at first. `reported_issues`: `on` offers open issues before each module is planned. You choose which become work, and Overlord answers and closes them after the merge into `dev`. `publish_plan`: `on` shows the plan on GitHub, a milestone for each milestone and an issue for each module with its features and tasks. In a public repository it asks you first. Your yes is `public` and holds for that repository only (`public_repository`); repairs are left out there until they are merged. Teams need Overlord in Git for this |

## Files

| Path | Holds |
| --- | --- |
| `docs/specification.md`, `docs/style-guide.md` | Specification and style guide |
| `docs/specification/` | Chapters, and the decisions, one file each |
| `overlord/docs/roadmap.md` | Plan and Backlog |
| `overlord/docs/status.html` | Status page |
| `overlord/docs/issues.md` | Which reported issues you took or declined |
| `overlord/docs/cleaned.md` | What `cleanup` removed, and how a branch comes back |
| `overlord/docs/map/index.html` | Component map (Rust, Python, JavaScript, TypeScript, Go, C, C++, Java, SQL) |

## Installing and removing

`update.py --install my-project` takes:

- `--tool claude-code`, `--tool codex` or `--tool opencode`: installs one tool only.
- `--in-git`: commits Overlord with your project from the start.

`update.py --uninstall my-project --records` removes the records too.

## Local models

OpenCode can let a local Ollama model write files: set `OVERLORD_OLLAMA_MODEL` to its tag.
