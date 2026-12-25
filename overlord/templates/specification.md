# <name>: Specification

Level: <level>

<!-- overlord:standard-document -->
<!-- overlord:form 3 -->

<!-- Every project has the same numbers. A section that this level does not need is left out, and its number stays free.
The notes in these marks say what belongs there. They disappear once the section is written. The two lines above stay: by them Overlord knows its document. -->

## 1. Purpose and users
<!-- level: prototype; part: what -->
<!-- prototype: What it is, in two sentences that a stranger understands. Who uses it and what they do today instead. Why it is worth building. -->
<!-- standard: Each kind of user with their main task, how often they do it and what they know already. -->

## 2. Goals and limits
<!-- level: prototype; part: what -->
<!-- prototype: "### Goals": at most five, each so that one can see whether it was reached. Their order says what counts more when two collide. Ask the user for it, or take it from the kind of product: a site that has to win people puts how it looks and feels near the top, a tool for daily work clarity and speed, a store of data its safety. Looks are not last by themselves. "### Non-goals": what one could expect and will not get, with the reason. For a prototype also "### The question": what it has to find out, what answer would end the project, and whether the code is thrown away afterwards. -->
<!-- standard: The goals as a table “Goal | Today | Target | Measured”: the value of today, the target, and how and when it is measured. What nobody knows is “unknown”, never invented. "### Tenets": three to seven tie-breakers for when two goals collide, in the order of the goals, each "A over B" where B is a reasonable choice too, such as "- Safety over speed". Every step brief carries them. -->

## 3. Requirements
<!-- level: prototype; part: what -->
<!-- prototype: One sentence each, about what can be observed from outside. Never how it is built. A rule that stands in section 5 or a chapter is linked, not repeated. "Check" names an input or a situation and the result that has to follow, so that two people would come to the same verdict. "From" says whose idea it was: "user" for what they said or brought, "proposed" for what you added. How a page is arranged or decorated is no requirement unless the user said so. Quality requirements need a number, and where and how it is measured. -->
<!-- standard: Also what happens with wrong input, with nothing there yet, at the limits and after an interruption. -->
<!-- technical: Must, should and may, used strictly. Every limit, default and order is stated. -->

### 3.1 Functional requirements

### 3.2 Quality requirements

### 3.3 Not in this release

None.

## 4. Platforms and constraints
<!-- level: prototype; part: what -->
<!-- prototype: Where it runs, what is fixed from the start (language, tools, licence, budget, date) and by whom. -->
<!-- standard: Versions of systems and devices that are supported and tested. Laws, licences and other systems that it has to fit. -->
<!-- technical: Reference machine and lowest machine. What is promised to old files and callers. -->

## 5. Main flows and rules
<!-- level: standard; part: what -->
<!-- standard: For each main task: where it begins, the steps, the result, what can go wrong and how the user gets on from there. Name the requirements, such as FR-3. Use a small diagram (mermaid sequenceDiagram) where several parts or people take turns. Below, the rules of each subject (prices, travel, health), which hold in every flow. Long subjects get a chapter of their own, docs/specification/<subject>.md, linked from here. Then a table of what can break, “What breaks | What the user sees | Who tries again | How often | When it stops”, such as a lost network or a full disk. Last "### Invariants and protocols", in plain words: the rules that must always hold, such as "a seat is sold at most once", and the steps of each protocol, such as sync, locking, retries and handoffs. Tests, quality checks and reviews hold the code against them. -->
<!-- technical: A table of every state against every event for everything that changes its state, such as an order, a download or a connection. No empty cell. -->

## 6. System overview
<!-- level: prototype; part: how -->
<!-- prototype: The parts and the technology of each, in one short table or diagram. -->
<!-- standard: Two mermaid diagrams. First the system as one box, with its users and the other systems around it. Then the parts that run by themselves (app, server, database, worker) and what goes between them. Below, the one or two rules that hold the structure together. -->

## 7. Parts and interfaces
<!-- level: standard; part: how -->
<!-- standard: A table “Part | Its one job | Owns | Uses | Offers”. Then a record for each interface between parts, "### Interface: <name>", with the lines Offered by, Used by, Input and Result (each with an example), Errors, Time limit, Repeated or late (what a request does that comes twice or too late) and Older versions (what still works with them). What does not apply says why (example: guides/specification.md, 6). Plain options first; a pattern needs a problem that is there. -->
<!-- technical: Which part may use which, where threads and processes meet, who owns what at each moment, and what is meant to be replaceable. The detail of a part goes into its chapter, docs/specification/<subject>.md, linked from its row: short at first, in full when the first module that touches it is planned. -->

## 8. Data
<!-- level: standard; part: how -->
<!-- standard: What is stored, where, for how long, and which part writes it. The main records with their fields and links (mermaid erDiagram or a table). What identifies each one. What happens to old data when the form changes. -->
<!-- technical: Sizes and growth, what is kept together in one transaction, indexes, backup and restore. -->

## 9. Security and privacy
<!-- level: standard; part: how -->
<!-- standard: What is worth protecting and from whom. Who may do what. Where secrets are kept. Which personal data there is, why, and how it is deleted. Where input comes from outside and where it is checked. "Nothing to protect" needs a reason. -->
<!-- technical: A table: threat, where it enters, what stops it, how that is tested. -->

## 10. Operation
<!-- level: standard; part: how -->
<!-- standard: How it is built, installed, updated and removed. Settings and their defaults. What is logged and how a problem is found. What happens after a crash, without a network and with a full disk. -->
<!-- technical: How a release is undone, what is watched, and what may be lost at most. -->

## 11. Decisions
<!-- level: prototype; part: how -->
<!-- prototype: Only what would be costly to change later, at least the choice of technology: what was chosen, why, the best option that was rejected and why, and whether the user said it or you proposed it. -->
<!-- standard: Each in a file of its own, docs/specification/decisions/D-1.md, with "# D-1 <title>" and: Problem. Choice. Rejected, and why. Cost. Look at it again when (guides/specification.md, 5). work.py lists them here. Sources and further reading below. -->

## 12. Exact contracts
<!-- level: technical; part: how -->
<!-- technical: Whatever others build on or files depend on, each with a record as in section 7, which then links here, and so exact that two teams could build the two sides apart: file formats with an example, network messages, public functions, command line, grammar, units, number formats, rounding, error codes, limits. Long ones go into docs/specification/<name>.md and are linked here. -->

## 13. Performance and capacity
<!-- level: technical; part: how -->
<!-- technical: A table: situation, machine and settings, target, how it is measured, what counts and what does not. Then how the time and the memory are shared between the parts. Figures that nobody measured yet are called goals. -->

## 14. Verification
<!-- level: technical; part: how -->
<!-- technical: Which kinds of tests there are and what each has to prove. Then a table of required results: ID, requirement, input or situation, required result. Every requirement of this release is in it, also with wrong input and at its limits. Last a table “Part | Proof | Command, or why none” with an answer for each part of section 7 (guides/specification.md, 1). -->

## 15. Risks and open questions
<!-- level: prototype; part: what -->
<!-- prototype: "### Risks": what could make it fail, how likely, what is done about it, and how one notices early. "### Assumptions": what is taken for granted, and what happens if it is wrong. "### Open questions": each as "- **Q-1**: question. Until then: what is assumed. Decide by: <module or date>". Write None where there is nothing. -->

## 16. Milestones
<!-- level: standard; part: how -->
<!-- standard: A table: milestone, what one can do with it afterwards, what it builds on, the check that ends it. All of them, from A to Omega, until everything in this document is done, also when the first release builds only one. Begin each row with its letter and title. The riskiest part comes as early as possible. The modules themselves are in the roadmap. -->

## 17. Words
<!-- level: standard; part: what -->
<!-- standard: Each word that has a special meaning here, in one sentence. One word for one thing, the same in the document, the interface and the code. -->

## 18. History
<!-- level: prototype; part: what -->
<!-- prototype: A table: date, what changed, why. First row: the first version. After the approval every change of meaning gets a row. -->
