# 3.6 Validate module

## Inputs

- **ref**: [principles.md](../../_config/principles.md), `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md)).
- **work**: the module's ticked features, [roadmap](../../docs/roadmap.md).

## Process

### What blocks

Only a serious problem fails a quality check or a review: lost data, a skipped or wrong approval, or access for somebody who may not have it, however rare, and a crash or another fault that an ordinary user meets at usual sizes, speeds and settings, accessibility included. A missing test, a finding in test code or any other that needs rare input or a rare combination is not: it gets no repair and no new quality check, but a line `- Backlog: <place and what>` in the report, which the tool adds to the Backlog of the roadmap.

### Quality check

When all features are done, `python3 overlord/tooling/work.py quality --id=<module>` returns what the quality check needs. Start a sub-agent and give it exactly that, with the instruction to follow the named `read` file. The tester has the role `hunter` in [assignments.md](../../_config/assignments.md), and this step the key `3.6-hunt`. When it belongs to another harness or model, hand it over: that one follows the named file itself. A model that planned or built the module does the check only in a fresh session.

When the tester's provider refuses, or its usage limit is reached: `python3 overlord/tooling/work.py quality --id=<module> --outcome=refused` (or `limit`) with its message as `--markdown`, from any session. When one was noted before, `--from="<harness> <model>"` says which one it is now. Never reword the request to get it past a filter, and don't try the same model again. The result says who does the check then: the second tester, `Second hunter` in [assignments.md](../../_config/assignments.md), or the user decides. Overlord writes into the review who did it and why; where no harness is named, say in the report which model it was.

Check each finding yourself before you believe it. Save the report, with what became of each finding, as text in a file:

- Nothing serious found: `python3 overlord/tooling/work.py quality --id=<module> --outcome=passed --markdown-file=PATH`.
- Serious defects: the same with `--outcome=failed`. `resume` then goes back to planning. Put a task for each into a new feature `F Fix: ...`, worded as the defect and its regression test, and the kind into `## Missed so far`, and build them test first. `resume` asks for the next quality check by itself, which only gets the fixes.
- What could be simpler is no defect and needs no task: take out what you agree with before you record the quality check, run the test of that place, and let the tester look at the change. Say in the report what stays and why.
- Code that changed after the last quality check is checked again only while the module had fewer than `failed_hunts` of them (2 unless [limits.json](../../_config/limits.json) says otherwise, one fewer on the light path). After that a change needs no new one.
- When that many quality checks of a module have failed, the approval of 3.6-hunt decides. `user` (and `risky` for a module that names something risky): ask the user whether to fix and check again, or put the rest into the Backlog and go on; record the next quality check with `--approved` after their answer, and from then on each failed one asks them again. `auto`: take the recommended choice that `resume` names, without asking; Overlord records it.
- A module gets at most `max_hunts` quality checks (3 unless limits.json says otherwise). When the last fails, Overlord makes a follow-up module “<module> leftovers” from its findings, at the end of the milestone. It has to be done before `dev` goes into `main`, and `status` says so. Only a module that uses or changes what a finding marked `- Urgent:` touches waits for it: name those at the end of the entry, `Holds up: M4, M6` or `Holds up: none`. Take it out of a `depends:` where no finding touches the module, also in a follow-up from before. The module goes on: its own tests run once more at its gate and must pass as before, so move tests that only show the findings into the follow-up module's plan. Under `user` on 3.6-hunt it asks first: the follow-up module (recommended, `quality --outcome passed --approved`) or one more quality check.
- The user does not want a quality check: `--outcome=skipped --approved`.

### Access and data review

A module whose plan names something risky (stored data, security, the network, money, deleting, a public interface) gets a review of access and data from the tester before its gate: `resume` says what goes into `overlord/docs/security/<module>.md`. The gate refuses the module without it.

### Proofs

At `technical` the gate also waits for the [proofs](../../guides/specification.md#1-the-level) of the module's parts. `resume` names the command.

### Write the documentation

Follow [document](./document/skills.md). The writer does it from the finished module: the diff, its component pages, its part of the specification and the docs that exist, not the builder's session. It comes before the review, so that the reviewer can hold it against the code.

### Run the tests

`overlord_check` with `id:"<module>"` alone, or `python3 overlord/tooling/work.py check --id=<module>`, runs the test files that the module added or changed and those that import or name a source file it changed ([Test runs](../../agent.md#test-runs)). `list` in the answer says how many. A break far from the change is found at the end of the milestone, where the whole suite runs. A link that this does not see, such as a data file or a page that a group of tests looks at, goes into [affected.json](../../_config/affected.json). List tests that were skipped for a missing device as unverified.

Run it once, after the last repair of the quality check. What it finds red is always repaired, also after the last quality check and without a question: no limit on quality checks counts here. When something fails, or for a repair after a review, the same command runs only what failed and the test that you name with `--file`. It has no time limit; while it runs, `status` says how long its last run took. A test that fails with nothing beside it and passes when it runs again is flaky: it does not fail the check, but goes into `overlord/docs/flaky.md` and the Backlog. Flaky three times in a row, it fails. A test that fails beside others and passes alone does fail the check: it shares something with them. Repair that ([Test runs](../../agent.md#test-runs)).

For a module with `platforms:`, run this check on each listed system. Before switching machines commit the code and `overlord/docs/`, or copy `overlord/` over when git leaves it out. Gate once at the end: the gate names any platform still missing. The gate rebuilds the component pages. Check that the data flow and layers in the [architecture graph](../../tooling/graph.md) still hold, and give every file in `undescribed` and component in `without_layer` its line. The gate refuses a module when components use each other in a circle, or use one in a layer above them. Look at `worth_a_look` too: these places are often wrong, not always. Then gate: `overlord_work` with `action:"gate"`, `id:"<module>"`, or `python3 overlord/tooling/work.py gate --id=<module>`.

### Test accessibility

For a module with screens, when the specification asks for accessibility: go through [the list](../../guides/accessibility.md#3-test-it) with the running program. Write under `## Accessibility` in the brief what you saw at each point, and what nobody tested. What fails becomes a task with a test. The review does not begin without this section.

### Review with fresh eyes

A module on the light path has no review of its own: its quality check is enough. Otherwise, after the gate, `python3 overlord/tooling/work.py review --id=<module>` returns what a reviewer needs. Start a sub-agent and give it exactly that, with the instruction to follow the named `read` file. Do not add what you think of the module, where you had doubts or what you expect. Without sub-agents, ask the user to open a new session for it. When `3.6-review` belongs to another harness than the one that built the module, hand it over: that harness follows the named file itself.

Check each finding yourself before you believe it. Save the review, with what became of each finding, as text in a file:

- Nothing serious found: make what it lists as `- Repair:` first, then `python3 overlord/tooling/work.py review --id=<module> --outcome=passed --markdown-file=PATH`.
- Serious defects: the same with `--outcome=failed`. Add the kinds that your tests missed to `## Missed so far`. Reopen the module, add a task for each, build them, gate again, and have the fixes reviewed.
- A deviation from the design that no decision records: `deviate --id=<module> --markdown "<what>"` ([3.1](../1_finalize_module_plan/skills.md)), whatever the outcome.
- The user does not want a review: `--outcome=skipped --approved`.

In a git repository, code that changed after the quality check is checked once more before the user sees the module. `quality --id=<module>` then names only these changes.

### Push

Push the module or open its pull request into `dev` ([Branches](../../agent.md#branches)) only when `resume` has reached 3.7: by then every line was checked and reviewed. When the user wants it sooner, say what is still open and do as they say. What a reviewer or a tool on the server still finds there goes the same way: check it, add a task with a test, write the kind under `## Missed so far`, and have the fix checked before the next push, also in a module that is signed off (`quality --id=<module>`).

## Outputs

Ticked module, results in `docs/checks/<module id>.md` and the review in `docs/reviews/<module id>.md`. Next: [3.7](../7_user_check/skills.md).
