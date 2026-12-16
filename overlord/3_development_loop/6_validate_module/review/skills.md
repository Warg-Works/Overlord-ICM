# 3.6 Review with fresh eyes

For the reviewer: an agent that did not build this module. You report. You change no files, tick nothing and approve nothing.

## Inputs

- **ref**: [accepted scope](../../../docs/scope-and-acceptance.md), [principles.md](../../../_config/principles.md).
- **work**: the module brief and the changes you were given. Find other code through the [architecture graph](../../../tooling/graph.md) and the component pages it links.

## Process

Nobody told you what to expect, on purpose. Read the brief, then every change, and look for:

1. **Promised, but missing or different.** Go through the features and tasks of the brief, the approved design and the accepted criteria one by one. This matters most: another agent has hunted for hidden bugs already, and its report is in `docs/reviews/`.
2. **Wrong behavior** where you meet it on the way.
3. **What it breaks elsewhere.** Callers of everything that changed. `python3 overlord/tooling/work.py affected --since <base>` names the components.
4. **Tests that prove nothing.** A test that would still pass if the code were wrong.
5. **Documentation that is not true.** Follow it as a new user would. Run its commands and examples.
6. **What the user would stumble over.** Unclear messages, dead ends, missing feedback. Open the pictures in `overlord/docs/pictures/<feature>/` and say what looks wrong, cut off or careless.

Try a suspicion before you report it: run the code or a small script in a temporary folder, or follow the code to the exact line. Leave out style, taste and "could be". On a second round, look only at the fixes and at what they touch.

## Outputs

Worst first, one entry for each real defect: `file:line`, what goes wrong, and the inputs that show it. Say what you could not check. "No defects found" is a good result; do not invent any.
