# Overlord: per-step harness and model assignments

Status: approved 2026-12-13 · extends `2026-12-13-module-dev-loop-design.md`

## Intent

Let the user choose which harness (Claude Code, Codex, OpenCode) and model handles each step, change that at any time, and switch harnesses mid-project. Harnesses take turns; they never run at once (that would break the ICM's single sequential agent). Nothing is hard-wired to a vendor.

## Goals

1. One user-editable file assigns harness and optional model per step group. Default `any` everywhere means no switching.
2. On resume and before each step, the agent compares the assignment with itself. When the step belongs to someone else, it writes a short handoff note and stops, naming who to open next.
3. The user can switch on demand ("hand off to Codex now", "use GPT for module 3"). Opening a different harness and saying resume also works: the agent asks once whether to take over and updates the file on yes.
4. Step 3.4 splits into **test** (write test, record red) and **code** (least code, green, refactor, gate) so the halves can be assigned separately.
5. Fix the stuck-signoff residual from the dev-loop review: after a gated module's files change, `gate --reopen` must work so the module check can rerun.

## Non-goals

- Running two harnesses at once, item reservations, per-harness git branches.
- Python enforcement of who may run `check`/`gate`. Nothing can reliably detect the harness or model, so an agent would only declare itself. The agent checks the file.

## Approaches

| | A. Markdown file, agent self-checks (**chosen**) | B. Python refuses wrong-harness check/gate |
|---|---|---|
| Enforcement | Agent compares its own harness/model to the file | Python compares a self-declared harness |
| Real strength | Same as B (both rely on the agent's self-report) | False confidence |
| Code | Parser + one result field | Parser + flags + refusals in every action |
| ICM fit | "Configure the factory" in files | Control flow moves into code |

User chose A.

## Design

### `overlord/_config/assignments.md`

```markdown
# Assignments

Edit any time. `any` = whichever harness is running. Harness: claude-code | codex | opencode | any. Model is optional (blank = any model in that harness).

| Key | Steps | Harness | Model |
|---|---|---|---|
| `1` | Intake | any | |
| `2` | Architecture and planning | any | |
| `3-plan` | 3.1–3.3 Module planning | any | |
| `3.4-test` | 3.4 Write test, record red | any | |
| `3.4-code` | 3.4 Least code, green, refactor, gate | any | |
| `3-validate` | 3.5–3.6 Validate feature and module | any | |
| `3.7` | User check | any | |
| `4` | Finalization | any | |
| `5` | Handoff and deployment | any | |
```

Step → key: `1.x`→`1`, `2.x`→`2`, `3.1–3.3`→`3-plan`, `3.4` with no red check for the current task → `3.4-test`, with one → `3.4-code`, `3.5–3.6`→`3-validate`, `3.7`→`3.7`, `4.x`→`4`, `5.x`→`5`. A missing file, missing row or blank harness means `any`.

### Tooling

- New pure module `overlord/tooling/assignments.py`: `parse(text) -> dict[key, {"harness", "model"}]`, `key_for(step, red_recorded) -> str`, `lookup(rows, key) -> {"key", "harness", "model"}`.
- `intake.resume` and `work.py resume` (and every `_pending` result) include `"assigned": {"key", "harness", "model"}` for the current step.
- The OpenCode plugins' injected step context includes the assignment line.

### Agent behavior (agent.md + step files)

- After resume and before starting a step: if `assigned.harness` is not `any` and is not you (or `assigned.model` is set and is not your model), append a note to `overlord/docs/handoff-log.md` (`Date | From | To | Step | Done | Next | Watch`), reply `Next: <step> → <harness> <model>. Open it and say resume.`, and stop.
- The user opened you for a step assigned elsewhere: ask once to take over; on yes, set that row to you and continue.
- "Hand off to X now" or "use X for Y": edit the row(s), write the note, stop if the current step now belongs to X.
- 2.7 setup asks once: "Who should do what? Default: any." and fills the file.
- 3.4 step file splits into `## Test` and `## Code` parts, matching the keys.

### Sign-off recovery

`roadmap.gate(..., reopen=True)` no longer requires an unticked descendant: reopening a gated, unsigned module with nothing new unticks only the module and clears its `gate:`, so `position()` returns 3.6. Step 3.7 says: "If signoff says checked files changed: `gate --id=<module> --reopen`, rerun the module check (3.6), gate it."

## Left to the builder

Exact table-parse regex, handoff-log template wording, how plugins phrase the assignment line.
