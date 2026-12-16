# Coding Principles

Load as **ref** in 3.2, 3.3, 3.4 and 3.6.

- Write the least code that meets the requirement. Reuse existing code, the standard library, then installed dependencies before writing new code.
- No speculative options, layers or "for later" code (YAGNI). Prefer the plainest working design (KISS). A pattern needs a problem that is there: [how to decide](../guides/architecture.md).
- One responsibility per class or module. At a module boundary offer a small public surface and hide the rest. An interface, trait or abstract class needs a second implementation that exists or is planned by name.
- Do not duplicate logic (DRY), but do not abstract until a second real use exists.
- Use classes where the stack is object-oriented and state plus behavior belong together. Use idiomatic functions where it is not. Do not wrap a small script in classes.
- Names say what things are. Comments say only why.
- An extension point named in the approved Design Record is a requirement, not speculation. Build the seam. Do not build what would plug into it later.
- In the 3.4 refactor step, check the new code against this list before gating.

## Project exceptions

The extension points this project approved, copied here at [2.3](../2_architecture_and_planning/3_modules_and_interfaces/skills.md) after `approve design`. Empty means none.
