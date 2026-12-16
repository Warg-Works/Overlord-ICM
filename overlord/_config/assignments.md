# Assignments

Who runs each step. Edit any time, or run `work.py assign --owner 3.4-code=codex`; harnesses take turns, never run at once. `any` = whichever harness is running. Harness is one word, e.g. `claude-code`, `codex`, `opencode`. Model is optional, and may end with an effort: `gpt-5 high`, or only `high`. Blank = what the harness uses by itself. When the next step is not yours, follow [Handoff](../agent.md#handoff). Giving `3.4-test` and `3.4-code` to different harnesses means two switches per task.

| Key | Steps | Harness | Model |
|---|---|---|---|
| `1` | 1.x Intake | any | |
| `2` | 2.x Architecture and planning | any | |
| `3-plan` | 3.1–3.3 Module planning | any | |
| `3.4-test` | 3.4 Write test, record red | any | |
| `3.4-code` | 3.4 Least code, green, refactor, gate | any | |
| `3-validate` | 3.5–3.6 Validate feature and module | any | |
| `3.7` | 3.7 User check | any | |
| `4` | 4.x Finalization | any | |
| `5` | 5.x Handoff and deployment | any | |
