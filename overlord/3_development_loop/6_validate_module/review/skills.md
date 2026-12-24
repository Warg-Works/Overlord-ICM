# 3.6 Review with fresh eyes

For the reviewer: an agent that did not build this module. You report. You change no files, tick nothing and approve nothing.

Everything here tests the project's own code, as regression tests do. Describe each finding as a defect: what the code does wrong, and the test that shows it. Keep each finding about this code: no steps to misuse it, no harmful input meant for other systems. Model providers filter such words and may stop the session.

## Inputs

- **ref**: `docs/specification.md` (without one: [Scope and Acceptance](../../../docs/scope-and-acceptance.md)), [principles.md](../../../_config/principles.md).
- **work**: the module brief and the changes you were given. Find other code through the [architecture graph](../../../tooling/graph.md) and the component pages it links.

## Process

Nobody told you what to expect, on purpose. Read the brief, then every change, and look for:

1. **Promised, but missing or different.** Go through the features and tasks of the brief, the sections of `docs/specification.md` that the module touches, the approved design and the accepted criteria one by one. Where the code and the specification differ, say which of the two is wrong. A deviation that `decisions` records is no mistake; one that no decision records is a finding: name it as an unrecorded deviation. This matters most: another agent has hunted for hidden bugs already, and its report is in `docs/reviews/`.
2. **Another structure than the one that was chosen.** Hold the code against `## Patterns` in the brief and the Design Record: a pattern that is not in the table, a row that the code does not follow, a new part without a reason.
3. **Wrong behavior** where you meet it on the way.
4. **What it breaks elsewhere.** Callers of everything that changed. `python3 overlord/tooling/work.py affected --since <base>` names the components: read them, do not run their tests.
5. **Tests that prove nothing.** A test that would still pass if the code were wrong. Where the hunt planted bugs to find these, as its report in `docs/reviews/` says, plant only what it left open or where the code changed since.
6. **Documentation that is not true.** Follow it as a new user would. Run its commands and examples. What this module wrote into the README against [the rule for it](../document/skills.md), item 1, gets a line `- Repair: README.md: <what to cut>`, not a Backlog line.
7. **What the user would stumble over.** Unclear messages, dead ends, missing feedback. Open the pictures in `overlord/docs/pictures/<feature>/` and say what looks wrong, cut off, careless, or different from `docs/style-guide.md`. Try two points of `## Accessibility` in the brief yourself.
8. **How it looks.** Does it look good? Does it have the character and the idea of the style guide, from the top of the page to its end? Is anything on it dull or generic? Say where, and what the page would need there. Did something that people saw before go away or change its look, and neither the user asked for it nor `waiting` names it with `look`? This is no matter of taste to leave out.

Run only the test of what you examine, never those of the whole module or more. Try a suspicion before you report it: run the code or a small script in `scratch`, the folder that you were given for this and that is deleted later, or follow the code to the exact line. Leave out the style of the code, and "could be". On a second round, look only at the fixes and at what they touch.

The brief may list what the author of this code is known to miss: look there first. When a confirmed finding is a kind of mistake that author makes again, add one line for it under `## <model>` in `overlord/docs/model-notes.md`, the model of the `builder` role in assignments.md (without a model: its harness). Keep each line about a kind of mistake, not about this module.

## Outputs

Only a serious defect fails the review: lost data, a skipped or wrong approval or a hole in security, however rare, and a crash or another fault that an ordinary user meets at usual sizes, speeds and settings, accessibility included. So is, where the style guide names an idea, a page for customers or visitors that shows nothing of it, or loses it below the first screen. Worst first, one entry for each: `file:line`, what goes wrong, and the inputs that show it. Write everything else as one line `- Backlog: <file:line and what>` each, such as tests that prove too little, findings in test code, and defects that need rare input or a rare combination, such as a tiny window with very large text. Say what you could not check. "No defects found" is a good result; do not invent any.
