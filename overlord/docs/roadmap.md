# Roadmap

Version: 0.0.0.0

<!--
Work has names: milestones A to Z, then AA, AB; modules M1, M2; features M1.1; tasks M1.1.1. A name never changes and says nothing about the version.
Module:  ### [ ] M<N> <title> | depends: <names or none>
Feature: - [ ] M<N>.F F <title>
Task:      - [ ] M<N>.F.K T <title> | test: <path>
Evaluation:  - [ ] M<N>.F.K E <title> | report: <path>   (a comparison ending in a decision the user approves; no test:)
Optional feature field: look: empty, filled, dark, small window   (what the user sees; the check saves one picture of each, and the agent looks at them)
Module field, with a specification: covers: FR-1, NFR-2   (the requirements that it builds)
Optional module field: platforms: win32, linux   (sys.platform names; the module needs a passing check from each)
Modules tested together stand under one heading `## Milestone <letters> <title>`. The last milestone before a full release is `## Milestone Omega <title>`.
All milestones stand here from the first design on. One whose turn has not come has only its heading and below it one line: what one can do when it is finished.
N goes on over milestones. A defect in a module that is signed off becomes a feature of that module, titled `F Fix: <problem>`.

Only `work.py gate` ticks a box, writes evidence fields and changes Version, which is RELEASE.MILESTONE.MODULE.FEATURE and counts finished work.
A finished feature raises the last number, a signed-off module the third, the last module of a milestone the second, and Omega the first. The numbers after it go back to 0.
Evidence fields: gate: <id> | gate-<platform>: <id> | red: <id> green: <id> | decided: <date> | signoff: <date> | version: <version of the finished module>
Also written by tools: planned: <date> | counted: before (a reopened feature counts once) | was: <its number before v0.7.1>
-->

## Backlog
