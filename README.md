# Overlord ICM

![Overlord banner](banner.png)

Overlord is my take on a drop-in ICM (Interpretable Context Methodology) for software projects. Think of it as a choose-your-own-adventure workflow for a coding agent: it reads the instructions for the current step, records what was decided, and loads specialist guidance only when it needs it. See [the ICM paper](https://arxiv.org/html/2603.16021v2) for the methodology.

What you get:

- **A specification in a standard form.** Overlord interviews you, or converts the document that you have, and writes down what is built, why and how. You choose how thorough: prototype, standard or technical.
- **A plan you approve, then tested work.** Nothing counts as done until a recorded check proves it.
- **Work that survives a closed session.** Everything is saved in plain files. Say `resume` in a new session and it goes on from the saved step.
- **A map of your code.** Pages, diagrams and a browser view made from the source, so the agent finds its way without reading everything, and so do you.
- **A page that says how it is going.** What waits for you, what happens now and how far each milestone is.

## Getting started

You need Python 3.10 or newer (`python3`, or `python` on Windows). Component maps of Rust code need 3.11.

Run `python3 path/to/overlord-ICM/overlord/tooling/update.py --install path/to/project`. It adds Overlord to a new or existing project and replaces nothing. `--tool codex` adds only the entry point of that tool.

Or copy `overlord/` into the root of your project yourself, with the entry point of the tool you use:

| Tool | Also copy | Start |
| --- | --- | --- |
| Claude Code | [`.claude/`](.claude/) | Run `claude --agent overlord --effort high` in the project root and describe your project. It uses Opus; `--model` chooses another one. |
| OpenCode | [`.opencode/`](.opencode/) | Select the `overlord` agent and describe your project. |
| Codex CLI or desktop | [`.agents/`](.agents/) | Start a prompt with `$overlord` and your goal. |

All of them follow the same [agent prompt](overlord/agent.md), run the same commands and read the same [guides](overlord/guides/): specification, architecture, patterns, reading a codebase, finding causes, refactoring, tidying up, security, accessibility, and UI and UX.

## What you say

Overlord stops where a decision is yours. In Claude Code you get a question to click through, in other tools or whenever you prefer you type one of these:

| Say | When |
| --- | --- |
| `approve requirements` | The first part of the specification is right: what is built, for whom and why. Edit the file or ask for changes first if they are not. |
| `approve design` | The whole specification, the style guide and the roadmap are right. Building starts after this. |
| `approve decision <id>` | You accept what a comparison recommends, such as a library. |
| `approve module` | You tried the finished module and are happy with it. Anything else you say about it becomes new tasks. |
| `resume` | You want to continue saved work. |
| `next release` | A release is handed off and you want to start the next one. |

You can also tell it to go on without you. Modules it signs off in that time are marked `review: pending` and listed at every `resume` until you approve them with `approve module <id>`.

Codex can show such questions too, but outside its Plan mode only with the setting `default_mode_request_user_input = true` under `[features]` in `~/.codex/config.toml`, which is still experimental. In OpenCode approvals are always typed.

## The status page

Open `overlord/docs/status.html` in a browser, or run `python3 overlord/tooling/work.py status --open`. It shows what waits for you with a list of what to try, what the agent is doing, and the progress of every milestone, module and task. Leave it open: it follows the work.

When something waits for you, or a milestone is complete, you also get a notification on the desktop. Turn it off in [`notifications.json`](overlord/_config/notifications.json).

## How it works

1. [Intake](overlord/1_intake/skills.md): an interview, and the first part of the specification: purpose, goals, requirements with their checks, limits and risks.
2. [Architecture and planning](overlord/2_architecture_and_planning/skills.md): the second part: structure, interfaces, data, security and decisions. Then the [roadmap](overlord/docs/roadmap.md) and project setup. The release that builds the first screens gets a style guide with a picture to review first.
3. [Development loop](overlord/3_development_loop/skills.md): the roadmap, one module at a time.
4. [Finalization](overlord/4_finalization/skills.md): full test suite, fixes, and every accepted requirement checked against the running project.
5. [Handoff and deployment](overlord/5_handoff_and_deployment/skills.md): a verified local handoff. Deploying anywhere else needs your explicit go-ahead.

### The two standard documents

`docs/specification.md` and `docs/style-guide.md` belong to your project and can be read without Overlord. Their sections have the same numbers in every project ([specification](overlord/templates/specification.md), [style guide](overlord/templates/style-guide.md)). The form follows what professionals use: [arc42](https://arc42.org/overview), the [C4 model](https://c4model.com/), requirements that can be verified as in ISO/IEC/IEEE 29148, and the non-goals and rejected options of design docs. The style guide has the topics that public design systems share, such as [Atlassian's](https://atlassian.design/foundations), [Carbon](https://carbondesignsystem.com/) and the [GOV.UK Design System](https://design-system.service.gov.uk/), and the limits of [WCAG 2.2 AA](https://www.w3.org/TR/WCAG22/). Its colors, type and sizes are also written as [design tokens](https://www.w3.org/community/reports/design-tokens/CG-FINAL-format-20251028/), the format of the W3C's community group for design programs and build tools.

| Level | For | Adds |
| --- | --- | --- |
| Prototype | Finding something out | Purpose, goals, requirements, limits, the costly decisions, risks |
| Standard | Software that people use | Flows, diagrams, interfaces, data, security, operation, milestones |
| Technical | What others build on, or where mistakes are expensive | Exact contracts, performance, required test results |

A level can be raised later without losing anything. If you have an outline, a specification or a style guide already, Overlord converts it: your file stays as it is, a list says where each part of it went, and statements that cannot be found again are listed. From the standard level on, a second agent reads the specification without help and reports contradictions and gaps before you see it. Every requirement has to be covered by a module of the roadmap. Colors in the style guide are checked for enough contrast.

### Accessibility

When people see a screen, [accessibility](overlord/guides/accessibility.md) is a requirement: WCAG 2.2 AA, tested automatically with every check and by hand with every module and release. A design with screens is refused without it, and only you can leave it out. Overlord also asks where the product is used and names the laws that may apply, such as the ADA in the USA and the European Accessibility Act. It shows what was tested and what was not. It cannot promise that a product meets a law, and no tool can.

### The development loop

A module is split into features, and a feature into tasks. Each task starts with a test that fails, then gets the least code that makes it pass. Features and modules are tested again as a whole. When users see something of a module, its UX and UI are planned before its tasks. A finished module is hunted for hidden bugs and documented. Code that changes after the hunt is hunted again, so this is done before you push. Then an agent that did not build the module reviews it, and you try it. Only a serious problem stops a module: lost data, a skipped or wrong approval, a crash, or something that breaks in normal use. All else goes into the Backlog of the roadmap. When two hunts of a module failed, the agent asks you how to go on, also when it may sign modules off by itself.

Two commands help the agent to test well. `affected` reads the map and says which components a change can break and which tests to run first, so it need not wait for the full suite to learn that. `plant` plants bugs one at a time and names those that no test noticed.

For everything that you can see, a test opens the real program and saves pictures of each state: empty, filled, dark, a small window. Websites and Electron apps do it with [Playwright](https://playwright.dev/), other programs in their own way. The agent has to look at the pictures before the feature passes, and you find them on the status page when you approve the module.

In a git repository each module has its own branch. It goes into `dev` when you approve it, and `dev` goes into `main` when a milestone is complete, so `main` is always stable. Before that, Overlord looks across the whole milestone for code that can go, changes at most five places, and proves that everything still works. In an existing project it offers the same at the start.

Overlord also looks at the code itself. A module does not pass when components use each other in a circle, or use one in a layer above them, unless you accepted that in [`graph.md`](overlord/tooling/graph.md). Its own commits are refused when a file seems to hold a key or a password. For databases it lists places that are often wrong, such as a query that is put together from text.

Only `work.py gate` ticks a box in the roadmap, and only with a matching check on record. `work.py gate --verify` finds a box that was ticked by hand.

Some work ends in a choice, not in a passing test: which library, which file format. That is an evaluation task. Overlord runs the comparison, writes a report, and waits for your `approve decision <id>`.

### Version numbers

Work and versions are two different things.

**Work has names that never change.** Milestones are A to Z, then AA, AB and so on. Modules are `M1`, `M2`, a feature is `M27.9` and a task `M27.9.1`. Module numbers go on over milestones. The last milestone before a full release is always **Omega**: it does the final checking of everything.

**A version counts what is finished, by its size.** It reads `vR.X.Y.Z`, and when one number goes up, the ones after it go back to 0, as in [Semantic Versioning](https://semver.org/).

| Part | Goes up when | Example |
| --- | --- | --- |
| R, release | Milestone Omega is done | `v0.9.3.4` → `v1.0.0.0` |
| X, milestone | The last module of a milestone is signed off | `v0.5.9.6` → `v0.6.0.0` |
| Y, module | A module is signed off | `v0.5.6.9` → `v0.5.7.0` |
| Z, feature | A feature is finished, or a defect is fixed | `v0.5.7.0` → `v0.5.7.1` |

A signed-off module gets its version as a tag. `0.0.0.0` means that nothing is finished yet. A defect that shows up later is fixed in the module that has it, as a new feature of that module.

Projects from before v0.7.1 used one number for both. `work.py renumber` converts them, and `--dry-run` shows what would change.

### Milestones

All milestones stand in the roadmap from the first design on, up to Omega, so you see the whole way. Large projects ship one milestone at a time, and a later one gets its modules when its turn comes. After a handoff, `next release` moves the finished scope, design, results and handoff notes to `overlord/docs/releases/v<RELEASE>.<MILESTONE>/` and starts again at the requirements. The roadmap, architecture graph and check logs carry over. Checks of the old milestone cannot prove the new one.

## Component maps

Overlord writes these from the source, for Rust, Python, JavaScript, TypeScript (with JSX), Go, C, C++, Java and SQL. A project in several languages gets one map:

| File | Shows |
| --- | --- |
| [`overlord/tooling/graph.md`](overlord/tooling/graph.md) | The overview: how data flows, and which components build on which, grouped in layers |
| `overlord/docs/map/<component>.md` | One component: its purpose, files, tests and neighbours, and a class diagram of its main types or tables |
| `overlord/docs/map/index.html` | All of it, to click through and search in a browser, in two views |

The browser page switches between:

- **Layers:** the components as cards on floors, what uses others above what it uses. Point at a card to see its links. Choose it twice to see its files on floors of their own, with their types.
- **Web:** each component as a hub with its files around it, larger the more depends on it. The colors show what belongs together: by links, layer or folder. Choose a hub twice or zoom in to open it. In a project of more than 60 components the groups are the hubs.

What counts as a component:

- **Rust:** each crate.
- **Other languages:** each folder with its own `package.json`, `pyproject.toml`, `go.mod`, `pom.xml`, `build.gradle` or CMake `project()`. Larger ones are split by folder, so `src/store` becomes `store`. A few loose scripts beside a project in another language are left out.
- **Databases:** one for each schema. Migrations are applied in order, so the page shows the tables as they are now, with their columns and foreign keys. PostgreSQL, SQLite and MySQL work, also `CREATE TABLE` statements inside code. The code that queries a table is shown as using the database.

Setup and every gate rebuild the maps; `work.py map` does it by hand. It also repairs pages with a merge conflict. The two browser pages stay out of git. Descriptions come from the code: the comment at the top of a file and the one above a type. The data flow, the layers and planned parts in `graph.md` are written by hand.

The readers know how people usually write these languages. They run no compiler, so unusual code can be missing from a page. Projects in other languages keep a handwritten `graph.md`.

## Checks

A check runs a real command and records its result with a hash of every file it covers. If one of those files changes, the check no longer counts.

- **Files:** name files, folders or quoted patterns such as `'src/**/*.py'`. A folder stands for every file that git tracks or would track.
- **Time limit:** 25 seconds unless told otherwise, at most 300. Raise both in [`checks.json`](overlord/_config/checks.json), up to 24 hours, for compiled projects and benchmarks.
- **Platforms:** a module with `| platforms: win32, linux` in the roadmap needs a passing check from each. Commit `overlord/docs/` before you switch machines.
- **What it can run:** test scripts in the files you name, and these runners when their manifest is among the files: `pytest`, `unittest`, `npm`, `pnpm`, `yarn` and `bun` scripts, `node --test`, `go test`, `cargo test`, `bench`, `run` and `nextest run`, `mvn test`, `gradle test`, `make test`, and `cmake --workflow` with a preset that builds and tests. `ctest` alone is refused: it would pass on an old build. Java, C and C++ runs that find no test at all count as failed.
- **Native projects:** what only a person can judge goes on a "Look and listen" list that you get with the finished module.

## Settings

- [`principles.md`](overlord/_config/principles.md): the coding principles, and extension points your design allows.
- [`assignments.md`](overlord/_config/assignments.md): which tool and model does each of the 21 sections, from the requirements over architecture, style guide, the UX and UI of each module, code, bug hunt and documentation to the release, and whether you approve it (`user`) or Overlord goes on by itself (`auto`). By default you approve requirements, design, decisions, finished modules and the release. They take turns: when the next step belongs to another, the agent leaves a note in the [handoff log](overlord/docs/handoff-log.md) and stops. Open the other tool and say `resume`. Say “hand off to codex” to pass the work on at any time, or “use codex for coding” to change who does what, also with a model and an effort: “use opus with high effort for planning”.
- [`checks.json`](overlord/_config/checks.json): time limits for checks.
- [`notifications.json`](overlord/_config/notifications.json): notifications on the desktop.
- [`branches.json`](overlord/_config/branches.json): who merges finished modules into `dev`. With `"merge_into_dev": "auto"`, Overlord opens the pull request, waits for the checks on the server and merges it when they pass. Say “merge into dev by yourself” or change the file. `main` always waits for you, and there is no setting for that. With `"copilot_review": true`, it asks GitHub's Copilot for a review of every pull request that it opens, and deals with the findings before anything is merged. That needs the GitHub CLI (`gh`) and an account with Copilot.

## Where things are saved

| Path | Holds |
| --- | --- |
| [`overlord/tooling/info.md`](overlord/tooling/info.md) | Project profile and the saved step |
| `docs/specification.md`, `docs/style-guide.md` | What is built, why and how, and what all screens share |
| [`overlord/docs/roadmap.md`](overlord/docs/roadmap.md) | The plan, with the evidence for every ticked box |
| [`overlord/docs/`](overlord/docs/) | Records of the work: design of this release, feedback, results and handoff notes |
| `overlord/docs/modules/` | One brief per module |
| `overlord/docs/checks/` | One check log per module. Setup, finalization and handoff are in `test-results.md` |
| `overlord/docs/reviews/` | One review log per module |
| [`overlord/docs/session-notes.md`](overlord/docs/session-notes.md) | What you want from now on and what the agent learned about working on the project |
| `overlord/docs/releases/` | Scope, design and results of finished releases |

## Commands

The agent runs these for you. From the project root, with `python3 overlord/tooling/work.py`:

| Command | Does |
| --- | --- |
| `resume` | Shows the saved step and what comes next, also while a check runs |
| `roadmap` | Shows the current module in full and the others in one line |
| `gate --verify` | Lists ticked items whose evidence does not hold |
| `status --open` | Opens the status page |
| `spec`, `style` | Name what is still open in the specification or the style guide. `--level technical` raises the level, `--file docs/mine.md` lists the parts of your document, so that the agent can convert it |
| `affected` | Names the components that a change can break, and the tests to run first |
| `plant` | Tests the tests with planted bugs |
| `lean` | Names places that are often bloat: unused code, interfaces with one use, repeated blocks, very long files |
| `check --gate --commit` | Checks, ticks the item and commits it in one step |
| `handoff --from claude-code --to codex` | Passes the current step to another tool, with a note |
| `assign --owner "3.4-code=codex gpt-5 high"` | Changes who does which sections, with model and effort if you like. `--approval 3.7=auto` lets Overlord sign modules off by itself; you find them in a list later |
| `renumber` | Gives the work of a project from before v0.7.1 its names, and counts its version anew |
| `map` | Rebuilds the component maps |
| `compact` | Shortens check logs without losing a record |

`python3 -B overlord/tooling/ui_preview.py path/to/mockup.html` renders a mockup with an installed Chromium.

## Updating

Tell the agent to update Overlord, or run `python3 overlord/tooling/work.py update` yourself, best between two modules. It gets the newest version from GitHub, or from a folder with `--source PATH`. `--dry-run` only says what would change.

Your settings, records, roadmap and the handwritten parts of the graph stay as they are. If a workflow file was changed in your project, the update stops and names it. Nothing is committed, so you can look first. Your own outline or specification is not changed either: the agent offers to make the [standard document](#the-two-standard-documents) from it. From a version before v0.6, run the new one on your project: `python3 path/to/overlord-ICM/overlord/tooling/update.py path/to/project`.

## Removing

`python3 path/to/overlord-ICM/overlord/tooling/update.py --uninstall path/to/project` takes Overlord out of a project. Look first with `--dry-run`. Your code, your documents in `docs/`, branches and tags are not touched. The records of the work in `overlord/` (roadmap, reviews, checks, notes) stay too, unless you add `--records`. It stops when git has no copy of a record or a changed file that it would delete. It names files of Overlord that you changed, and leaves them. Nothing is committed. Overlord saves nothing outside of your projects. To remove it from the computer, remove it from each project and delete your copy of Overlord.

While you are still working on a project, releases already come without Overlord: lines in `.gitattributes` keep it out of `git archive` and of the source downloads on GitHub, and the release step checks other packages.

## Local models

OpenCode can let a local Ollama model write files (`overlord_file`) and launch files at setup (`overlord_setup`). From a shell, set `OVERLORD_OLLAMA_MODEL` to the tag of the running model and use the [file writer](overlord/tooling/focus.py) or the [slice planner](overlord/tooling/focus_plan.py), which saves its progress in `overlord/docs/focus-plans/`. Run the project's checks on what they write.

## Working on Overlord

Run the tests with `python3 -m unittest discover -s tests`. After changing a file below `overlord/` or an entry point, `git add` it and run `python3 overlord/tooling/update.py --shipped .`: it adds the file to `overlord/tooling/shipped.txt`, the list by which updates and `--uninstall` know Overlord's files from yours. A test fails until it is done. Plans are in [`docs/superpowers/plans/`](docs/superpowers/plans/).

[MIT License](LICENSE)
