# Overlord v0.2: module-by-module development loop

Status: draft for approval · 2026-12-13

## Intent

Overlord should plan, design and build software the way a disciplined team does: design the whole system first, then build it one module at a time in dependency order. Each module is split into features, each feature into tasks, and each task is built test-first. The user checks every finished module, and their feedback can send that module back through the loop. Versions track exactly where the build is. Replies stay short and to the point.

Today Overlord does one design pass (4.1–4.7), builds a flat list of "slices" (5.2), then tests, validates and hands off the whole project once. It has no modules, features, tasks, roadmap, versioning, or per-module user check, and its step order is hard-coded in `work.py` (`STEPS`, `PHASES`).

## Goals

1. Five top-level stages: **Intake → Architecture and Planning → Development Loop → Finalization → Handoff and Deployment**.
2. Plan as much as possible up front (architecture, modules, interfaces, dependency-ordered roadmap, first feature list), then re-plan each module just before it starts so the plan absorbs added features and feedback.
3. A development loop per module: finalize the module plan → features (extend architecture docs) → tasks (extend planning docs) → TDD each task → validate the feature → validate the module → user check → re-loop or move on.
4. Versioning `MASTER.MAJOR.MINOR.TASK` that doubles as the ID of every roadmap item.
5. Code follows OOP, SOLID, YAGNI, KISS and DRY with the least code that meets the requirements.
6. Agent replies are terse and token-efficient.
7. Nothing is marked done without proof: a recorded passing check, and for tasks a recorded failing check first (red before green).

## Non-goals

- Migrating projects already mid-run on v0.1.x. They finish on v0.1.x or restart intake.
- Parallel module development. The loop is sequential by design (paper §5.2).
- Automated deployment. External publishing still needs explicit user authorization.
- Changing the specialist skills (`.opencode/skills/*`) or the focus/Ollama helpers beyond path updates.

## Anti-goals (failure even if it works)

- The Python grows into a framework that owns control flow. Python verifies evidence; markdown holds the plan.
- The roadmap becomes hidden state the user cannot read or edit.
- A box gets ticked without a check that actually ran.
- The agent narrates, recaps or pads replies.

## Approaches considered

| | A. Markdown roadmap is the state | B. Python state machine | **C. Hybrid (chosen)** |
|---|---|---|---|
| Plan/position lives in | `roadmap.md` | `work.py` state | `roadmap.md` |
| Gates enforced | No | Yes, at every transition | Yes, at done-points only |
| Re-planning | Edit the file | Tool calls only | Edit the file |
| Python size | Smallest | Largest (> today's 756 lines) | About today's size: cursor code out, gate in |
| Fit with the ICM paper | Closest | Furthest (§5.2) | Close |

**User chose C.** A living roadmap is easiest to change as text, and the user can read it. B's strict gates come mostly from one rule, "no done without proof", which C keeps with a small `gate` command. Everything else B adds (enforced ordering, stored state) costs code and flexibility.

## Design

### Stages and folders

Stage folders are renumbered to match the five stages. Every stage `skills.md` uses the paper's contract: `## Inputs` (each marked **ref**, meaning stable rules (paper Layer 3), or **work**, meaning this run's artifacts (Layer 4)), `## Process`, `## Outputs`. File name stays `skills.md` (less churn than renaming to `CONTEXT.md`).

```
overlord/
  agent.md                         Layer 0: identity, routing, output rules
  _config/principles.md            ref: coding principles (OOP/SOLID/YAGNI/KISS/DRY, least code)
  1_intake/                        old 1 + 2 + 3 merged
    1_determine_project_status/ 2_project_brief/ 3_functional_requirements/
    4_nonfunctional_requirements/ 5_confirm_scope/
    established/{bug_hunter,discovery,feature,refactor_or_optimize,resume,security_review}/
  2_architecture_and_planning/     old 4 + roadmap + old 5.1 setup
    1_user_flows/ 2_high_level_architecture/ 3_modules_and_interfaces/
    4_api_and_schemas/ 5_ui_and_ux/ 6_roadmap/ 7_set_up_project/
  3_development_loop/
    1_finalize_module_plan/ 2_features/ 3_tasks/ 4_build_task/
    5_validate_feature/ 6_validate_module/ 7_user_check/
  4_finalization/                  old 6 + 7
    1_full_test_suite/ 2_fix_and_retest/ 3_validate_against_scope/
  5_handoff_and_deployment/        old 8
    1_prepare/ 2_verify_target/ 3_hand_over/
  docs/
    roadmap.md                     the living plan + position (new)
    modules/M<n>.md                per-module plan: features, tasks, notes (new)
    feedback.md                    user check feedback log (new)
    requirements-and-scope.md design-record.md test-results.md validation-results.md handoff.md
  tooling/ info.md graph.md work.py intake.py ...
```

Old `4.3 low-level`, `4.4 API`, `4.5 schemas` collapse into 2.3 (modules and interfaces) and 2.4 (API and schemas). Per-feature detail now happens in loop step 3.2. Desktop/web variant subfolders move with their parent steps.

### Versioning

`MASTER.MAJOR.MINOR.TASK`, and every roadmap item's ID is its version:

| Part | Meaning | Rule |
|---|---|---|
| MASTER | project release | `0` during development; `1` at first handoff; +1 per later release |
| MAJOR | module | module number in roadmap order, starting at 1 |
| MINOR | feature | feature number within its module, starting at 1 |
| TASK | task | task number within its feature, starting at 1 |

- `0.2.3.4` = module 2, feature 3, task 4. The project's current version is the last item passed by the gate. It only moves forward, because signed-off modules are never reopened (see Re-loop rules).
- MAJOR follows build order. When 3.1 reorders the roadmap, only **unstarted** modules (no recorded evidence) are renumbered; a started or signed-off module never changes its ID. Ticked items are never renumbered or reused.
- Features added later get the next free MINOR in their module; fix tasks get the next free TASK in their feature. History stays readable.
- `0.0.0.0` = project set up (2.7 startup check passed).
- **Milestone** = a named group of one or more consecutive modules whose interactions are tested together. It is a heading in the roadmap, not a version digit. *(Builder's call; see Open questions.)*
- If the project is a git repository, the agent commits after each gated task with message `v<version>: <task title>` and tags each signed-off module `v<MASTER>.<MAJOR>.0.0`. *(Builder's call.)*

### roadmap.md format

```markdown
# Roadmap

Version: 0.2.3.4

## Milestone A: Accounts
### [x] 0.1 M1 Auth core | depends: none | gate: 4f2a9c1e0b7d
- [x] 0.1.1 F Register user | gate: 9a8b...
  - [x] 0.1.1.1 T User entity + repository | test: tests/test_user.py | red: 1c2d... green: 3e4f...
### [ ] 0.2 M2 Sessions | depends: 0.1
- [ ] 0.2.1 F Sign in
  - [ ] 0.2.1.1 T Password verify service
## Backlog
- [ ] F Password reset (target: M2) | added 2026-12-20 from feedback
```

- Every task line carries `test: <path>`, its acceptance test file, written in 3.3.
- The agent and the user may add, edit, reorder and delete **unticked** lines freely. That is re-planning.
- Only `work.py gate` ticks a box (and writes the evidence IDs). A hand-ticked box without valid evidence is caught by `gate --verify` (below).
- `## Backlog` holds features added between module starts; 3.1 pulls them into the right module.
- The `Version:` line is updated by the gate.

### Development loop (stage 3), per module

| Step | Process | Gate / pause |
|---|---|---|
| 3.1 Finalize module plan | Read roadmap, backlog, `feedback.md`, graph. Pull backlog items targeting this module; re-check its `depends:`. If a new dependency points to an unbuilt module, reorder the roadmap and **pause for user approval**. Otherwise continue. | Pause only if roadmap order or scope changed |
| 3.2 Features | Write the feature list in `docs/modules/M<n>.md`; extend `design-record.md` and `graph.md` with this module's components/interfaces. | none |
| 3.3 Tasks | Break each feature into tasks, each one observable behavior with an acceptance test. Add tasks to roadmap and `M<n>.md`. | none |
| 3.4 Build task (TDD) | For the next unticked task: write the test → run `check` (must fail = **red**) → write least code to pass → run `check` (must pass = **green**) → refactor against `principles.md` → rerun `check`. | `gate <task>` requires red then green check for that ID |
| 3.5 Validate feature | When all its tasks are ticked, run the feature's full tests. | `gate <feature>` requires all tasks ticked + passing feature check |
| 3.6 Validate module | When all features are ticked, run the full suite (regression). If this module closes a milestone, include the milestone's cross-module tests. | `gate <module>` requires all features ticked + passing full-suite check |
| 3.7 User check | Post a ≤10-line summary: version, what was built, how to try it, known limits. Wait. **Feedback** → log in `feedback.md`, add features/fix tasks to the roadmap (new IDs), back to 3.1 for the same module. **Approval** → next module's 3.1, or Stage 4 if none remain. | `gate <module> --signoff` requires the user's explicit approval (same pattern as `approve_design`) |

Re-loop rules:
- Feedback on the module just shown adds items to it, runs `gate --reopen` on it, then 3.1 for that module.
- **A defect in an earlier, signed-off module is fixed inside the current module** as a feature titled `Fix M<n>: <problem>`, with its own tasks and tests (user decision). Signed-off modules are never reopened, so the version only moves forward. The fix feature names the earlier module's files it touches, and `graph.md` is updated if that module's interfaces change.
- Defects found in Stage 4 are fixed and retested in Stage 4 (as old 6.2), without reopening any module.

### Gate (work.py)

`work.py` keeps `check` (run a command, record evidence with an ID, unchanged behavior), `propose_stack`, `save_design`, `approve_design`, `resume`. `STEPS` loses its old 5.x entries. `checkpoint` and `PHASES` stay, re-pointed to Stage 4 (`finalization`: full suite, then validation) and Stage 5 (`handoff`); the old `implementation` phase is removed. Stage moves: 1→2 by `approve requirements` (as today); 2→3 by the passing 2.7 startup check (as old 5.1); 3→4 when the last module is signed off (the signoff gate moves the cursor); 4→5 and 5→end by `checkpoint`, as today. It adds:

- `gate --id <version>`: verifies and ticks one roadmap item:
  - task: a failing check (red) then a later passing check (green) recorded against this ID, both running the task's `test:` file. Red = non-zero exit that is not a timeout or a "files changed during run" refusal (a missing import counts: the code doesn't exist yet). The test file may change between red and green; the green run must include it.
  - feature/module: all children ticked + a passing check recorded against this ID after the last child was ticked. A module also requires every `depends:` module signed off.
  - Task/feature order inside a module is not enforced. The markdown order is guidance.
  - `--signoff`: module already gated + user approval flag.
  - On success: ticks the box, writes evidence IDs, updates `Version:`. On refusal: one-line reason, nothing written.
- `gate --reopen <module>`: clears the current module's module-level gate evidence (feature/task history kept) after 3.7 feedback adds unticked items to it. Refused if the module has no unticked items or is already signed off.
- `gate --verify`: re-reads every ticked box and reports any whose evidence is missing or does not match the check log. Run at 3.1 and Stage 4.
- `check` gains `--id <version>` so evidence is tied to a roadmap item.
- Stage 1, 2, 4, 5 completion keeps the existing evidence/approval mechanics, re-pointed to the new step numbers.

`resume` derives position from files: stage from `info.md`; inside Stage 3, the first unticked roadmap item tells which loop step applies (no tasks yet → 3.2/3.3; red missing → 3.4 test; etc.).

The gate and its parser get unit tests (new: the tooling has none today): roadmap parsing, each refusal reason, red-before-green, parent/child rules, `--verify` catching a hand-tick, signoff requiring approval.

### Coding principles (`_config/principles.md`)

Loaded as **ref** by 3.2, 3.3, 3.4 and 3.6. Short (≤40 lines), stating:
- Least code that meets the requirement; reuse before writing; no speculative options (YAGNI, KISS).
- One responsibility per class/module; depend on interfaces at module boundaries; extend without editing stable code (SOLID).
- No duplicated logic (DRY), but no abstraction until a second real use exists.
- OOP where the stack is object-oriented; idiomatic functional/procedural style where it is not. Don't wrap a small script in classes.
- Refactor step in 3.4 checks these before gating.

### Output rules (agent.md)

Added to Layer 0 and the three harness entry points:
- Lead with the result or the question. No preamble, recap, or tool narration.
- Status lines: `v<version> <item> — <passed|failed|blocked>: <one line>`.
- User check (3.7) and design/roadmap review: summary ≤10 lines plus file links.
- Ask only questions that block progress; one at a time.

### Established projects

Intake routes stay. Discovery builds the roadmap from the existing code: existing modules are listed as ticked with `gate: baseline` and MASTER set to the project's current release (or 1). Feature, bug, refactor and security requests become new features/tasks (or a new module) in the roadmap and run through Stage 3. *(Builder's call.)*

### What changes where

| Area | Change |
|---|---|
| `overlord/` stage folders | Renumber/merge per layout; rewrite every `skills.md` to Inputs/Process/Outputs |
| `overlord/_config/principles.md` | New |
| `overlord/docs/roadmap.md`, `feedback.md`, `modules/` | New templates (`scope-and-acceptance.md` stays) |
| `overlord/tooling/work.py` | Remove cursor/checkpoint; add `gate`, `--id` on check; re-point stage numbers |
| `overlord/tooling/intake.py` | Re-point step IDs (old 2.1, 3.1–3.3 → 1.2–1.5; design entry 4.1 → 2.1); drop v0.1 legacy-cursor shims |
| `overlord/tooling/info.md` | Cursor keeps substeps for Stages 1, 2, 4, 5; inside Stage 3 it records only the current module, and the roadmap gives the rest. Checklist updated to new stages |
| `overlord/agent.md` | New flow, output rules, version bump to v0.2.0 |
| `.opencode/plugins/overlord-work`, `overlord-continue`, `overlord-intake` | Add `gate` action; drop `checkpoint`/phase; new step IDs |
| `.claude/agents/overlord.md`, `.agents/skills/overlord/SKILL.md` | Only if wording references removed steps |
| `README.md` | New process section and versioning |
| `overlord/tooling/tests/` | New unit tests for gate |

## Open questions (builder's calls unless the user overrides)

1. Milestone is a grouping heading; MAJOR = module. (Alternative: MAJOR = milestone, modules share it.)
2. Git commit per gated task and a tag per signed-off module, only when the project is a git repo.
3. Module plan (3.1) pauses for approval only when roadmap order or scope changed.
4. Established-project discovery marks existing modules `gate: baseline`.

## Left to the builder

Exact roadmap regex, evidence storage layout (reuse the existing `<!-- overlord-check ... -->` records), wording of each `skills.md`, and how `resume` phrases the next action.
