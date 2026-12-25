# 3.7 User check

## Inputs

- **work**: gated module in the [roadmap](../../docs/roadmap.md), [feedback](../../docs/feedback.md).

## Process

Post a summary of at most 10 lines: version, what was built, how to try it, what the review found, where the module deviates from the design (`deviations` in the result of `resume`), known limits, and what `waiting` names with `look`. Link the status page (`overlord/docs/status.html`), which lists what to try and shows the pictures of the module. Then ask for the approval ([Asking the user](../../agent.md#asking-the-user)). Add every `Look and listen` item from `docs/modules/M<n>.md` as something for the user to check, and never report those as verified. Then let the module wait and go on with what `wait` names.

- Feedback on this module: log it in [feedback.md](../../docs/feedback.md), what holds from now on as a [rule](../../agent.md#handoff), add features or fix tasks to the roadmap (new IDs), run `python3 overlord/tooling/work.py gate --id=<module> --reopen` (tool: `overlord_work` with `action:"gate"`, `id:"<module>"`, `reopen:true`), and go to [3.1](../1_finalize_module_plan/skills.md) for this module.
- Signoff refused because checked files changed: run `python3 overlord/tooling/work.py check --id=<module> --file=<the test of the change>`, then sign off again. The document step stays valid, and the review too unless code that it read changed; the message says which.
- Defect in a module that is signed off already: add a feature `F Fix: <problem>` with its tasks to that module, also while a later module is in progress. `resume` takes it first, and the module stays signed off. Before the repair, write one line under `## Missed so far` in [session-notes.md](../../docs/session-notes.md): which test or temporary change of the mutation testing should have shown it, and why it did not. Anything new belongs to the current module.
- The user told you earlier to go on without them: sign off with `--signoff --approved --delegated` (tool: add `delegated:true`). Where the user approves modules (3.7 is `user`), the module stays in `review_pending` until they approve it, also in a later step. On auto nobody has to look: don't list it as waiting for them.
- `approve module`: only after the user says "approve module", run `python3 overlord/tooling/work.py gate --id=<module> --signoff --approved` (tool: `overlord_work` with `action:"gate"`, `id:"<module>"`, `signoff:true`, `approved:true`). In a git repo, use the returned `tag`, such as `v0.5.0-2`, and do what `merge` says ([Branches](../../agent.md#branches)). Bring [session-notes.md](../../docs/session-notes.md) up to date.

## Outputs

Signed-off module. Next module: [3.1](../1_finalize_module_plan/skills.md). None left: [Stage 4](../../4_finalization/skills.md).
