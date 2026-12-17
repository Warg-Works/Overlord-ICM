# Stage 1: Intake

Find out what the user wants and write part 1 of the [specification](../guides/specification.md): what is built and why.

1. [1.1 Determine project status](./1_determine_project_status/skills.md)
2. [1.2 Project brief and level of the specification](./2_project_brief/skills.md)
3. [1.3 Interview, purpose and functional requirements](./3_functional_requirements/skills.md)
4. [1.4 Quality requirements, limits and risks](./4_nonfunctional_requirements/skills.md)
5. [1.5 Confirm requirements](./5_confirm_scope/skills.md)

A project from before v0.10 without a specification: ask whether the user wants one. Yes: `work.py spec --level=LEVEL`. It takes a draft over, and the interview goes on from there. No: send the requirements with the intake tool, which writes them into `overlord/docs/requirements-and-scope.md`, and go on at 1.5.

Established projects route through [Established Project Intake](./established/skills.md) from 1.1.

Exit: `approve requirements`. Then start [Stage 2](../2_architecture_and_planning/skills.md).
