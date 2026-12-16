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

Settle here what is expensive to change later: goals, requirements, interfaces, data, formats, security. How a module works inside is decided with that module. What nobody can know yet is an open question with a date, not a guess.

## 2. The interview

Take what the user said already, look at what is there, and write down what follows from it. Then ask, with the question tool, in rounds of three or four questions that belong together. With each question offer answers, the one you recommend first, and “you decide”. Stop when the open sections of this level can be written; a prototype takes one or two rounds, `standard` three to five, `technical` as many as there are decisions that only the user can make.

1. **Purpose:** who uses it, what they do today instead, what would make it a success, what it will not do.
2. **What it does:** the main tasks from beginning to end; what happens when something goes wrong; the first release and what can wait.
3. **Limits:** platforms, technology that is fixed, people and amounts (how many, how big, how often, how fast), licence, money, dates.
4. **Trust:** personal data, accounts, secrets, what must never be lost.
5. **Looks:** only whether there is an interface, and whether a logo, colors or a style guide exist.
6. **What worries the user:** the risk that they see, and what they would cut first.

Ask about facts and wishes, not about technology that you can judge better yourself; propose that and give the reason. What the user leaves to you stands in the document as your choice (section 11 or “Assumptions”), so that they see it at the approval. Never invent a number: propose one and say that it is a proposal.

## 3. A document that the user brought

Make the standard document from it, at the level that the user chose. Their own file stays as it is.

1. `work.py spec --level LEVEL --file THEIR_DOCUMENT` also writes `overlord/docs/specification-sources.md`: one row for each heading of their document. For a PDF or a Word file write the rows yourself.
2. Go through it from beginning to end. Put each statement where it belongs. Take exact wording over word for word: numbers, formats, rules, names, examples. Long exact parts (a grammar, a protocol, a table of test results) become files in `docs/specification/`, linked from their section. Make a sentence a requirement when one can check it, give it an ID and a check. IDs that exist already stay (`overlord/docs/functional-requirements.md`).
3. Write in the last column of the list where each part is now, or `left out: ` with the reason.
4. Do not smooth over contradictions and gaps. Collect them and ask, as in the interview, only about what their document does not answer. Sections of this level that it has nothing for are written new.
5. `work.py spec` names rows without a place, and as `not_found_again` the numbers and names that the new document does not have. Look at each: lost, or left out on purpose?

Then the standard document counts, and the old one is only its source. Say so to the user.

## 4. The cold reading

From `standard` on somebody reads the document who did not write it: part 1 (sections 1 to 5, 15, 17) before “approve requirements”, all of it before “approve design”. Start a sub-agent, on another model if your harness has one, and give it only the document, the user's own document if there is one, and this task:

> You have to build this without being able to ask anybody. Report at most fifteen places, worst first, each with its section and what would go wrong: contradictions between two places; a requirement whose check two people would judge differently; something needed that is nowhere said, such as wrong input, nothing there yet, limits, an interruption, old data; a number without its source or measurement; a goal that no requirement serves, or a requirement that no goal needs; a part that no requirement needs; what a mistake would make expensive and is not decided. Nothing about style. Report only.

Correct what is right, answer the rest in a sentence, and record it: `work.py spec --outcome passed --markdown-file FINDINGS`. With `failed` it has to be read again. One reading and one look at the corrections are enough. Only the user can leave it out (`--outcome skipped --approved`).

## 5. While it is being built

Each module names what it builds: `| covers: FR-1, FR-4, NFR-2` in its heading in the roadmap. `resume` then shows these requirements with their checks, and the tests of the module prove the checks.

When the work shows that the document is wrong, do not work around it. Ask the user about a change of meaning, then change the document, add a row to section 18, and go on. A better wording needs no question. The reviewer of a module compares the code with the sections that it touches: a difference is a defect in one of the two.

The next release goes on in the same document. `next_release` marks what is finished with `Done:`. New requirements get new IDs, and what comes from “Not in this release” is taken off that list.
