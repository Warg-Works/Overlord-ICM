# Overlord v0.2 Module Dev Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restructure Overlord into five stages with a per-module development loop driven by a markdown roadmap, where a small Python gate refuses to tick any roadmap item without recorded test evidence.

**Architecture:** `overlord/docs/roadmap.md` holds modules, features and tasks (IDs = versions). A new pure module `overlord/tooling/roadmap.py` parses it and enforces the gate rules. `work.py` wires that into a `gate` action, tags checks with roadmap item IDs, and derives the Stage 3 cursor from the roadmap. Stage folders and step IDs are renumbered; intake.py, work.py, focus_plan.py and the OpenCode plugins are re-pointed.

**Tech Stack:** Python 3 stdlib (`unittest`, no pytest available), Markdown, TypeScript OpenCode plugins (Node 20 available; no tsc, so syntax-check with `npx --yes esbuild`).

**Spec:** `docs/superpowers/specs/2026-12-13-module-dev-loop-design.md`

## Global Constraints

- Five stages: `1_intake`, `2_architecture_and_planning`, `3_development_loop`, `4_finalization`, `5_handoff_and_deployment`.
- Version format `MASTER.MAJOR.MINOR.TASK`; `0` MASTER during development; `0.0.0.0` = setup passed; `1.0.0.0` after first passing handoff.
- Roadmap line shapes: module `### [ ] 0.N ...`, feature `- [ ] 0.N.M ...`, task `  - [ ] 0.N.M.K ...`; fields appended as ` | key: value`. Keys: `depends`, `test`, `gate`, `red`, `green`, `signoff`.
- Only `work.py gate` ticks a roadmap box. Signed-off modules are never reopened; a defect in one becomes a `Fix M<n>: <problem>` feature in the current module.
- Every stage `skills.md` uses `## Inputs` (each input marked **ref** or **work**), `## Process`, `## Outputs`.
- No new dependencies. Tests use stdlib `unittest`, run with `python3 -m unittest discover -s overlord/tooling/tests -t .`.
- Overlord version string becomes `v0.2.0`.
- Migration of v0.1 in-flight projects is a non-goal: remove v0.1 legacy-cursor shims rather than port them.

## Review Focus

1. A hand-edited roadmap with a typo (wrong indent, duplicate ID, task under a missing feature) should give a one-line error naming the line, not a traceback. → Task 2 tests `test_parse_rejects_*`.
2. A "red" produced by a timeout or by files changing mid-run must not satisfy TDD. → Task 3 `test_gate_task_ignores_timeout_red`.
3. Code edited after the green check must block the gate. → Task 6 `test_gate_refuses_when_files_changed_after_green`.
4. Re-planning (adding unticked lines) after some items are ticked must not disturb ticked lines' evidence on render. → Task 2 `test_render_round_trip_preserves_unknown_lines`.
5. All modules signed off must move the cursor to Stage 4; a stale cursor must not let `check` run without `--id` in Stage 3. → Task 6 `test_last_signoff_moves_to_finalization`, `test_stage3_check_requires_item`.

---

## File map

| File | Responsibility |
|---|---|
| `overlord/tooling/roadmap.py` (new) | Parse/render roadmap.md; gate rules; verify; Stage 3 position. Pure, no I/O. |
| `overlord/tooling/tests/__init__.py` (new, empty) | test package |
| `overlord/tooling/tests/test_links.py` (new) | every relative link in `overlord/**/*.md` resolves |
| `overlord/tooling/tests/test_roadmap.py` (new) | roadmap.py unit tests |
| `overlord/tooling/tests/test_intake.py` (new) | intake step IDs after renumber |
| `overlord/tooling/tests/test_work.py` (new) | work.py integration in a temp workspace |
| `overlord/tooling/tests/workspace.py` (new) | test helper: copy `overlord/` to a temp dir, set cursor, write files |
| `overlord/tooling/work.py` | renumber; `check --id`; `gate`; Stage 3 cursor; master bump on handoff |
| `overlord/tooling/intake.py` | renumber; drop legacy shims |
| `overlord/tooling/focus_plan.py` | setup step `5.1` → `2.7` |
| `overlord/tooling/info.md` | new checklist; drop slice log section |
| `overlord/<stage folders>/**/skills.md` | moved/rewritten per mapping |
| `overlord/_config/principles.md` (new) | coding principles (ref) |
| `overlord/docs/roadmap.md`, `feedback.md`, `modules/.gitkeep` (new) | templates |
| `overlord/agent.md` | flow, output rules, v0.2.0 |
| `.opencode/plugins/overlord-{work,continue,intake,setup}/index.ts` | step IDs, paths, `gate` action, `id` on check |
| `.agents/skills/overlord/SKILL.md`, `.claude/agents/overlord.md`, `README.md` | wording |

## Step ID mapping (used by Tasks 4, 5, 6, 8)

| Old | New | New folder |
|---|---|---|
| 1.1 (+1.2 route text merged in) | 1.1 | `1_intake/1_determine_project_status` |
| 2.1 brief | 1.2 | `1_intake/2_project_brief` |
| 3.1 / 3.2 / 3.3 | 1.3 / 1.4 / 1.5 | `1_intake/3_functional_requirements`, `4_nonfunctional_requirements`, `5_confirm_scope` |
| 4.1 / 4.2 | 2.1 / 2.2 | `2_architecture_and_planning/1_user_flows`, `2_high_level_architecture` |
| 4.3 | 2.3 | `2_architecture_and_planning/3_modules_and_interfaces` |
| 4.4 + 4.5 | 2.4 | `2_architecture_and_planning/4_api_and_schemas` |
| 4.6 | 2.5 | `2_architecture_and_planning/5_ui_and_ux` |
| 4.7 (design review) | 2.6 | `2_architecture_and_planning/6_roadmap` |
| 5.1 setup | 2.7 | `2_architecture_and_planning/7_set_up_project` |
| 5.2, 5.3 | 3.1–3.7 | `3_development_loop/{1_finalize_module_plan,2_features,3_tasks,4_build_task,5_validate_feature,6_validate_module,7_user_check}` |
| 6.1 (+6.3 merged) / 6.2 | 4.1 / 4.2 | `4_finalization/1_full_test_suite`, `2_fix_and_retest` |
| 7.1–7.3 | 4.3 | `4_finalization/3_validate_against_scope` |
| 8.1 / 8.2 / 8.3 | 5.1 / 5.2 / 5.3 | `5_handoff_and_deployment/{1_prepare_deliverable,2_verify_target_environment,3_hand_over}` |

Removed: `1_intake/2_route_to_matching_intake`, `2_workflow/{2_name_project,3_identify_audience,4_describe_project}` (legacy), `5_implementation/{2_build_in_pieces,3_record_work}` (content reused in 3.4/3.6), `6_testing/3_record_results`, `7_validation/{2_*,3_*}` (merged into 4.3). `web_app/` and `desktop_app/` variant folders move with their parent step.

---

### Task 1: Link-check test

**Files:**
- Create: `overlord/tooling/tests/__init__.py`, `overlord/tooling/tests/test_links.py`

**Interfaces:**
- Produces: `python3 -m unittest overlord.tooling.tests.test_links` (run from repo root) as the guard for Tasks 4 and 9.

- [ ] **Step 1: Write the test**

`test_relative_links_resolve`: for every `*.md` under `overlord/` (excluding `overlord/docs/`, whose project files are runtime output), find `](target)` links; skip targets starting with `http`, `#` or `mailto:`; strip `#fragment` and `<>`; URL-unquote; assert `(md.parent / target).exists()`. Collect all failures and `self.assertEqual([], broken)` so the message lists every broken `file -> target`.

- [ ] **Step 2: Run it**

Run: `python3 -m unittest overlord.tooling.tests.test_links -v`
Expected: PASS on the current tree. If it fails, the listed links were already broken: fix them in this task.

- [ ] **Step 3: Commit** `test: check overlord markdown links resolve`

---

### Task 2: Roadmap parse, render, position

**Files:**
- Create: `overlord/tooling/roadmap.py`, `overlord/tooling/tests/test_roadmap.py`

**Interfaces:**
- Produces:
  - `class RoadmapError(ValueError)`
  - `@dataclass class Item: id: str; done: bool; title: str; fields: dict[str, str]; line: int` with properties `kind -> "module"|"feature"|"task"` (from ID depth 2/3/4) and `parent -> str | None`.
  - `class Roadmap` with `Roadmap.parse(text: str) -> Roadmap`, attributes `items: dict[str, Item]` (file order), `version: str`, methods `children(item_id: str) -> list[Item]`, `descendants(item_id: str) -> list[Item]`, `modules() -> list[Item]`, `render() -> str`.
  - `is_red(check: dict, item_id: str, test_path: str) -> bool`: `item == item_id`, `passed is False`, `exit_code not in (None, 0)`, `error is None`, `test_path in files`.
  - `position(rm: Roadmap, checks: list[dict]) -> tuple[str, str | None, str]`: `(step, item_id, next_action)`.
  - Check dicts (from Task 6's evidence log) have keys `id, item, passed, exit_code, error, files` (`files`: dict path → sha256).

Line regex (decided):

```python
ITEM = re.compile(r"^(?P<prefix>### |- |  - )\[(?P<mark>[ xX])\] (?P<id>\d+(?:\.\d+){1,3}) (?P<rest>.*)$")
VERSION = re.compile(r"^Version: (\d+\.\d+\.\d+\.\d+)$")
```

`rest` splits on ` | `: first part is the title, each later part is `key: value`. Prefix must match depth (module `### `, feature `- `, task `  - `). Lines that match neither regex (headings, Backlog, prose) are kept verbatim.

- [ ] **Step 1: Write failing tests** in `test_roadmap.py` (use the spec's example roadmap as a module-level `SAMPLE` string):
  - `test_parse_items_and_version`: `rm.version == "0.2.3.4"`; `rm.items["0.1.1.1"].kind == "task"`, `.fields["test"] == "tests/test_user.py"`, `.done is True`; `rm.items["0.2"].fields["depends"] == "0.1"`; `[m.id for m in rm.modules()] == ["0.1", "0.2"]`.
  - `test_parse_rejects_duplicate_id`, `test_parse_rejects_wrong_indent` (feature ID on a `### ` line), `test_parse_rejects_orphan_task` (task whose feature is absent): each `assertRaisesRegex(RoadmapError, r"line \d+")`.
  - `test_render_round_trip_preserves_unknown_lines`: `Roadmap.parse(SAMPLE).render() == SAMPLE`; after setting `items["0.2.1.1"].fields["test"] = "t.py"`, render changes only that line.
  - `test_position_plans_module_without_tasks`: module 0.2 has a feature but no tasks → `("3.1", "0.2", ...)`.
  - `test_position_red_then_green`: unticked task with no red check → step `"3.4"`, action contains `"failing test"`; add a red check for it → action contains `"pass"`.
  - `test_position_feature_then_module_then_user_check`: all tasks ticked → `"3.5"` with feature ID; all features ticked → `"3.6"`; module has `gate` → `"3.7"`.
  - `test_position_all_signed_off`: every module has `signoff` → `("4.1", None, ...)`.
  - `test_position_no_modules`: `assertRaises(RoadmapError)`.
  - `test_is_red`: true for `exit_code=1, error=None` with the test file in `files`; false for `error="timeout"`, for `exit_code=None`, and when the test file is absent.

- [ ] **Step 2: Run** `python3 -m unittest overlord.tooling.tests.test_roadmap -v` → FAIL (`ModuleNotFoundError: roadmap`).

- [ ] **Step 3: Implement** `roadmap.py` per the interfaces. Position walks modules in file order; first module without `signoff` is current. Within it: no features or no tasks at all → 3.1; first unticked feature: if it has no tasks → 3.3; first unticked task → 3.4 (red recorded? via `is_red`); all tasks ticked → 3.5; all features ticked and module unticked → 3.6; module ticked → 3.7. Next-action strings are one line, imperative, and name the item ID. Tests import with `sys.path.insert(0, <tooling dir>)`.

- [ ] **Step 4: Run** the same command → PASS.

- [ ] **Step 5: Commit** `feat: roadmap parser, renderer and loop position`

---

### Task 3: Gate rules and verify

**Files:**
- Modify: `overlord/tooling/roadmap.py`
- Test: `overlord/tooling/tests/test_roadmap.py`

**Interfaces:**
- Consumes: Task 2's `Roadmap`, `Item`, `RoadmapError`.
- Produces:
  - `class GateError(ValueError)`.
  - Consumes `is_red` from Task 2.
  - `gate(rm: Roadmap, item_id: str, checks: list[dict], *, today: str, signoff=False, approved=False, reopen=False) -> dict | None`: mutates `rm`; returns the check whose file hashes the caller must re-verify (green for task, gate check for feature/module), or `None` for signoff/reopen. Raises `GateError` with a one-line reason and leaves `rm` unchanged.
  - `verify(rm: Roadmap, checks: list[dict]) -> list[str]`: one message per ticked item whose evidence fields are missing or don't match a check (red must satisfy `is_red`; green/gate must be a passing check with matching `item`). The value `baseline` in `gate` or `signoff` is valid without a check (established projects, spec "Established projects").

Rules (from spec):

| Target | Requires | Writes |
|---|---|---|
| task | not done; parent module not signed off; `test` field; a red check, then a later (list index) passing check with `item == id` and `test` in files | `done`, `red: <id>`, `green: <id>`; `rm.version = max(version, id)` by int tuple |
| feature | all child tasks done; passing check `item == id` after every child's green | `done`, `gate: <id>` |
| module | all features done; every `depends` (comma list, `none` = empty) has `signoff`; passing check `item == id` after every feature's gate | `done`, `gate: <id>` |
| `signoff=True` | module done; `approved` | `signoff: <today>` |
| `reopen=True` | module done, no signoff, has an unticked descendant | `done=False`, remove `gate` |

- [ ] **Step 1: Write failing tests:**
  - `test_gate_task_red_then_green`: checks `[red(item="0.2.1.1"), green(...)]` → returns the green; item done; fields `red`/`green` hold their IDs; `rm.version == "0.2.1.1"` when previous was `"0.1.1.1"`.
  - `test_gate_task_requires_red_before_green`: green listed before red → `GateError` matching `"failing"`.
  - `test_gate_task_ignores_timeout_red`: red with `error="timeout"`, `exit_code=None` → `GateError`.
  - `test_gate_task_requires_test_field` → `GateError` matching `"test:"`.
  - `test_gate_feature_requires_children` and `test_gate_module_requires_signed_off_dependency` → `GateError`.
  - `test_gate_refuses_signed_off_module_task` → message contains `"Fix M"`.
  - `test_signoff_requires_approval`: `approved=False` → `GateError` matching `"approve module"`; with approval → `fields["signoff"] == today`.
  - `test_reopen_clears_gate_keeps_children`.
  - `test_verify_catches_hand_tick`: tick a task in text with `red: aaaaaaaaaaaa` that no check has → `verify` returns one message naming the ID.
  - `test_verify_accepts_baseline`: `### [x] 0.1 M1 Existing | gate: baseline | signoff: baseline` with no children → `verify` returns `[]`, and a module depending on `0.1` can be gated.

- [ ] **Step 2: Run** `python3 -m unittest overlord.tooling.tests.test_roadmap -v` → new tests FAIL (`ImportError: gate`).

- [ ] **Step 3: Implement** `is_red`, `gate`, `verify` per the table. Validate everything before mutating.

- [ ] **Step 4: Run** → PASS.

- [ ] **Step 5: Commit** `feat: roadmap gate rules and evidence verify`

---

### Task 4: Restructure stage folders and rewrite stage contracts

**Files:**
- Move/delete per the Step ID mapping (use `git mv`).
- Rewrite every `skills.md` under the five stage folders.
- Create: `overlord/_config/principles.md`, `overlord/docs/roadmap.md`, `overlord/docs/feedback.md`, `overlord/docs/modules/.gitkeep`
- Modify: `overlord/tooling/info.md` (Step Checklist and Workflow Records only; `## Log Format` and `## Log` stay)
- Modify: `overlord/1_intake/established/*/skills.md`

**Interfaces:**
- Produces: step files at the paths in the mapping table. Tasks 5, 6, 8 point code at them.

- [ ] **Step 1: Move folders** with `git mv` per the mapping. Merge old 1.2 route lines into `1_intake/1_determine_project_status/skills.md`; merge 4.4+4.5 text into `2_architecture_and_planning/4_api_and_schemas/skills.md`; merge 6.3 into 4.1 Outputs; merge 7.1–7.3 into `4_finalization/3_validate_against_scope/skills.md`.

- [ ] **Step 2: Rewrite each stage index** (`<stage>/skills.md`) as: one-line purpose, ordered sub-step links, exit condition. Stage 1 exit: `approve requirements`. Stage 2 exit: `approve design` then passing 2.7 startup check. Stage 3: loop description (one paragraph) + links. Stage 4 exit: validation checkpoint passed. Stage 5 exit: handoff checkpoint passed; external deployment needs explicit authorization.

- [ ] **Step 3: Rewrite every sub-step** to `## Inputs` / `## Process` / `## Outputs`, tagging inputs **ref** or **work**. Keep the existing operational rules (tool names, auth rules, visual review rules, failure-repair rules) verbatim where the step survives. Stage 3 contents (from spec table):
  - 3.1: ref `principles.md`; work `roadmap.md`, `feedback.md`, `graph.md`. Pull Backlog items targeting this module (or file them under a later one). Check `depends`. If order or scope changed, run `work.py gate --verify`, show the diff, wait for approval. Output: updated roadmap.
  - 3.2: write features to `docs/modules/M<n>.md` and roadmap (`- [ ] 0.N.M F <title>`); extend `design-record.md` and `graph.md`.
  - 3.3: tasks (`  - [ ] 0.N.M.K T <title> | test: <path>`), each one observable behavior.
  - 3.4: TDD: write test → `check --id <task>` must fail → least code → `check --id <task>` must pass → refactor against `principles.md` → rerun → `gate --id <task>`. If the project is a git repo, commit `v<id>: <title>`.
  - 3.5: run the feature's tests with `--id <feature>`; `gate --id <feature>`.
  - 3.6: full suite with `--id <module>` (plus milestone cross-module tests if this module closes a milestone); `gate --id <module>`. Tag `v<MASTER>.<MAJOR>.0.0` in git repos after signoff.
  - 3.7: ≤10-line summary (version, built, how to try, limits); wait. Feedback on this module → log in `feedback.md`, add items, `gate --id <module> --reopen`, back to 3.1. Defect in an earlier module → `Fix M<n>: <problem>` feature in this module. `approve module` → `gate --id <module> --signoff --approved`.

- [ ] **Step 3b: Established intakes.** `established/discovery/skills.md`: write `docs/roadmap.md` from the existing code, listing each existing module as `### [x] <MASTER>.<N> M<N> <name> | depends: ... | gate: baseline | signoff: baseline` with MASTER = the project's current release (or 1). `feature`, `bug_hunter`, `refactor_or_optimize`, `security_review`: record the request as a new module or as features/tasks in the roadmap (next free IDs), then continue at 3.1. `resume`: unchanged apart from paths.

- [ ] **Step 4: Write `overlord/_config/principles.md`** (exact copy):

```markdown
# Coding Principles

Load as **ref** in 3.2, 3.3, 3.4 and 3.6.

- Write the least code that meets the requirement. Reuse existing code, the standard library, then installed dependencies before writing new code.
- No speculative options, layers or "for later" code (YAGNI). Prefer the plainest working design (KISS).
- One responsibility per class or module. Depend on interfaces at module boundaries. Extend stable code instead of editing it. Keep interfaces small (SOLID).
- Do not duplicate logic (DRY), but do not abstract until a second real use exists.
- Use classes where the stack is object-oriented and state plus behavior belong together. Use idiomatic functions where it is not. Do not wrap a small script in classes.
- Names say what things are. Comments say only why.
- In the 3.4 refactor step, check the new code against this list before gating.
```

- [ ] **Step 5: Write templates.** `docs/roadmap.md`: `# Roadmap`, blank, `Version: 0.0.0.0`, blank, a comment block showing the three line shapes and field keys, `## Backlog`. `docs/feedback.md`: `# Feedback` + format line `Date | Module | Feedback | Roadmap items added`. Rewrite `tooling/info.md` Step Checklist for the new stages (1.1–1.5, 2.1–2.7, Stage 3 as one line `- [ ] [Step 3: Development Loop](../3_development_loop/skills.md)` with no sub-items, 4.1–4.3, 5.1–5.3) and add `- [Roadmap](../docs/roadmap.md)` and `- [Feedback](../docs/feedback.md)` to Workflow Records.

- [ ] **Step 6: Run** `python3 -m unittest overlord.tooling.tests.test_links -v` → PASS; and `grep -rnE "(2_workflow|3_requirements_and_scope|4_design|5_implementation|6_testing|7_validation|8_release_and_handoff)/" overlord --include=*.md` → no output.

- [ ] **Step 7: Commit** `refactor: five-stage folder layout with module dev loop contracts`

---

### Task 5: Renumber intake.py

**Files:**
- Modify: `overlord/tooling/intake.py:18-98, 178-252`
- Create: `overlord/tooling/tests/workspace.py`, `overlord/tooling/tests/test_intake.py`

**Interfaces:**
- Produces (test helper, used by Task 6): `make_workspace(tmp: Path) -> Path` copies the repo's `overlord/` into `tmp/overlord` and returns `tmp/overlord/tooling/info.md`; `set_cursor(info: Path, step: str, step_file: str, next_action: str, status="Active", session="New Project")` edits `## Resume Cursor` via `intake._edit_section`/`_field_changes`.
- Constants: `BRIEF_STEP = "1.2"`, `FIRST_REQUIREMENTS_STEP = "1.3"`, `NEXT_REQUIREMENTS_STEP = "1.4"`, `SCOPE_STEP = "1.5"`, `DESIGN_ENTRY_STEP = "2.1"`; `STEPS` file paths per mapping.

- [ ] **Step 1: Write failing tests** (`test_intake.py`, each in a `tempfile.TemporaryDirectory`):
  - `test_fresh_cursor_starts_at_1_1`: `intake.resume(info)["step"] == "1.1"` and `step_file == "overlord/1_intake/1_determine_project_status/skills.md"`.
  - `test_new_brief_reaches_scope_review`: `advance("new", info, "1.1", requirements=("Create notes",), name="Notes", audience="Me", purpose="Keep notes", skip_constraints=True)`; follow returned steps with the needed answers until `draft_file` is returned; assert that step is `"1.5"`.
  - `test_approval_enters_design_2_1`: then `advance("approve", info, "1.5", approve=True)` → `step == "2.1"`, `step_file == "overlord/2_architecture_and_planning/1_user_flows/skills.md"`.

- [ ] **Step 2: Run** `python3 -m unittest overlord.tooling.tests.test_intake -v` → FAIL (old `3.3`/`4.1` IDs or old paths).

- [ ] **Step 3: Implement.** Change the constants and `STEPS` paths; `_complete_step(text, 3)` calls become `_complete_step(text, 1)`; delete `LEGACY_BRIEF_FILES`, `LEGACY_HANDOFF_PROMPTS` and the two shim blocks in `_read_cursor` (the `LEGACY_BRIEF_FILES.get` block and the `step == "3"` block), and use `prompt = action` where the legacy lookup was.

- [ ] **Step 4: Run** → PASS.

- [ ] **Step 5: Commit** `refactor: renumber intake steps to stage 1`

---

### Task 6: work.py: renumber, check --id, gate, Stage 3 cursor

**Files:**
- Modify: `overlord/tooling/work.py`, `overlord/tooling/focus_plan.py:179-180,284`
- Test: `overlord/tooling/tests/test_work.py`

**Interfaces:**
- Consumes: `roadmap.Roadmap`, `roadmap.gate`, `roadmap.verify`, `roadmap.position`, `roadmap.GateError`, `roadmap.RoadmapError`; `tests.workspace.make_workspace`, `set_cursor`.
- Produces:
  - `work(action, ..., item=None, signoff=False, reopen=False, verify=False)` with `action` in `("resume","propose_stack","save_design","approve_design","check","checkpoint","gate")`.
  - CLI: `--id ITEM`, `--signoff`, `--reopen`, `--verify` (with `gate`); `--id` on `check`.
  - Evidence JSON gains `"item": <id or null>` and `"error": "timeout" | "changed" | "oserror" | null`.
  - Result of `gate` = `_pending(...)` plus `"version"`; `gate --verify` returns `{"problems": [...]}`.

Decided constants:

```python
DESIGN_REVIEW_STEP = "2.6"
SETUP_STEP = "2.7"
STEPS = {
    "2.6": ("2_architecture_and_planning/6_roadmap", DESIGN_REVIEW),
    "2.7": ("2_architecture_and_planning/7_set_up_project", "<old 5.1 text>"),
    **{f"3.{n}": (f"3_development_loop/{name}", "") for n, name in enumerate(LOOP_FOLDERS, 1)},
    "4.1": ("4_finalization/1_full_test_suite", "<old 6.1 text>"),
    "4.2": ("4_finalization/2_fix_and_retest", "<old 6.2 text>"),
    "4.3": ("4_finalization/3_validate_against_scope", "<old 7.1 text>"),
    "5.1": ("5_handoff_and_deployment/1_prepare_deliverable", "<old 8.1 text>"),
}
# phase: (stage, next step on pass, doc, substeps completed on pass, completes stage)
PHASES = {
    "testing": ("4", "4.3", "test-results.md", ("4.1", "4.2"), False),
    "validation": ("4", "5.1", "validation-results.md", ("4.3",), True),
    "handoff": ("5", None, "handoff.md", ("5.1", "5.2", "5.3"), True),
}
FAILED_STEP = {"testing": "4.2", "validation": "4.3", "handoff": "5.1"}
```

Behavior changes (line refs are current file):
- `_move` (75): completed cursor uses `"5.3"`; accepts optional `action` override (Stage 3).
- `_pending` (181): `4.` → `2.` (steps 2.1–2.6); setup context at `2.7` (was `5.`); `{"5","6","7","8"}` → `{"3","4","5"}` plus `2.7`; `7.` scope context → `4.3`; previous-phase suggestion `step[0] in "678"` → `"45"`; delete `completed_slices`. For step `3.x`, recompute from `roadmap.position` and include `"item"`, `"version"`.
- `_run_check` (368): allowed at `2.7`, `3.x`, `4.x`, `5.x`; in Stage 3 `item` is required, must exist in the roadmap and belong to the current module (else refuse "Pass --id with a roadmap item of module <id>."); `kind` must be `behavior` in Stage 3. Passing `startup` at `2.7` with `_requires_checks`: tick 2.1–2.7 and Stage 2, set roadmap `Version: 0.0.0.0`, move cursor to the `position()` result (replaces the `_checkpoint(... "implementation" ...)` call).
- `_checkpoint` (532): drop the `implementation` branch and `slice_name`/`final` params; use `PHASES` tuple; failed → `FAILED_STEP`. Handoff passed → roadmap `Version` becomes `f"{master + 1}.0.0.0"`.
- `_handoff_details` (496): setup check step `"5.1"` → `"2.7"`.
- `approve_design` (650): additionally `Roadmap.parse` the roadmap and require ≥1 module (refuse with the `RoadmapError` text); move to `"2.7"`.
- `propose_stack`/`save_design` regex `4\.[1-7]` → `2\.[1-6]`.
- New `gate` action: require step `3.x`; parse roadmap; load checks from `test-results.md` (all `overlord-check` records, in order); call `roadmap.gate(..., today=str(date.today()))`; for a returned check, re-hash its files and refuse `"Checked files changed. Rerun the check before gating."` on mismatch; write roadmap; on the last signoff move cursor to `4.1`; else cursor = `position()`. `--verify` returns problems without writing.
- `focus_plan.py`: `"5.1"` → `"2.7"` and message text.

- [ ] **Step 1: Write failing integration tests** (`test_work.py`; each builds a workspace with `make_workspace`, writes `docs/scope-and-acceptance.md` with `## In Scope\n- FR-1: Add numbers\n## Deferred\n`, a `main.py`, `check_ok.py` (exit 0), `check_fail.py` (exit 1), and a roadmap with one module `0.1`, one feature `0.1.1`, one task `0.1.1.1 | test: check_x.py`, where `check_x.py` content is swapped between failing and passing):
  - `test_approve_design_requires_roadmap_module`: empty roadmap at step 2.6 with saved design → `error` contains `"no modules"`.
  - `test_setup_check_enters_loop`: cursor `2.7`, CHECK_GATE recorded, roadmap has module `0.1` with feature `0.1.1` and no tasks; passing startup check → `step == "3.1"`, `item == "0.1"`; roadmap `Version: 0.0.0.0`.
  - `test_stage3_check_requires_item`: at `3.4`, `check` without `item` → `error` contains `"--id"`.
  - `test_task_gate_red_green`: fail check `--id 0.1.1.1`, swap file to pass, pass check, `gate 0.1.1.1` → roadmap line ticked with `red:`/`green:`; `result["version"] == "0.1.1.1"`; `result["step"] == "3.5"`.
  - `test_gate_refuses_when_files_changed_after_green`: edit `check_x.py` after green → `error` contains `"changed"`, roadmap unchanged.
  - `test_last_signoff_moves_to_finalization`: gate feature and module with passing checks, `gate --signoff` without approval → error; with `approved=True` → `step == "4.1"`.
  - `test_validation_and_handoff_phases`: at `4.1` passing behavior check + `checkpoint testing passed` → `4.3`; `checkpoint validation passed` with `FR-1` in markdown → `5.1`; `checkpoint handoff passed` → status `Complete`, roadmap `Version: 1.0.0.0`.

- [ ] **Step 2: Run** `python3 -m unittest overlord.tooling.tests.test_work -v` → FAIL.

- [ ] **Step 3: Implement** the behavior changes above.

- [ ] **Step 4: Run** the full suite `python3 -m unittest discover -s overlord/tooling/tests -t . -v` → all PASS. Then `grep -nE '"[5-8]\.[0-9]"|4\\\.\[1-7\]' overlord/tooling/*.py` → only intended matches (`"5.1"`–`"5.3"` handoff).

- [ ] **Step 5: Commit** `feat: gate roadmap items on check evidence; renumber work steps`

---

### Task 7: OpenCode plugins

**Files:**
- Modify: `.opencode/plugins/overlord-work/index.ts`, `overlord-continue/index.ts`, `overlord-intake/index.ts`, `overlord-setup/index.ts`

**Interfaces:**
- Consumes: Task 6 CLI (`gate --id`, `--signoff --approved`, `--reopen`, `--verify`; `check --id`), Task 5/6 step IDs.

- [ ] **Step 1: Apply the mapping** to every step literal and `overlord/<old folder>` URL (list from `grep -nE '"[1-8]\.[0-9]"|startsWith\("[1-8]|[1-8]_[a-z_]+/' .opencode/plugins/*/index.ts`). `phases` map: stage `"4"` → `testing` for 4.1/4.2 and `validation` for 4.3; `"5"` → `handoff`; remove `implementation`. In overlord-continue replace `5.1`→`2.7`, `5.2`→ any `3.` step, `7.1`→`4.3`, `8.1`→`5.1`.

- [ ] **Step 2: Add gate** to overlord-work: `action` enum gains `"gate"`; args `id` (string), `signoff`, `reopen`, `verify` (booleans), `approved` reused; map to CLI flags. Signoff requires a user message matching `/\bapprove module\b/i` (same pattern as the existing `designApproval` check). `overlord_check` gains optional `id` → `--id`. In Stage 3 remove `overlord_checkpoint` from offered tools (gate replaces it).

- [ ] **Step 3: Verify** each file parses: `npx --yes esbuild .opencode/plugins/<name>/index.ts --log-level=error > /dev/null` for all four → no output. Re-run the Step 1 grep → only new IDs.

- [ ] **Step 4: Commit** `feat: point OpenCode plugins at v0.2 stages and gate`

---

### Task 8: Agent prompt, entry points, README

**Files:**
- Modify: `overlord/agent.md`, `.agents/skills/overlord/SKILL.md`, `.claude/agents/overlord.md` (only if it names old steps), `README.md`

- [ ] **Step 1: Rewrite `agent.md`** keeping its structure: greeting `Overlord v0.2.0`; sections Intake (new step IDs 1.1–1.5), Architecture and Planning (2.1–2.7, roadmap written in 2.6, `approve design`), Development Loop (one paragraph pointing to `3_development_loop/skills.md`, `check --id`, `gate`, `approve module`), Finalization and Handoff (checkpoint phases). Add this section verbatim:

```markdown
## Output rules

- Lead with the result or the one blocking question. No preamble, recap, or tool narration.
- Status line: `v<version> <item> — <passed|failed|blocked>: <one line>`.
- Reviews (requirements, design, roadmap, module check): ≤10 lines plus file links.
- Ask only questions that block progress, one at a time.
```

Keep the shell fallback paragraph, updated to `work.py check --id ITEM ...` and `work.py gate --id ITEM [--signoff --approved | --reopen]`, `work.py gate --verify`.

- [ ] **Step 2: README.** Replace the Process list with the five stages and a short Development Loop and Versioning subsection (copy the spec's versioning table). Update Project records to include `docs/roadmap.md`. Add a Tests line: `python3 -m unittest discover -s overlord/tooling/tests -t .`.

- [ ] **Step 3: Entry points.** Update step references in `.agents/skills/overlord/SKILL.md` and `.claude/agents/overlord.md` if any.

- [ ] **Step 4: Verify.** Full suite PASS; links test PASS; `grep -rnE "v0\.1\.8|Step [5-8]:|\b[6-8]\.[0-9]\b" overlord/agent.md README.md .agents .claude` → no stale references.

- [ ] **Step 5: Commit** `docs: v0.2.0 agent prompt, output rules and README`
