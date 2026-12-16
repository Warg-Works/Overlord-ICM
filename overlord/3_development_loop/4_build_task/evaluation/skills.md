# 3.4 Build task: compare and decide

Read this instead of the test and code halves of [3.4 Build task](../skills.md) when a task has `report:`.

## Process

1. Run every candidate on the same workload with a script or benchmark kept in the project.
2. Write the report at the task's `report:` path with these headings:
   - **Candidates**: each with its licence, what has to hold for it to be correct (sorted input, no negative costs), and what it would cost to replace it later.
   - **Workload**: at least three sizes, each about ten times the one before, up to what the finished project will meet. Use the order of input that occurs in real use, such as nearly sorted. Say how many runs.
   - **Measurements**: how each grows from size to size, and the slowest run besides the typical one. An average hides a stutter.
   - **Decision**: one line, and why.
   - **Revisit when**: what would change it.
3. Check with `<item>` = the task ID, the comparison command, and `files` = the report + the comparison sources. It must pass.
4. Give the user the decision in one line with a link to the report and ask for the approval ([Asking the user](../../../agent.md#asking-the-user)). Only after it, gate with approval: `overlord_work` with `action:"gate"`, `id:"<item>"`, `approved:true`, or `python3 overlord/tooling/work.py gate --id=<item> --approved`.

When the choice does not depend on size, such as a file format that people edit, say so under Workload instead.
