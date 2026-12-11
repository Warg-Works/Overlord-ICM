# 5.2 Build one piece at a time

## Inputs

[Confirmed plan](../../docs/design-record.md), [accepted scope](../../docs/scope-and-acceptance.md), and the current check result when resuming.

## Work

Build one behavior through the real app. Match approved routes, request bodies and responses. Write a finite test that reads the change back with independent data. Give `overlord_check` the test command as an argument array and both test and source paths in `files`.

For visual work, follow the approved UI/UX plan and preview linked in the design record. Keep the planned states and keyboard paths with each screen.

For auth, store password hashes. Prove that a registered user can sign in and access a private resource. Set cookies on the response you return. Check invalid credentials, guest denial and session revocation after sign-out.

On failure, read the first relevant error and the full enclosing function or block. Edit that block in one change. Rerun the failing test, then earlier checks for the flow before checkpointing.

With local Ollama, give `overlord_file` the path, task and relevant dependencies. For additions, omit `lines` and `function_name`. Use them to replace existing code during repairs.

From the project root, use `python3 overlord/tooling/focus.py FILE TASK --read PATH`. For a multi-file slice, use `python3 overlord/tooling/focus_plan.py --name SLICE --task TASK --read PATH`. Resume with `--name SLICE`. Run the resulting tests with `overlord_check`.

## Outputs

Source and tests, [Test Results](../../docs/test-results.md), and a verified slice in the [implementation log](../../tooling/info.md#log). Continue to [5.3](../3_record_work/skills.md) when the scope works.
