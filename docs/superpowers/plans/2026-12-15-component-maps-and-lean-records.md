# Overlord v0.4 Component Maps and Lean Records Implementation Plan

**Goal:** Let an agent find code without searching for it, give the user a system view they can read, and remove the process limits a large project runs into.

**Why:** A review of Overlord v0.3 after 24 modules of Carbide Engine found the problems below. Measurements are from that project on 2026-12-15.

| # | Problem | Measured |
|---|---|---|
| 1 | Every checked file is its own command-line argument | 436 files, 19,896 characters; Windows stops at 32,767 |
| 2 | A check holds the workflow lock while it runs | `resume` fails after 9 s with "Resource deadlock avoided" |
| 3 | The design record keeps every finished release | 53 KB, 77% of it finished, listed as an input of every task |
| 4 | Each check repeats the hash of every file | 2.8 MB of logs, 65% of it hashes |
| 5 | Rules that nothing checks are skipped | One commit for 8 to 9 tasks in several modules; empty implementation log; signoffs while the user is away look like reviewed ones |
| 6 | The architecture graph is drawn by hand | 32 of 56 crate dependencies missing; over 40 arrows in one picture |

**Tech stack:** Python 3 stdlib, Markdown, Mermaid, plain HTML/CSS/JS in one generated file, TypeScript plugins. No new dependencies.

## Status (2026-12-15)

All tasks are implemented. `python -m unittest discover -s tests`: 146 tests pass on Windows (114 before).

Measured on a throwaway copy of Carbide Engine with 17 crates; the original was only read:

- Maps match `cargo metadata`: 58 dependencies, 23 arrows after leaving out implied ones. All pages together are about 50 KB.
- A check of 433 files takes 4 arguments. Its first record is 47 KB, the next ones under 0.5 KB.
- `compact` shortened the old logs from 3.2 MB to 1.9 MB. `gate --verify` found no problem before or after.
- `resume` answered in 0.7 s during a check, and shrank from 23 KB to 4.6 KB once a check named folders.

Not verified:

- The suite on Linux, and the plugins inside OpenCode. The plugins compile.
- The generated Mermaid with the real Mermaid library. A test holds the diagrams to a few known forms instead. The browser view was checked in Chrome, light, dark and narrow.

Change from the first idea: the module gate does not refuse an outdated map. Every gate rebuilds it, so it cannot be outdated.

## Global constraints

- Only this repository changes. Carbide gets the new version later, between modules.
- v0.3 projects keep working after a copy: old check records, old graphs and old commands stay valid.
- Evidence rules do not get weaker. A record that cannot be read counts as no evidence.
- Test first. The full suite passes before a task is done.

## Order

1 and 2 change `work.py` and come first. 3 builds on the record format of 2. 4 to 6 are independent. 7 to 9 are the maps. 10 and 11 finish.

## Task 1. Checks take folders and patterns

- [x] `--file crates` or `--file "samples/**/*.toml"` stands for every file below it. In a git repository that is what git tracks or would track; elsewhere a walk that skips hidden folders, `target`, `node_modules`, `__pycache__`, `dist` and `build`.
- [x] Evidence keeps the full file list, so gates still prove that each task test was in the check. It also records `inputs`, the arguments as given.
- [x] At a gate the folders are read again: a file added, removed or changed since the check makes it stale. The refusal names up to five of these files.
- [x] `resume` returns the short `inputs` as `files` of `latest_check` and `suggested_check`, so a repeat is as short as the original.
- [x] Checkpoints accept the same arguments.

## Task 2. Check records store only what changed

- [x] A record refers to an earlier record of the same log with `base`, and lists only `files` that differ and `dropped` ones. Without a useful earlier record it stays complete.
- [x] Reading puts the full list back together. A missing base makes the record unusable, never partly valid.
- [x] `work.py compact` rewrites existing logs the same way. It compares every record before and after, and leaves a log alone if one differs.

## Task 3. Reading works while a check runs

- [x] `resume`, `roadmap` and `gate --verify` no longer need the lock when a check holds it. The result has `running_check` (command, item, start) and tells the agent to wait.
- [x] Other actions wait 3 seconds, then say what is running instead of "Resource deadlock avoided". Same on Windows and Linux.
- [x] File replacement retries briefly on Windows, because an open reader blocks it there.

## Task 4. The design record covers one release

- [x] `next_release` moves `design-record.md` to `docs/releases/v<MASTER>/` with the other records and starts an empty one.
- [x] 2.x, 2.6 and Start the Next Release say: cover this release, link earlier records. 3.2 and 3.4 read the module brief and component page first, and the design record only for the interfaces they touch.

## Task 5. Rules that show when they are skipped

- [x] In a git repository a gate returns `commit` (the message to use) and `uncommitted` (items gated in the working copy but not in the last commit).
- [x] The implementation log is no longer an output of 3.4. Check logs and commits already hold it.
- [x] `gate --signoff --approved --delegated` is for a user who said to continue without them. It writes `review: pending`. `resume` lists `review_pending` until the user approves the module, which clears it.

## Task 6. Platform wording

- [x] A module with one platform no longer gets advice about switching machines.

## Task 7. `work.py map`: component pages from code

- [x] New `tooling/codemap.py` reads the Cargo workspace: crates, dependencies, the first `//!` line of each file, its main items, and which file uses which.
- [x] One page per crate in `overlord/docs/map/<component>.md`: purpose, path, layer, uses, used by, a diagram of its files, a table (file, does, items, uses) and its tests.
- [x] Pages hold no line numbers or sizes, so they change only when the structure does.
- [x] Diagrams leave out arrows that others already imply, and name files used by almost everything in a sentence.
- [x] Projects without a root `Cargo.toml` keep a handwritten graph. `map` says so and nothing else changes.

## Task 8. Readable overview

- [x] `tooling/graph.md` keeps handwritten parts (data flow, layers, planned and other parts) and gets a generated block between markers: crates grouped in layers, planned ones marked, and an index that links the pages. An old graph gets the block at its end.
- [x] `overlord/docs/map/index.html`, one file that opens in any browser offline: components by layer, search, and a click that highlights what a component uses and what uses it, with its files. Light and dark.

## Task 9. Maps stay current by themselves

- [x] Setup and every gate rebuild the map. A failure there is reported in `map` and never blocks the gate.
- [x] `map` lists files without a first-line description and crates without a layer.
- [x] `agent.md` and the Stage 2 and 3 steps: find code through overview, page, then file.

## Task 10. Plugins, documents, version

- [x] OpenCode plugin: `map`, `compact`, `delegated`, folders in `files`.
- [x] README, `agent.md`, template `graph.md`, upgrade note. Version v0.4.0.

## Task 11. Proof

- [x] Full suite on Windows; plugins compile.
- [x] Run against a throwaway copy of Carbide: maps match `cargo metadata`, compacted logs verify, and the HTML view is checked in a browser in light and dark.
