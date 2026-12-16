# Roadmap

Version: 0.0.0.0

<!--
Item ID = RELEASE.MILESTONE.MODULE.FEATURE.TASK. Only `work.py gate` ticks a box and writes evidence fields.
RELEASE is 0 until the user says that everything in the outline is done. MILESTONE counts the finished milestones.
Module:  ### [ ] 0.0.N M<N> <title> | depends: <ids or none>
Feature: - [ ] 0.0.N.F F <title>
Task:      - [ ] 0.0.N.F.K T <title> | test: <path>
Evaluation:  - [ ] 0.0.N.F.K E <title> | report: <path>   (a comparison ending in a decision the user approves; no test:)
Optional module field: platforms: win32, linux   (sys.platform names; the module needs a passing check from each)
Evidence fields (written by the gate): gate: <id> | gate-<platform>: <id> | red: <id> green: <id> | decided: <date> | signoff: <date>
After a handoff, new modules start with the first two numbers of Version, for example 0.1.N after Version: 0.1.0.0.
Modules under one `## Milestone <name>` heading are tested together and share its number.
-->

## Backlog
