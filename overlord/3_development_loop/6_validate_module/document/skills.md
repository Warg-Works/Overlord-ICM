# 3.6 Write the documentation

## Inputs

- **ref**: [principles.md](../../../_config/principles.md).
- **work**: the module brief `docs/modules/M<n>.md`, its changes (`review --id=<module>` names them), the project's own `README.md` and documentation.

## Process

Write for somebody who never saw this conversation: first the people who use the program, then those who go on building it. Only what this module adds or changes:

1. **README**, for whoever uses the program: what it is in a sentence or two, install, start, and what they cannot guess but would get stuck on or lose something by. Then building from source, links and license, briefly.
   - Leave out what the program shows by itself, what any user of the system knows, how it works inside, reasons and history. Cut every sentence that nobody would miss; use commands and tables instead of prose.
   - Change it only when a user has to know something new. Most modules change nothing here.
   - Changelog and release notes: one line for each change that a user notices.
   - An old, long README: do not rewrite it unasked. Propose it once, let the user decide, and keep the answer in the session notes.
2. **How to use it**: one page or section for each new thing a user can do, with an example that starts from nothing and shows the result. Name errors a user will meet and what helps.
3. **Interfaces**: each public function, command, file format or setting that others build on: what goes in, what comes out, what fails. Where the language has documentation in the source, write it there before the module is tested.
4. **Decisions** that will look odd later, with their reason.
5. **What is wrong now**: search the existing pages for the names this module changed or removed, and correct or delete what is no longer true.

Run every command and example that you write down. Use plain words and short sentences. Leave out plans, praise and what the code says by itself. Overlord's own files under `overlord/` are no documentation of the project.

## Outputs

`python3 overlord/tooling/work.py document --id=<module> --file=README.md --file=docs/PAGE.md` with each page that you wrote or checked. When the module changes nothing that anybody has to know: `--outcome=skipped --markdown="why"`. Next: run everything ([3.6](../skills.md)).
