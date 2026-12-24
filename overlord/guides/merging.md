# Merging

The user decides in [branches.json](../_config/branches.json). Change it only when they say so. Nothing there covers `main`: the user merges into it, or says yes to exactly that merge. Never get around a rule of the server.

## Copilot reviews

With `"copilot_review": true`, GitHub's Copilot reviews every pull request, also those into `main`.

1. As soon as the pull request is open: `gh pr edit <number> --add-reviewer "@copilot"`.
2. Wait for the review: `gh pr view <number> --json reviews` lists one by `copilot-pull-request-reviewer` for the commit that you asked about.
3. Check each finding yourself before you believe it. Repair what is real ([Push](../3_development_loop/6_validate_module/skills.md#push)), and answer the others in one line each.
4. After repairs, push and ask once more. Repair what is real in the second review too, but do not ask a third time.

Until the last review that you asked for is dealt with, the pull request is not ready to merge. When Copilot refuses, or says nothing for 20 minutes, tell the user and let them decide.

## Merging into dev yourself

With `"merge_into_dev": "auto"`, the user has agreed to this merge for every module that is signed off, for its repairs and for the tidying up.

1. Run `work.py merge` ([Branches](../agent.md#branches)), push the branch, open its pull request into `dev`, and have it reviewed if that is on.
2. Merge it with a merge commit as soon as `merge_check` in `resume` says `may_merge`, and exactly that commit: `gh pr merge <number> --merge --match-head-commit <head>`. Where the project has server checks of its own, wait for them after each push, and go through what they found.
3. Update your `dev` with `git pull --no-rebase`, which also shows Overlord the merge (when it stops at a conflict, `work.py merge` settles the records), run `work.py cleanup`, tell the user in one line, and go on in the same turn: `resume` names the next module.

When another branch goes into `dev` before yours, begin again at 1.

When a check stays red, code is in conflict, the server wants a review by a person, or the branch holds work that belongs to no signed module, ask, let the module wait (`work.py wait --id M<n>`, with `--for outside` for the review), and go on with what does not build on it.

A merge on your computer alone does not count. On GitHub a module is in `dev` when its pull request is merged. Without a GitHub remote or a logged-in `gh`, Overlord cannot check it: let the user confirm the merge, and go on meanwhile.
