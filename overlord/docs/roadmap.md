# Roadmap

Version: 0.0.0

<!--
Work has names: milestones A to Z, then AA, AB; modules M1, M2; features M1.1; tasks M1.1.1. A name never changes and says nothing about the version.
Module:  ### [ ] M<N> <title> | depends: <names or none>
Feature: - [ ] M<N>.F F <title>
Task:      - [ ] M<N>.F.K T <title> | test: <path>
Evaluation:  - [ ] M<N>.F.K E <title> | report: <path>   (a comparison ending in a decision the user approves; no test:)
Optional feature field: look: empty, filled, dark, small window   (what the user sees; the check saves one picture of each, and the agent looks at them)
Module field, with a specification: covers: FR-1, NFR-2   (the requirements that it builds)
Module field, at technical: parts: jobs, api   (the parts of section 7 that it builds; their proofs have to pass)
Optional field of a feature or task: issue: 12   (the reported issue on GitHub that it takes care of; it is answered and closed after the merge into dev)
Optional module field: platforms: win32, linux   (sys.platform names; the module needs a passing check from each)
Modules tested together stand under one heading `## Milestone <letters> <title>`. The last one, the final checking of everything, is `## Milestone Omega <title>`.
All milestones stand here from the first design on. One whose turn has not come has only its heading and below it one line: what one can do when it is finished.
N goes on over milestones. A defect in a module that is signed off becomes a feature of that module, titled `F Fix: <problem>`.

Versions follow Semantic Versioning (semver.org). Each milestone is a release, MAJOR.MINOR.PATCH, given at its handoff. It raises MINOR,
PATCH with `| fixes` after its title (it only repairs), MAJOR with `| breaks: D-<n>` (that decision changes what users have, and waits for their yes; below 1.0.0 MINOR).
Omega is 1.0.0. `| release: <version>` is a version that the user chose. Each signed-off module, and each fix after a signoff, is a pre-release
of the release that it goes into: 0.4.0-1, 0.4.0-2, then 0.4.0. Version is the latest of them, Released the last release. Versions from before v0.13 stay as they are.
Only `work.py` ticks a box, writes evidence fields and changes the versions.
Evidence fields: gate: <id> | gate-<platform>: <id> | red: <id> green: <id> | decided: <date> | signoff: <date> | version: <its pre-release>
Written by `work.py wait`: waits: <user, outside or a name> since <date>: <why> | answer: <the question and what the user said> | merged: <date>
| unseen: <date>: <what changed for people, with both pictures; the release waits until the user saw it>. Several are parted by “ // ”.
A repair in the Backlog that the user agreed to ends with (agreed): it is done when everything else waits.
Also written by tools: planned: <date> | was: <its number before v0.7.1>
-->

## Backlog
