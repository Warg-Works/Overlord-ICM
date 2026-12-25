# 3.1 Finalize module plan

## Inputs

- **ref**: [principles.md](../../_config/principles.md).
- **work**: [roadmap](../../docs/roadmap.md), [feedback](../../docs/feedback.md), [architecture graph](../../tooling/graph.md).

## Process

When `resume` returns `branch`, do what it says first ([Branches](../../agent.md#branches)), then what `issues_due` says ([Issues](../../guides/issues.md)).

Parallel modules are off unless the user turns them on (`"parallel_modules": true` in [branches.json](../../_config/branches.json)), and need Overlord in git ([Branches](../../agent.md#branches)): a worktree holds only what is committed. Then a module that keeps to its own files declares them: `| owns: src/print, tests/print`. `work.py parallel` lists the modules that can be built at the same time: they wait for nothing unfinished and own different files, so no two edit one file.

Their plan is made on `dev`, in the project's own folder: the `owns:` lines of all of them, and the features and tasks as far as they are planned now. Commit it there before any of them begins, since the worktrees start from `dev`. Then each gets its own worktree and branch by the `start` that `work.py parallel` gives, and its own builder session; what is not planned yet is planned there. Make no branch of a module by hand: the project's folder stays on `dev`, because git allows a branch in one worktree only. On a module's branch `resume` works on that module only. Files another of them owns are refused. They pass the same gates and merge in any order, each after `work.py merge` and through its own reviewed pull request. Modules get their version in the order in which they reach `dev`, so put their tags on after that.

When the user wants a limit, put `| budget: <minutes>` into the module's heading in the roadmap. Once its work reaches it, `resume` stops and asks them whether to go on. `work.py metrics` shows for each module the minutes of work and of tests, the test runs and the quality checks (`hunts`), failed or not.

Run `python3 overlord/tooling/work.py gate --verify` (tool: `overlord_work` with `action:"gate"`, `verify:true`). Read the module from the `roadmap_slice` (`python3 overlord/tooling/work.py roadmap`, tool: `overlord_work` with `action:"roadmap"`). With a specification, `requirements` in the result of `resume` are what this module has to meet. Read the sections of `docs/specification.md` that they touch, and decide open questions that are due with this module. At `technical` write the detail that it needs into the chapters of its parts now. Pull Backlog items targeting this module (or file them under a later one); one with a number, `#12`, keeps it as `| issue: 12` on the feature or task that does it. When the user agrees to a repair there, end its line with `(agreed)`: `resume` names it when everything else waits. `resume` names a wrong `depends:`; reorder the roadmap then. Renumber only unstarted modules; never change a started or signed-off ID.

If order or scope changed, run `gate --verify` again (same command), show the roadmap diff and ask for approval. Otherwise continue.

**A plan made ahead**, for a module that builds on one which is not in `dev` yet, ends with its tasks: no decision, no approval, no test and no code. Then `work.py wait --id M<n> --for M<m> --markdown "<what the plan takes from it>"`. When that module is in `dev`, `resume` brings you back: compare what you wrote there with the code, correct the plan, and end the wait.

**Does the module leave the design?** Ask it every time, also on the light path: does it need something that the design does not cover, or that contradicts the specification, the design record or a decision? `resume` waits for the answer.

- No: `python3 overlord/tooling/work.py deviate --id=M<n> --outcome passed` records `deviates: none`.
- Yes: write a decision, correct what it changes, then run the same command ([how, and when it waits for the user](../../guides/specification.md#5-while-it-is-being-built)). No code before that.
- Found later, by whoever builds, repairs or reviews: `deviate --id=M<n> --markdown "<what>"`. `resume` then brings the planner back here.

## Outputs

Updated [roadmap](../../docs/roadmap.md). Next: [3.2](../2_features/skills.md).
