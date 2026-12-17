# The specification: one document, three levels

`docs/specification.md` says what is built, why, and how it fits together. It belongs to the project and can be read without Overlord. The [standard document](../templates/specification.md) gives its sections. Their numbers never change, so “section 8” means the data in every project.

It follows what professionals use: the sections of arc42, the diagrams of the C4 model, requirements that can be verified as in ISO/IEC/IEEE 29148, and the goals, non-goals and rejected options of design docs.

## 1. The level

| Level | For | What it has |
|---|---|---|
| `prototype` | Finding something out. Nobody depends on it | Purpose, goals, requirements with their checks, platforms, the parts in short, the costly decisions, risks |
| `standard` | Software that people use | Also flows, diagrams, interfaces, data, security, operation, milestones, words |
| `technical` | Others build on it, or mistakes are expensive: an engine, a language, a protocol, money, safety | Also exact contracts, performance, required test results |

Recommend one and say why in a sentence. When in doubt recommend `standard`. The level can be raised at any time: `work.py spec --level technical` adds the new sections and says in the written ones what is missing. Nothing written is lost.

**One model writes the whole document.** The beginning carries everything else, so it does not go to a weaker model than the rest. A prototype needs a fast model (such as Claude Sonnet), `standard` a strong one (Claude Opus), `technical` the strongest (Claude Fable or its equal). When the user agrees, write it into the steps `1`, `2-arch` and `2.6` with `assign`. After raising the level, the new model first reads the old text critically and corrects it, before it adds to it.

**Short enough to be read.** Each statement has one home. A requirement names the rule that it checks and links to it; it does not say it again. Rules of a subject stand in section 5, or in a chapter when they are long (`docs/specification/<subject>.md`), and what others must meet exactly in section 12. The main document stays readable in one sitting, at most about 8,000 words.

Settle here what is expensive to change later: goals, requirements, interfaces, data, formats, security. How a module works inside is decided with that module. What nobody can know yet is an open question with a date, not a guess.

## 2. The interview

Take what the user said already, look at what is there, and write down what follows from it. Then ask, with the question tool, in rounds of three or four questions that belong together. With each question offer answers, the one you recommend first, and “you decide”. Stop when the open sections of this level can be written; a prototype takes one or two rounds, `standard` three to five, `technical` as many as there are decisions that only the user can make.

1. **Purpose:** who uses it, what they do today instead, what would make it a success, what it will not do.
2. **What it does:** the main tasks from beginning to end; what happens when something goes wrong; the first release and what can wait.
3. **Limits:** platforms, technology that is fixed, people and amounts (how many, how big, how often, how fast), licence, money, dates.
4. **Trust:** personal data, accounts, secrets, what must never be lost.
5. **Looks:** only whether there is an interface, and whether a logo, colors or a style guide exist. With an interface also: in which countries it is used, whether a government, a school or consumers use it, for [accessibility](accessibility.md#1-the-requirement).
6. **What worries the user:** the risk that they see, and what they would cut first.

Ask about facts and wishes, not about technology that you can judge better yourself; propose that and give the reason. What the user leaves to you stands in the document as your choice (section 11 or “Assumptions”), so that they see it at the approval. Never invent a number: propose one and write “(proposed)” behind it. At the approval list these numbers.

## 3. A document that the user brought

Make the standard document from it, at the level that the user chose. Their own file stays as it is.

1. Name everything that describes the project with `--file`: their document, and in a project that is being built also the design record and reports with decisions. Where two of them differ, the later decision counts. `work.py spec --level LEVEL --file THEIR_DOCUMENT` also writes `overlord/docs/specification-sources.md`: one row for each heading of their document. For a PDF or a Word file write the rows yourself.
2. Go through it from beginning to end. Put each statement where it belongs. Take exact wording over word for word: numbers, formats, rules, names, examples. Long exact parts (a grammar, a protocol, a table of test results) become files in `docs/specification/`, linked from their section. Make a sentence a requirement when the user would miss it and one can check it; give it an ID and a check. Not every rule becomes one: one requirement can stand for a whole table of rules. What a later release brings is written in full too, with its ID under 3.3, but shorter. IDs that exist already stay (`overlord/docs/functional-requirements.md`).
3. What exists in the code already is described as the code does it, above all formats and interfaces. A requirement that a released version meets gets `- Done: <version>`; many of these go into `docs/specification/finished.md`, in the same form. What the release in work has built gets that line from `next_release`.
4. Write in the last column of the list where each part is now (`3.1`, `8, 12`, or the name of a chapter), or `left out: ` with the reason.
5. Do not smooth over contradictions and gaps. Collect them and ask, as in the interview, only about what their document does not answer. Sections of this level that it has nothing for are written new. What the user cannot answer now becomes an open question in section 15, with your recommended answer as “Until then”.
6. `work.py spec` names rows without a place, and as `not_found_again` the statements of the old document that nothing in the new one resembles. Look at each: lost, said in other words, or left out on purpose? It also counts the words. Much more than before means that things stand twice.
7. A project with accepted requirements has them in the new document already, with their IDs. Their words and checks may become better; leaving one out or changing its meaning is for the user to decide.
8. In a project that is being built, add `| covers: ...` to each module. `resume` then shows the requirements of the module in work, and every requirement in scope needs a module, finished or not.

Then the standard document counts. Ask the user whether the old one may move to `docs/old/` with a line at its top that says so. Correct what still points to it: the README, `Reference documents` in info.md, the session notes.

## 4. The cold reading

From `standard` on somebody reads the document who did not write it: part 1 (sections 1 to 5, 15, 17) before “approve requirements”, all of it before “approve design”. Start a sub-agent, on another model if your harness has one, and give it only the document, the user's own document if there is one, and this task:

> You have to build this without being able to ask anybody. Report at most fifteen places, worst first, each with its section and what would go wrong: contradictions between two places; a requirement whose check two people would judge differently; something needed that is nowhere said, such as wrong input, nothing there yet, limits, an interruption, old data; a number without its source or measurement; a goal that no requirement serves, or a requirement that no goal needs; a part that no requirement needs; what a mistake would make expensive and is not decided. Nothing about style. Report only.

Correct what is right, answer the rest in a sentence, and record it: `work.py spec --outcome passed --markdown-file FINDINGS`. With `failed` it has to be read again. One reading and one look at the corrections are enough. Only the user can leave it out (`--outcome skipped --approved`).

## 5. While it is being built

Each module names what it builds: `| covers: FR-1, FR-4, NFR-2` in its heading in the roadmap. `resume` then shows these requirements with their checks, and the tests of the module prove the checks.

When the work shows that the document is wrong, do not work around it. Ask the user about a change of meaning, then change the document, add a row to section 18, and run `work.py spec`. When section 3 differs from what the user accepted, it says so (`requirements_changed`). Show the user the old words (from git) and the new ones; after their yes, `work.py spec --approved` accepts section 3 as it was shown. Until then, signoff, reviews, validation, handoff and the next release wait. The reviewer of a module compares the code with the sections that it touches: a difference is a defect in one of the two.

The next release goes on in the same document. `next_release` moves what is finished to `docs/specification/finished.md`, marked with `Done:`. New requirements get new IDs, and what comes from “Not in this release” is taken off that list.
