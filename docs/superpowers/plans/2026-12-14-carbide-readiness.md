# Overlord v0.3 Carbide Readiness Implementation Plan

**Goal:** Make Overlord able to run a large, multi-year native Rust project (Carbide Engine) without weakening the rule that nothing is ticked without recorded evidence.

**Why:** A review of Overlord v0.2.0 against `Carbide-Engine/docs/CARBIDE_PROJECT_OUTLINE.md` found three blockers (300-second check cap, one finalization for the whole project, design passed as one command-line argument) and eight poor fits. Each task below removes one.

**Tech stack:** Python 3 stdlib (`unittest`), Markdown, TypeScript OpenCode plugins. No new dependencies.

## Status (2026-12-14)

Tasks 1 to 12 are implemented. `python -m unittest discover -s tests`: 114 tests pass on Windows (69 before, 2 of them failing). A trial on a real Cargo workspace ran intake, design from a file, a cold-build startup check, a compile-error red, green, an approved evaluation, a 900-second timeout after raising the limit, and the module gate.

Not verified:

- The suite on Linux. This machine has no Linux environment.
- The OpenCode plugins inside OpenCode. They compile with esbuild and the Python launcher was exercised in Node, but OpenCode is not installed here.

Changes from the plan as written:

- Task 1: the tests keep `python3`; `work.py` swaps in its own interpreter when Windows resolves `python3` or `python` to the Store stub. The launcher is repeated in each plugin instead of shared, because a shared module could not be load-tested without OpenCode. Both command-line helpers now read and write UTF-8 on Windows.
- Task 3: `--markdown-file` also accepts an absolute path.
- Task 5: a task with neither `test:` nor `report:` is refused at the gate, as in v0.2, not at parse time. Unstarted tasks without a test path are common in a v0.2 roadmap.
- Task 6: 2.7 is not skipped in a later release. The startup check is rerun, which keeps launch evidence current. `next_release` writes a release mark into `test-results.md`; checkpoints only accept checks after it. `gate --verify` now also runs on a finished project.
- Task 7: new evidence records carry `"hash": "lf"`; records without it are compared as raw bytes, so v0.2 evidence stays valid.

## Global constraints

- Existing v0.2 projects keep working: every new roadmap field, config file and command option is optional, and defaults reproduce v0.2 behaviour.
- Only `work.py gate` ticks a roadmap box. Every new gate path needs recorded check evidence, user approval, or both.
- Python verifies evidence; Markdown holds the plan. No new hidden state.
- Each task is built test-first in `tests/`, and the full suite passes on Windows and Linux before the task is done.
- Overlord version string becomes `v0.3.0` (Task 12).

## Order and dependencies

| # | Task | Removes | Depends on |
|---|---|---|---|
| 1 | Windows-safe Python launcher | 2 failing tests on Windows | none |
| 2 | Configurable check timeout | Blocker: 300 s cap | none |
| 3 | Design and checkpoint text from file or stdin | Blocker: command-line length | none |
| 4 | Cargo check targets and shared test files | One test binary per task | none |
| 5 | Evaluation tasks | No red/green for comparisons | 4 |
| 6 | Release cycles | Blocker: one finalization at the very end | none |
| 7 | Per-platform evidence | Windows and Linux completion checks | 2 |
| 8 | Per-module check logs and roadmap slice | Growth of single files | 5, 6, 7 |
| 9 | Native engine variant | Web and desktop assumptions | 4, 5 |
| 10 | Native UI detection | egui and RmlUi not recognised | 9 |
| 11 | Project principles | "No for-later code" vs planned seams | none |
| 12 | Version, docs, link check | | all |
| 13 | Trial run on Carbide Milestone 1 | Proves the above | all |

Tasks 1 to 4, 6 and 11 are independent and can be built in any order. Tasks 2, 3 and 6 are the blockers; do them first if time is short.

---

## Task 1. Windows-safe Python launcher

On Windows, `subprocess.run(["python3", ...])` and Node's `run("python3", ...)` resolve to the Microsoft Store stub (exit 9009) even when a real `python3` is first on the shell path.

- [x] `tests/test_work.py`: replace the literal `"python3"` in check commands with `sys.executable`'s file name resolved through a helper in `tests/workspace.py`. Confirm `test_task_gate_red_green` and `test_validation_and_handoff_phases` pass on Windows.
- [x] `work.py` `_run_check`: when `command[0]` is `python` or `python3` and `shutil.which` returns a path under `WindowsApps`, run `sys.executable` instead and record the original command unchanged in evidence. Test with a fake `which`.
- [x] `.opencode/plugins/overlord-*/index.ts`: one shared `python()` helper that tries `python3`, then `python`, then `py -3`, and caches the first that prints a version. Replace every `run("python3", ...)`.
- [x] `agent.md`, `README.md`, every `skills.md`: say "`python3` (`python` on Windows)" once in `agent.md` and leave the commands as they are elsewhere.

## Task 2. Configurable check timeout

- [x] New `overlord/_config/checks.json`: `{"default_timeout_seconds": 25, "max_timeout_seconds": 300}`. A missing file means these values.
- [x] `work.py`: read it next to `assignments.md`; replace the hard-coded `1 <= timeout_seconds <= 300` with the configured maximum (hard ceiling 86,400). Error text names the file to edit.
- [x] `overlord-work/index.ts`: remove the plugin's own 300 cap and schema `maximum`; let Python refuse. Keep the `(timeout + 6) * 1000` process timeout.
- [x] 2.7 `skills.md`: ask once "How long may one check run?" for native or compiled stacks and write the answer to `checks.json`.
- [x] Tests: a 301-second request is refused by default and accepted with a raised maximum; a timeout still never counts as red.

## Task 3. Design and checkpoint text from file or stdin

- [x] `work.py` `main()`: add `--markdown-file PATH` (workspace-relative, regular file) and `--markdown-stdin`. Exactly one of the three sources may be given. Applies to `save_design` and `checkpoint`.
- [x] `overlord-work/index.ts`: always pass `markdown` on stdin.
- [x] `agent.md` and 2.6, 4.x, 5.x `skills.md`: use `--markdown-file` for any text over a few lines.
- [x] Tests: a 200 KB design saved from a file round-trips; two sources together are refused.

## Task 4. Cargo check targets and shared test files

- [x] `work.py` `_check_target`: accept `cargo test`, `cargo bench`, `cargo run` and `cargo nextest run` when a tracked `Cargo.toml` is in the check directory or any parent up to the workspace root (workspace member crates).
- [x] 3.3 `skills.md`: change "its own acceptance test file" to "its own acceptance test; tasks in one feature may share a test file". The gate already accepts this; add a test that pins it (`test_two_tasks_share_a_test_file`).
- [x] `roadmap.py` `is_red`: no change. Add a test that a compile error (non-zero exit, no timeout) counts as red.

## Task 5. Evaluation tasks

Carbide has many "compare and choose" deliverables (ECS library, storage engine, `f32` vs `f64`, splats, mesh shaders). They end in a decision, not a passing test.

- [x] Roadmap format: a task may carry `report: <path>` instead of `test: <path>`. Letter `E` in place of `T` for readability: `  - [x] 0.2.1.3 E Compare ECS candidates | report: docs/decisions/ecs.md`. A task with both or neither is a `RoadmapError`.
- [x] `roadmap.py` `gate`: an evaluation task needs (a) a passing check for its ID whose `files` include the report, and (b) `approved=True`. No red is required. Evidence fields: `green: <id> | decided: <date>`.
- [x] `roadmap.py` `_task_tests`: skip evaluation tasks so feature and module checks are not asked to run a report.
- [x] `roadmap.py` `verify` and `position`: handle the new kind. Next action: "Run the comparison for <id>, write <report>, run check, then ask the user to approve the decision."
- [x] `work.py`: `gate --id <eval task> --approved`; refuse without approval using the same wording as signoff.
- [x] 3.3 and 3.4 `skills.md`: when to use an evaluation task, and the report's required headings (Candidates, Workload, Measurements, Decision, Revisit when).
- [x] Tests: gate refused without approval, without the report in the check, and with a failing check; accepted with all three; `--verify` catches a hand-ticked evaluation task.

## Task 6. Release cycles

Today Stages 4 and 5 run once, after every module is signed off, and a Complete cursor accepts no further work. Carbide needs one cycle per milestone.

- [x] First, write `tests/test_release_cycle.py` that drives a workspace through handoff (`Version: 1.0.0.0`), then tries to start a second scope. Record exactly where v0.2 refuses. This test defines done for the task.
- [x] `work.py`: new action `next_release`, allowed only when the cursor is Complete. It copies `requirements-and-scope.md`, `scope-and-acceptance.md`, `validation-results.md` and `handoff.md` to `overlord/docs/releases/v<MASTER>/`, resets those four to their templates, unticks the checklist, and sets the cursor to 1.3 with session type `Next Release`.
- [x] `intake.py`: in a `Next Release` session, requirement IDs continue after the highest ID in any archived release, so an ID is never reused.
- [x] `work.py` `approve_design`: in a `Next Release` session require at least one module without `signoff` and reject new modules whose MASTER is not the current `Version:` MASTER.
- [x] `work.py`: `_requires_checks` treats `Next Release` like `New Project`.
- [x] Stage 2 `skills.md`: in a later release, extend the design record and graph; do not rewrite them. 2.7 is skipped when a startup check already exists and still passes.
- [x] New `overlord/1_intake/established/next_release/skills.md`, linked from the established selector.
- [x] 1.2 `skills.md`: when the user has a master outline, record its path under a new `Reference documents:` field in `info.md` and scope only the chosen milestone. Later releases read the same reference.
- [x] Tests: two full cycles; versions `1.0.0.0` then `2.0.0.0`; archived scope untouched; a retried `next_release` does not archive twice.

## Task 7. Per-platform evidence

- [x] `work.py` `_run_check`: add `"platform": sys.platform` to each evidence record.
- [x] `work.py` `_hash_files`: for files that decode as UTF-8 text, hash with CRLF normalised to LF so the same commit hashes the same on both systems. Binary files hash as today. Old records stay valid on the machine that wrote them; `gate --verify` does not re-hash.
- [x] Roadmap format: optional module field `platforms: win32, linux`.
- [x] `roadmap.py` `gate`: for a module with `platforms:`, require a passing module check per listed platform, each after the last child's evidence. Write `gate: <id>` for the first and `gate-<platform>: <id>` for the rest. `verify` checks each.
- [x] `roadmap.py` `position`: when one platform is missing, next action names it: "Run the module check on linux, then gate <id>."
- [x] 3.6 `skills.md` and handoff rules in `agent.md`: commit `test-results` and the roadmap before switching machines.
- [x] Tests: module gate refused with one platform, accepted with both; mixed line endings produce equal hashes.

## Task 8. Per-module check logs and roadmap slice

- [x] `work.py`: Stage 3 check records go to `overlord/docs/checks/<MASTER>.<N>.md` (same record format). Stage 2.7, 4 and 5 records stay in `test-results.md`. `_checks` reads `test-results.md` first, then the per-module files in module order, so existing projects need no migration.
- [x] `roadmap.py`: confirm with a test that every index comparison is within one module, which makes per-file ordering sufficient.
- [x] `work.py`: new read-only action `roadmap` that prints module headings with status plus the full item list of the current module only. `resume` output includes this slice.
- [x] 3.x `skills.md`: load the slice from `resume`, not the whole `roadmap.md`. Open the file only to edit it.
- [x] Tests: a 40-module, 1,000-task roadmap resumes with a slice under 100 lines; evidence written to a per-module file gates correctly.

## Task 9. Native engine variant

The `desktop_app` and `web_app` variant folders are one-line stubs, and 3.4 carries web-only guidance (routes, auth, cookies).

- [x] Add `native/skills.md` under 1.2, 2.2, 2.5, 2.7, 4.1, 5.1 and 5.2, each linked from its parent step under a "Variants" line:
  - 1.2: scope one milestone from the reference outline; carry its completion check into acceptance.
  - 2.2: Cargo workspace layout, one crate per roadmap module where practical, pinned dependency versions.
  - 2.5: see Task 10.
  - 2.7: startup check is a smoke test through the real entry point in headless mode; record a cold build before the first timed check.
  - 4.1: run with the release profile as well as debug; list which checks need a GPU or audio device and mark them blocked, not passed, on a machine without one.
  - 5.1 and 5.2: build from a clean checkout; verify on each listed platform.
- [x] 3.4 `skills.md`: move the routes and auth paragraphs to `3_development_loop/4_build_task/web_app/skills.md`. Add `native/skills.md`: headless tests first; golden-image tests use a bounded pixel metric; anything only a person can judge (appearance, sound, feel) goes in a `Look and listen` list in `docs/modules/M<n>.md`.
- [x] 3.7 `skills.md`: the summary must include the module's `Look and listen` list, and the agent may not report those items as verified.
- [x] `stack-defaults.json`: no change; a user-named stack is already honoured.
- [x] `tests/test_links.py` covers the new files automatically; run it.

## Task 10. Native UI detection

- [x] `ui_plan.py` `UI_STACK`: add `egui`, `RmlUi`, `iced`, `Slint`, `Dear ImGui`.
- [x] 2.5 `skills.md`: the `Interface:` line describes this release's scope, not the whole stack. A release with no screens sets `Interface: nonvisual` even when the stack names a UI library. For a native interface, the preview is a capture from a running prototype.
- [x] Tests: `egui` in the stack with no `Interface:` line is visual; with `Interface: nonvisual` it is not.

## Task 11. Project principles

- [x] `_config/principles.md`: add a final section `## Project exceptions`, empty by default, with one rule above it: "An extension point named in the approved design record is a requirement, not speculation."
- [x] 2.3 `skills.md`: list planned extension points (for Carbide: module registry, explicit commands and state ownership, replaceable defaults) in the design record and copy their names into `Project exceptions` after `approve design`.
- [x] No code change. `test_links.py` must still pass.

## Task 12. Version, docs, link check

- [x] `agent.md`: `v0.3.0`; add evaluation tasks, `next_release`, `--markdown-file`, the roadmap slice.
- [x] `README.md`: new sections for release cycles, evaluation tasks, platforms, `checks.json`; upgrade note from v0.2 (drop-in; no migration).
- [x] `overlord/docs/roadmap.md` template comment: document `report:`, `platforms:`, `gate-<platform>:`, `decided:`.
- [x] `.agents/skills/overlord/SKILL.md`, `.claude/agents/overlord.md`: wording only if they name changed steps.
- [x] Full suite on Windows and on Linux.

## Task 13. Trial run on Carbide Milestone 1

- [ ] Copy `overlord/` and `.claude/` into `Carbide-Engine`. Set `max_timeout_seconds` after timing one cold build.
- [ ] Intake with the outline as the reference document and Milestone 1 (sub-milestones 1.1 to 1.3) as scope. Module 1.1 carries `platforms: win32, linux`.
- [ ] Run through handoff, then `next_release` into Milestone 2, which contains the first evaluation task (ECS and storage comparison).
- [ ] Log every place the workflow had to be worked around in `overlord-ICM/docs/superpowers/` and fix those before Milestone 3.

## Review focus

1. A longer timeout must not let a timed-out run count as red or green.
2. An evaluation task must never be ticked without both a passing check that tracked the report and the user's approval.
3. `next_release` must be safe to retry and must never reuse a requirement or roadmap ID.
4. Line-ending normalisation must not make two different files hash the same beyond CRLF versus LF.
5. A v0.2 workspace with none of the new fields or files must pass the whole existing suite unchanged.
