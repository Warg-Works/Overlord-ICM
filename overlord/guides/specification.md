# The specification: one document, three levels

`docs/specification.md` says what is built, why, and how it fits together. It belongs to the project and can be read without Overlord. The [standard document](../templates/specification.md) gives its sections. Their numbers never change, so “section 8” means the data in every project.

Part 1 of it says what is built and why: sections 1 to 5, 15, 17 and 18. Part 2 says how: 6 to 14 and 16.

## 1. The level

| Level | For | What it has |
|---|---|---|
| `prototype` | Finding something out. Nobody depends on it | Purpose, goals, requirements with their checks, platforms, the parts in short, the costly decisions, risks |
| `standard` | Software that people use | Also flows, diagrams, interfaces, data, security, operation, milestones, words |
| `technical` | Others build on it, or mistakes are expensive: an engine, a language, a protocol, money, safety | Also exact contracts, performance, required test results |

Recommend one and say why in a sentence. When in doubt recommend `standard`. The level can be raised at any time: `work.py spec --level technical` adds the new sections and says in the written ones what is missing. Nothing written is lost. What a newer Overlord asks for holds in an older specification once its level is raised or the next release begins, not before.

**One model writes the whole document.** Everything later depends on the first part, so it does not go to a weaker model than the rest. A prototype needs a fast model (such as Claude Sonnet), `standard` a strong one (Claude Opus), `technical` the strongest (Claude Fable or its equal). After raising the level, the new model first reads the old text critically and corrects it, before it adds to it.

**Short enough to be read.** Each statement has one home. A requirement names the rule that it checks and links to it; it does not say it again. Rules of a subject stand in section 5, or in a chapter when they are long (`docs/specification/<subject>.md`), and what others must meet exactly in section 12. The main document stays readable in one sitting, at most about 8,000 words.

At `technical` the limit is checked, and the main document stays high-level: goals, requirements, how the parts connect, and what concerns the whole system. Each part or subject has a chapter, a module never: it ends, and the part lives on. A chapter stays short until the first module that touches it is planned, and each module updates the chapters of its parts. What `work.py spec` names as `said_twice` keeps one home, and the other place links to it.

**Proofs, at `technical`.** Section 14 gives each part of section 7 its proof with one command in backticks, or `none` with the reason. Unless the user says otherwise you choose, by the worst that happens when the part is wrong:

- Several things at once (jobs, locks, protocols): TLA+ or PlusCal with TLC, in `docs/specification/models/`, before the part is built.
- A critical pure function in Rust: Kani.
- Another critical calculation: property-based tests (Hypothesis, fast-check).
- Rules that must be right in themselves, such as a type system: Lean 4 (`lake build --wfail`), rarely, mostly on request. Dafny hardly ever: the code would have to be written in it.
- Everything else: `none`, and normal tests.

A module names its parts in its heading (`| parts: jobs, api`), and its gate waits for their proofs.

Settle here what is expensive to change later: goals, requirements, interfaces, data, formats, security. How a module works inside is decided with that module. What nobody can know yet is an open question with a date, not a guess.

## 2. The interview

Take what the user said already, look at what is there, and write down what follows from it. Then ask, with the question tool, in rounds of three or four questions that belong together. With each question offer answers, the one you recommend first, and “you decide”. Stop when the open sections of this level can be written; a prototype takes one or two rounds, `standard` three to five, `technical` as many as there are decisions that only the user can make.

1. **Purpose:** who uses it, what they do today instead, what would make it a success, what it will not do.
2. **What it does:** the main tasks from beginning to end; what happens when something goes wrong; the first release and what can wait.
3. **Limits:** platforms, technology that is fixed, people and amounts (how many, how big, how often, how fast), licence, money, dates.
4. **Trust:** personal data, accounts, secrets, what must never be lost.
5. **Looks:** whether there is an interface, how it should feel, how much its look counts beside the other goals, and whether a logo, colors or a style guide exist. The look itself is decided in 2.5. With an interface also the questions in [accessibility](accessibility.md#1-the-requirement).
6. **What worries the user:** the risk that they see, and what they would cut first.

Ask about facts and wishes, not about technology that you can judge better yourself; propose that and give the reason. What the user leaves to you stands in the document as your choice (section 11 or “Assumptions”), so that they see it at the approval. Never invent a number: propose one and write “(proposed)” behind it. At the approval list these numbers.

**Whose idea it was.** Each requirement has a line `- From: user` for what they said or brought, or `- From: proposed` for what you added; decisions say it too. Write down what they said, not more: from “visitors can see our products” does not follow “the first page shows every product”. A proposal never overrules something that the user has or said, and is never a reason to take it away: change the proposal. At the approval name the proposals.

## 3. A document that the user brought

Make the standard document from it, at the level that the user chose. Their own file stays as it is.

1. Name everything that describes the project with `--file`: their document, and in a project that is being built also the design record and reports with decisions. Where two of them differ, the later decision counts. `work.py spec --level LEVEL --file THEIR_DOCUMENT` also writes `overlord/docs/specification-sources.md`: one row for each heading of their document. For a PDF or a Word file write the rows yourself.
2. Go through it from beginning to end. Put each statement where it belongs. Take exact wording over word for word: numbers, formats, rules, names, examples. Long exact parts (a grammar, a protocol, a table of test results) become files in `docs/specification/`, linked from their section. Make a sentence a requirement when the user would miss it and one can check it; give it an ID and a check. Not every rule becomes one: one requirement can stand for a whole table of rules. What a later release brings is written in full too, with its ID under 3.3, but shorter. IDs that exist already stay (`overlord/docs/functional-requirements.md`).
3. What exists in the code already is described as the code does it, above all formats and interfaces. Where the code and an old document differ, ask which is right. A requirement that a released version meets gets `- Done: <version>`, or `- Done: before` when there are no versions; many of these go into `docs/specification/finished.md`, in the same form. What the release in work has built gets that line from `next_release`.
4. Write in the last column of the list where each part is now (`3.1`, `8, 12`, or the file of a chapter, such as `prices.md`), or `left out: ` with the reason.
5. Do not hide contradictions and gaps. Collect them and ask, as in the interview, only about what their document does not answer. Sections of this level that it has nothing for are written new. What the user cannot answer now becomes an open question in section 15, with your recommended answer as “Until then”.
6. `work.py spec` names rows without a place, and as `not_found_again` the statements of the old document that nothing in the new one resembles. Look at each: lost, said in other words, or left out on purpose? It also counts the words. Much more than before means that things stand twice.
7. A project with accepted requirements has them in the new document already, with their IDs. Their words and checks may become better; leaving one out or changing its meaning is for the user to decide.
8. In a project that is being built, add `| covers: ...` to each module, also to finished ones ([2.6](../2_architecture_and_planning/6_roadmap/skills.md)).

Then the standard document counts. Ask the user whether the old one may move to `docs/old/` with a line at its top that says so. Correct what still points to it: the README, `Reference documents` in info.md, the session notes.

## 4. The second reader

From `standard` on a second agent, who did not write the document, reads it: part 1 before “approve requirements”, all of it before “approve design”. Start a sub-agent, on another model if your harness has one, and give it only the document, the user's own document if there is one, and this task:

> You have to build this without being able to ask anybody. Report at most fifteen places, worst first, each with its section and what would go wrong: contradictions between two places; a requirement whose check two people would judge differently; something needed that is nowhere said, such as wrong input, nothing there yet, limits, an interruption, old data; a number without its source or measurement; a goal that no requirement serves, or a requirement that no goal needs; a part that no requirement needs; a part without a proof for a weak reason (section 14); what a mistake would make expensive and is not decided. Nothing about style. Report only.

Correct what is right, answer the rest in a sentence, and record it: `work.py spec --outcome passed --markdown-file FINDINGS`. With `failed` it has to be read again. One reading and one look at the corrections are enough. Only the user can leave it out (`--outcome skipped --approved --markdown WHY`).

## 5. While it is being built

When the work shows that the document is wrong, do not work around it. Ask the user about a change of meaning, then change the document, add a row to section 18, and run `work.py spec`. When section 3 differs from what the user accepted, it says so (`requirements_changed`). Show the user the old words (from git) and the new ones; after their yes, `work.py spec --approved` accepts section 3 as it was shown. In stage 4 or 5 the work then goes back to what has to be built and checked. Until then, signoff, reviews, validation, handoff and the next release wait.

**A module that leaves the design** gets a decision, written by the planner, with the next free ID, in a file of its own: `docs/specification/decisions/D-21.md`. `work.py` keeps the list in section 11.

```
# D-21 Notes live in one file
Module: M5. Replaces D-7. Ask the user: yes, their files get another format.
- Problem: ...
- Choice: ...
- From: user, or proposed
- Rejected, and why: ...
- Cost: ...
- Look at it again when: ...
```

A prototype has them in section 11 as `### D-21 <title>`. Such entries count in every document; `work.py spec --decisions-to-files` moves them, when the user wants it. Without a specification they stand under `## Decisions` in the design record.

The old entry stays and gets the line `Replaced by D-21.` Then correct the sections that it changes, and add a row that names D-21 to section 18.

- `Ask the user: no`: how it works inside, and easy to change later, such as another helper, file layout or library behind the same interface. The work goes on, and the user reads it in the summary of the module.
- `Ask the user: yes`: it changes what the user gets (a feature, its look, a limit, a format, a price, privacy), or is costly to undo (stored data, a public interface, the main technology). Whether it waits follows the approval of the section that wrote it in [assignments.md](../_config/assignments.md): 3-plan for a module's, 2.6 for the design's. `user`: it waits for their yes like a changed section 3; `work.py spec` shows it, `work.py spec --approved` records their yes in the entry. `risky`: only an entry about stored data, security, the network, money, deleting or a public interface waits. `auto`: the next command marks it approved by the agent and lists it among the choices made on auto.

In doubt it is yes. An entry that does not say it counts as yes.

The next release goes on in the same document. `next_release` moves what is finished to `docs/specification/finished.md`, marked with `Done:`. New requirements get new IDs. When one changes a finished requirement, move its row back into section 3 with its ID, without the `Done:` line. Take what comes from “Not in this release” off that list.

## 6. An example

One thread from goal to test, from an invented project that lends tools. Take the form, never the words.

````markdown
## 2. Goals and limits

| Goal | Today | Target | Measured |
|---|---|---|---|
| Tools come back on time | unknown, nobody counts | 9 of 10 (proposed) | Share of loans returned by their date, from the loan list, 3 months after the start |

## 3. Requirements

- **FR-4**: A member can extend a loan once, unless somebody waits for the tool.
  - Check: Anna extends drill 12, due on 3 May: it is due on 10 May. Ben waits for saw 7: extending it is refused, and it stays due on 3 May.

## 5. Main flows and rules

A member opens “My loans”, presses “Extend” and reads the new date, or why there is none (FR-4).

| What breaks | What the user sees | Who tries again | How often | When it stops |
|---|---|---|---|---|
| No network | “Not extended yet” at the loan | the app | every 10 s | after 2 minutes: “Not extended”, with a button |
| The loan list is locked | nothing | the server | 3 times, 100 ms apart | then error `busy` |

## 7. Parts and interfaces

### Interface: extend a loan

- Offered by: server
- Used by: app
- Input: loan and a key that the app makes once for each press: `{"loan": 31, "key": "b7f2"}`
- Result: the new date: `{"due": "2027-05-10"}`
- Errors: `waiting` (somebody waits), `twice` (extended before), `closed` (the tool is back), `busy`
- Time limit: 5 s, then the app counts it as no network
- Repeated or late: the same key gets the first answer again and extends nothing
- Older versions: an app without `key` is served until version 2.0

## 14. Verification

| ID | Requirement | Situation | Required result |
|---|---|---|---|
| T-9 | FR-4 | The same request twice, 1 s apart | Both answers say 10 May; the loan was extended once |

The test names its requirement:

```python
def test_extending_twice_with_one_key_extends_once(self):  # @spec FR-4
    first, second = (self.extend(loan=31, key="b7f2") for _ in range(2))
    self.assertEqual((first, second), ({"due": "2027-05-10"},) * 2)
    self.assertEqual(self.loan(31).extended, 1)
```
````
