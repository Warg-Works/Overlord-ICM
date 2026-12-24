# 2.6 Build the roadmap

## Inputs

- **work**: `docs/specification.md` (without one: [Scope and Acceptance](../../docs/scope-and-acceptance.md)), the [Design Record](../../docs/design-record.md), [roadmap](../../docs/roadmap.md).

## Process

With a specification, finish it first: section 16 from `standard` on, then `python3 overlord/tooling/work.py spec`, and let the [second reader](../../guides/specification.md#4-the-second-reader) read the whole document. `save_design` is refused while something is open.

When [2.5](../5_ui_and_ux/skills.md) drew new directions, open their pictures first, before the user chooses, all the way down, as one who did not draw them ([what makes a good one](../../guides/ui-ux.md#a-design-with-character)): Does the idea reach the end? Which part is only a heading with rows of text? What moves, and why? What is dull, or like every other page? Of a tool count in the smallest window how many of the main things are seen at once, such as rows of its list, and ask whether the main work is seen first and done quickly. When something is missing, write it into the design record and send them back, once: `python3 overlord/tooling/work.py design_step --step 2.5 --markdown-file PATH`, then [hand over](../../agent.md#handoff). What comes back counts. Then, or when nothing is missing, go on here: show both to the user, with what each wants, and let them choose, unless this section is on `auto`. Only when they take the other one does it go back to 2.5.

Plan setup first. Split the design into modules in dependency order. Write each module as `### [ ] M<N> <title> | depends: <names or none>`. Say which requirements each one builds: `| covers: FR-1, FR-4, NFR-2`. Every requirement of this release needs a module; a quality that concerns all of them belongs to each module that can break it. At `technical` say also which parts of section 7 it builds: `| parts: jobs, api`, or `none`. Group modules whose interactions are tested together under a heading `## Milestone A <title>`, then B, C and so on, and after Z come AA, AB. `N` goes on over milestones. The last one is `## Milestone Omega <title>`: the final checking of everything, when nothing else in the outline is left. Each milestone is a release ([Versions](../../agent.md#versions)): after its title write `| fixes` when it only repairs, and `| breaks: D-<n>` when it changes what users have, with that decision in the design and the user's yes to it.

Lay out all milestones now, up to Omega, so that the user sees the whole way and you see what later parts need from the first ones. Only what this release builds gets modules. A later milestone has its heading and one line about what one can do when it is finished; what is known of its modules already may stand in that line. The milestones in section 16 of the specification and in the roadmap are the same, and each row there begins with the letter. Features and tasks are added later in the loop ([3.2](../../3_development_loop/2_features/skills.md), [3.3](../../3_development_loop/3_tasks/skills.md)). Record the launch command and working directory.

A module that must pass on more than one system gets `| platforms: <names>`, using Python `sys.platform` names such as `win32` and `linux`. These names never change and say nothing about the version.

## Outputs

Use `save_design` to save the [Design Record](../../docs/design-record.md) of this release. From a shell, write it to a file and pass `--markdown-file <path>`. Link the specification, the [roadmap](../../docs/roadmap.md) and the visual review files when applicable. Ask for the approval ([Asking the user](../../agent.md#asking-the-user)). After `approve_design`, put the new components into `## Layers` of the [architecture graph](../../tooling/graph.md) as `name (planned)` and describe them under Planned and other parts. Next: [2.7](../7_set_up_project/skills.md).
