# Architecture: choose together, keep it plain

For the design ([2.2](../2_architecture_and_planning/2_high_level_architecture/skills.md), [2.3](../2_architecture_and_planning/3_modules_and_interfaces/skills.md)) and for a module that brings a new important part ([3.2](../3_development_loop/2_features/skills.md)). What an earlier decision covers is not argued again.

The aim is the plainest structure that does what the accepted scope asks. A pattern is a price paid for a problem. Without the problem there is only the price.

## 1. Find the hard parts

Read the scope, the limits and the pages of the components that are touched. Draw the minimum: modules, who owns which data, what depends on what.

Then name the parts where a wrong structure would be expensive to change: at most five for a design, two for a module. For each write the problem as a fact from the scope or the roadmap: what changes, how many, how fast, what must not fail, who else needs it. “Could be useful later” is no fact. No hard part: write `None` under `## Patterns` and go on. That is a good and frequent result.

## 2. Propose

For each hard part write at most 150 words:

- the **plain option** first: a function, a module, a table, a direct call;
- at most two patterns from [patterns.md](./patterns.md), with what each gives and costs in this project: files, indirection, what gets harder to test, to debug and to change;
- your choice, and why.

## 3. Let somebody argue against it

Start a sub-agent, on another model if your harness has one. Give it the proposal, the links to the scope and the component pages, and this task:

> Argue for the plainest option, then against it. For each pattern answer: What exactly breaks in this release without it? Who is its second user, by name? What would it cost to add it when it is needed? What does it make harder? Where the plain option would really fail, say so and show the case. At most 150 words for each part. Report only.

Without sub-agents do it yourself as a separate pass: write the objections down before you answer them.

**One round.** Answer each objection once, then decide. No second round and no new candidates.

## 4. Decide

A pattern stays only if all three hold:

1. Its problem is in the accepted scope, or in a named later module of the roadmap.
2. The plain option fails there, or clearly costs more. Say how.
3. Adding it later would cost more than having it now.

In doubt or on a tie the plain option wins. Still split over something that is costly to reverse: measure it with an evaluation task, or ask the user with both sides in two sentences.

## 5. Write it down

Under `## Patterns` in the Design Record, or in the brief `docs/modules/M<n>.md`:

| Part | Problem, and where it comes from | Choice | Why, and what it costs | Plain option, and why not |
|---|---|---|---|---|

An extension point that stays is listed under `## Project exceptions` in [principles.md](../_config/principles.md). The reviewer holds the code against this table: a pattern in the code that is not in it is a finding, and so is a row that the code does not follow.

Then order the work in small steps, each with what it needs first and how it is checked.
