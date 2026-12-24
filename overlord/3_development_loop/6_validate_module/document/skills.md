# 3.6 Write the documentation

## Inputs

- **ref**: [principles.md](../../../_config/principles.md).
- **work**: the module brief `docs/modules/M<n>.md`, its changes (`review --id=<module>` names them), the project's own `README.md` and documentation.

## Process

Write for somebody who never saw this conversation: first the people who use the program, then those who go on building it. Only what this module adds or changes:

1. **README**, for a person who meets the project for the first time, in about 300 words and in this order: what it is and what one can do with it; what one needs to run it; how to install and start it, setup before what needs it; one example that works; links to the docs, license. Ask of each sentence: would somebody who wants to use this miss it? If not, cut it.
   - Never in it: the developer's own computer (“developed on macOS 26”), measured times (“builds in 40 s”), how the project is checked or planned (modules, pull requests, Overlord's commands), internal demonstrations, known faults that are being repaired, every option and exit code, what anybody can infer. What contributors need goes into `CONTRIBUTING.md`, reference into `docs/`.
   - Most modules do not touch it. When what a new user has to know has changed, replace the old text; add no section.
   - An old, long README: do not rewrite it unasked. Propose it once, let the user decide, and keep the answer in the session notes.
   - Changelog and release notes: one line for each change that a user notices.
2. **How to use it**: one page or section for each new thing a user can do, with an example that starts from nothing and shows the result. Name errors a user will meet and what helps.
3. **Interfaces**: each public function, command, file format or setting that others build on: what goes in, what comes out, what fails. Where the language has documentation in the source, write it there before the module is tested.
4. **Decisions** that will look odd later, with their reason.
5. **What is wrong now**: search the existing pages for the names this module changed or removed, and correct or delete what is no longer true. At `technical` the chapters of its parts in `docs/specification/` belong to these.

Run every command and example that you write down. Use plain words and short sentences. Leave out plans, praise and what the code says by itself. Overlord's own files under `overlord/` are no documentation of the project.

## Outputs

`python3 overlord/tooling/work.py document --id=<module> --file=README.md --file=docs/PAGE.md` with each page that you wrote or checked. When the module changes nothing that anybody has to know: `--outcome=skipped --markdown="why"`. Next: [run the tests](../skills.md#run-the-tests).
