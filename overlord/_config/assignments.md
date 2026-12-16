# Assignments

Who does each section, with which model, and who approves it. Edit any time, or run `work.py assign --owner "3.4-code=codex gpt-5 high" --approval 3.7=auto`.

- **Harness:** one word, such as `claude-code`, `codex` or `opencode`. `any` is whichever is running. They take turns and never run at once. When the next section is not yours, follow [Handoff](../agent.md#handoff).
- **Model:** optional, and may end with an effort: `gpt-5 high`, or only `high`. Blank is what the harness uses by itself.
- **Approval:** `user` waits for the user, `auto` goes on without them. Only the user decides this. Sections whose tests decide are always `auto`.

| Key | Section | Harness | Model | Approval |
|---|---|---|---|---|
| `1` | 1 Requirements | any | | user |
| `2` | 2.1–2.6 Design and roadmap | any | | user |
| `2.7` | 2.7 Set up the project | any | | auto |
| `3-plan` | 3.1–3.3 Plan the module | any | | auto |
| `3.4-test` | 3.4 Write the test | any | | auto |
| `3.4-code` | 3.4 Write the code | any | | auto |
| `3.4-decide` | 3.4 Compare and decide | any | | user |
| `3.5` | 3.5 Test the feature | any | | auto |
| `3.6-test` | 3.6 Test the module | any | | auto |
| `3.6-review` | 3.6 Review with fresh eyes | any | | auto |
| `3.7` | 3.7 Finished module | any | | user |
| `4-test` | 4.1–4.2 Test the whole project | any | | auto |
| `4-validate` | 4.3 Check the requirements | any | | auto |
| `5` | 5 Release and handoff | any | | user |
