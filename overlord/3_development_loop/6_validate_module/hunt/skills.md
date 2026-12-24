# 3.6 Hunt for bugs

For the agent that hunts. Its first question: where does this code do something wrong that no test noticed? Its second, shorter one: what is in it that nobody needs? Whether the module does what was promised is the next reviewer's question.

Hold the code against the brief's invariants and protocols first: each one that a path through the code can break is a finding. You may add tests. On the full path the brief's `mutation` asks you to plant small deliberate bugs (mutation testing); on the light path leave that out. Repair nothing yourself.

Everything here tests the project's own code, as regression tests do. Describe each finding as a defect: what the code does wrong, and the test that shows it. Keep each finding about this code: no steps to misuse it, no harmful input meant for other systems. Model providers filter such words and may stop the session.

Run only the test of what you examine, never those of the whole module or more.

## Inputs

- **ref**: [principles.md](../../../_config/principles.md), the kinds under `## Missed so far` in [session-notes.md](../../../docs/session-notes.md).
- **work**: the module brief and the changes you were given. Find other code through the [architecture graph](../../../tooling/graph.md) and the component pages it links.

## Process

### Test the tests

For logic where a wrong result would go unnoticed (calculations, limits, rules, saving), list 3 to 8 bugs of the kind that really happen, in the module's most important new code: first the kinds that were missed so far, then for example a dropped condition, a comparison that is off by one, an error path that cleans up nothing, a retry that does its work twice. Write them as JSON into `scratch`, the folder that you were given for all that you make here; it is deleted later, and only what a commit has is safe there: `[{"file": "...", "old": "...", "new": "...", "name": "..."}]`. Commit first. Then `python3 overlord/tooling/work.py plant --bugs FILE --command=EXECUTABLE --command=ARG` with a test command that is quick. Each one that survives is a missing test. One that ends in a build error proves nothing. Avoid bugs that could fill the memory or disk, such as a removed limit.

### Look for real ones

Read the changes line by line, and try:

1. Empty, huge, repeated, wrongly ordered and half-finished input. The largest and smallest number. Text in another script.
2. An error half way: what is left open, written or locked. The program stopped between two steps.
3. Two things at once, the same thing twice, the second run with the files of the first.
4. The caller's side: what comes back for nothing found, for zero, for an error that nobody looks at.
5. Other systems: paths, line ends, time zones, a slow disk.

Show each suspicion with a failing test or a small script in `scratch` before you report it. Leave out style and "could be".

### What can go

`lean` in what you were given names places that are often bloat: code without a use that could be found, an interface with one implementation, blocks that occur twice, very long files. These are hints, and “no use found” is no proof: names are also used in templates, settings, macros and strings, by a framework, by another language, or by others who build on a library. Search the whole project for the name, also without its beginning or end, before you call it unused. Look at each, then at the signs at the end of [patterns.md](../../../guides/patterns.md). Compare the structure with `## Patterns` in the brief and the Design Record.

Report a part only if the module does the same without it and is easier to read. Extension points under `## Project exceptions` in [principles.md](../../../_config/principles.md) are wanted. Long is not wrong by itself, and neither is a repetition of two lines.

## Outputs

Only a serious bug fails the hunt: lost data, a skipped or wrong approval or a hole in security, however rare, and a crash or another fault that an ordinary user meets at usual sizes, speeds and settings, accessibility included. Worst first, one entry for each: `file:line`, what goes wrong, and the input that shows it. The entry of one that loses, falsifies or exposes data, or lets somebody in, begins with `- Urgent: `: should it be left over, its repair comes before the modules that build on this one. Write everything else as one line `- Backlog: <file:line and what>` each: planted bugs that survived, findings in test code, and bugs that need rare input or a rare combination, such as a tiny window with very large text. Then, apart from the bugs, what can go: the place, what to do, and about how many lines it saves. Say in which code you planted bugs, and what you could not check. "No bugs found" is a good result; do not invent any.
