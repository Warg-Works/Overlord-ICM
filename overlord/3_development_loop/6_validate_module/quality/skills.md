# 3.6 Quality check

You are doing the quality check of one module, or of a repair to it, before that work is finished. This is the project that the user works on with Overlord, and this check is a step of its workflow. The code and its tests are in this folder.

Answer two questions. First: where does the code behave wrongly, or differently from its design, in a way that no test covers yet? Second, shorter: what could be simpler? Whether the module does everything that was planned is the next reviewer's question.

Begin with the invariants and protocols in the module brief: each one that a path through the code does not keep is a finding. You may add tests. `mutation` in what you were given says whether to do the mutation testing below. Leave the repairs to the builder.

Write each finding as an ordinary defect report: what the code does, what it should do, and the test that shows the difference.

Run only the test of what you examine, never those of the whole module or more.

## Inputs

- **ref**: [principles.md](../../../_config/principles.md), the kinds under `## Missed so far` in [session-notes.md](../../../docs/session-notes.md).
- **work**: the module brief and the changes you were given. Find other code through the [architecture graph](../../../tooling/graph.md) and the component pages it links.

## Process

### Mutation testing

This shows whether the tests would notice a mistake. For logic where a wrong result would go unseen (calculations, limits, rules, saving), choose 3 to 8 small temporary changes to the module's most important new code, of the kind that happens in practice: first the kinds that were missed so far, then for example a left-out condition, a comparison that is off by one, an error path that tidies up nothing, a retry that does its work twice. Write them as JSON into `scratch`, the folder that you were given for everything you make here; it is deleted later, and only what a commit has is safe there: `[{"file": "...", "old": "...", "new": "...", "name": "..."}]`. Commit first. Then `python3 overlord/tooling/work.py mutate --changes FILE --command=EXECUTABLE --command=ARG` with a test command that is quick. It makes each change, runs the test and takes the change back. A change that no test notices means a missing test. One that ends in a build error proves nothing. Leave out changes that could fill the memory or disk, such as a removed limit.

### Edge cases

Read the changes line by line, and try:

1. Input that is empty, very large, repeated, in the wrong order or incomplete. The largest and smallest number. Text in another script.
2. An error half way: what stays open, written or locked. The program stopped between two steps.
3. Two runs at once, the same run twice, the second run with the files of the first.
4. The caller's side: what comes back for nothing found, for zero, for an error that nobody looks at.
5. Other systems: paths, line ends, time zones, a slow disk.

Confirm each finding with a failing test or a small script in `scratch` before you report it. Leave out style and "could be".

### Simplification

`lean` in what you were given names places that are often larger than needed: code without a use that could be found, an interface with one implementation, blocks that occur twice, very long files. These are hints, and “no use found” is no proof: names are also used in templates, settings, macros and strings, by a framework, by another language, or by others who build on a library. Search the whole project for the name, also without its beginning or end, before you call it unused. Look at each, then at the signs at the end of [patterns.md](../../../guides/patterns.md). Compare the structure with `## Patterns` in the brief and the Design Record.

Report a part only if the module does the same without it and is easier to read. Extension points under `## Project exceptions` in [principles.md](../../../_config/principles.md) are wanted. Long is not wrong by itself, and neither is a repetition of two lines.

## Outputs

Only a serious defect fails the check: lost data, a skipped or wrong approval, or access for somebody who may not have it, however rare, and a crash or another fault that an ordinary user meets at usual sizes, speeds and settings, accessibility included. Worst first, one entry for each: `file:line`, what goes wrong, and the input that shows it. The entry of one that loses or falsifies data, or gives such access, begins with `- Urgent: `: should it be left over, its repair comes before the modules that it touches. When you were given `later`, it says how the entry names them. Write everything else as one line `- Backlog: <file:line and what>` each: temporary changes that no test noticed, findings in test code, and defects that need rare input or a rare combination, such as a tiny window with very large text. Then what could be simpler: the place, what to do, and about how many lines it saves. Say where you made temporary changes, and what you could not check. "No defects found" is a good result; do not invent any.
