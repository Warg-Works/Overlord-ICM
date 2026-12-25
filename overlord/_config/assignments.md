# Assignments

Who does each role, with which model, and who approves each section. Edit any time, or run `work.py assign --owner "builder=codex gpt-5 high" --approval 3.7=auto`. `--owner preset=standard` sets every role to the models that the user chose; `standard-claude` and `standard-chatgpt` are for people with one provider.

- **Harness:** one word, such as `claude-code`, `codex` or `opencode`. `any` is whichever is running. They take turns and never run at once. When the next section is not yours, follow [Handoff](../agent.md#handoff).
- **Model:** optional, and may end with an effort: `gpt-5 high`, or only `high`. Blank is what the harness uses by itself. A short Claude name (`opus`, `sonnet`, `fable`) means the newest version.
- **Session:** where a harness is named, each role has its own, also with the same model. A role that continues keeps its session; `new` starts a fresh session or sub-agent with only the step brief.
- **Tester:** the role `hunter`. It does the quality check of 3.6.
- **Second hunter:** the second tester, optional, the last line of this file: a model of another provider. It does the quality check when the provider of the `hunter` refuses it or its usage limit is reached: `work.py assign --owner "second-hunter=opencode opus high"`. With `none` you are asked then.
- **Approval:** it holds for everything that comes up in the section: its approval, the decisions written in it, its limits and the agent's own questions. `user` always waits for the user. `auto` never waits: Overlord takes the recommended choice and records it in overlord/docs/auto-choices.md, which `status` shows until the user has looked. `risky` waits only when it is dangerous (stored data, security, the network, money, deleting, a public interface), otherwise as `auto`; it is for 3-plan, 3.4-decide, 3.4-dispute, 3.4-fix, 3.6-hunt and 3.7: `work.py assign --approval 3.7=risky`. Decisions of a module follow 3-plan, those of the design 2.6; the limits of [limits.json](limits.json) follow 3.4-fix and 3.6-hunt. Only the user decides this. Sections whose tests decide are always `auto`.

| Role | Steps | Harness | Model | Session |
|---|---|---|---|---|
| `planner` | 1, 2.1–2.4, 2.6, 3.1–3.3, 3.4 tests, 5 | any | | continues; new at each milestone |
| `designer` | 2.5, 3.2 | any | | new for each job |
| `builder` | 2.7, 3.4 code and decide, 3.5, 3.6 test, 3.7, 3.8 | any | | one for each module |
| `writer` | 3.6 docs, 5.1 README, changelog, release notes and handoff | any | | continues; new at each milestone |
| `fixer` | 3.4 fix after the builder's tries, 4.2 | any | | new for each job |
| `hunter` | 3.6 quality check, 4.1 | any | | new for each job |
| `reviewer` | 3.4 disputes, 3.6 review, 4.3 | any | | new for each job |

A section follows its role while its row says `any` and no model; a harness or model there is for that section alone.

| Key | Section | Harness | Model | Approval |
|---|---|---|---|---|
| `1` | 1 Requirements | any | | user |
| `2-arch` | 2.1–2.4 Architecture and interfaces | any | | auto |
| `2.5` | 2.5 Style guide: colors, type, shared parts | any | | auto |
| `2.6` | 2.6 Roadmap, and the whole design | any | | user |
| `2.7` | 2.7 Set up the project | any | | auto |
| `3-plan` | 3.1–3.3 Plan the module | any | | auto |
| `3-ui` | 3.2 UX and UI of the module | any | | auto |
| `3.4-test` | 3.4 Write the test | any | | auto |
| `3.4-code` | 3.4 Write the code | any | | auto |
| `3.4-decide` | 3.4 Compare and decide | any | | user |
| `3.4-fix` | 3.4 Fix after the builder's tries | any | | user |
| `3.4-dispute` | 3.4 Decide whether a test is wrong | any | | user |
| `3.5` | 3.5 Test the feature | any | | auto |
| `3.6-hunt` | 3.6 Quality check | any | | user |
| `3.6-docs` | 3.6 Write the documentation | any | | auto |
| `3.6-test` | 3.6 Test the module | any | | auto |
| `3.6-review` | 3.6 Review with fresh eyes | any | | auto |
| `3.7` | 3.7 Finished module | any | | user |
| `3-tidy` | 3.8 Tidy up the milestone | any | | auto |
| `4.1` | 4.1 Test the whole project | any | | auto |
| `4.2` | 4.2 Repair what fails | any | | auto |
| `4.3` | 4.3 Check the requirements | any | | auto |
| `5-docs` | 5.1 README, changelog, release notes and handoff | any | | user |
| `5` | 5 Release and handoff | any | | user |

Second hunter: none
