"""What v0.17 adds: chapters and a limit for the main document of a technical specification, decisions in files of their own, proofs, the default stack,
and the question whether the user works alone or in a team."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import decisions  # noqa: E402
import intake  # noqa: E402
import roadmap  # noqa: E402
import spec  # noqa: E402
import ui_plan  # noqa: E402
import update  # noqa: E402
import work  # noqa: E402
import test_deviation  # noqa: E402
import test_merging  # noqa: E402
import test_v10  # noqa: E402
import test_v12  # noqa: E402
import test_v15  # noqa: E402
from test_v14 import only  # noqa: E402
from workspace import set_cursor  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
BODY = ("Module: {module}.{more} Ask the user: {ask}.\n- Problem: the plan forgot it.\n- Choice: one file for all.\n- Rejected, and why: many files, slower.\n"
        "- Cost: a day.\n- Look at it again when: files pass 1 GB.\n")


def body(module="M1", ask="no", more=""):
    return BODY.format(module=module, ask=ask, more=more)


class Documents(only(test_v10.Documents)):
    def setUp(self):
        super().setUp()
        set_cursor(self.info, "2.4", "overlord/2_architecture_and_planning/4_api_and_schemas/skills.md", "Go on.")
        work.work("assign", path=self.info, approvals=["3-plan=user"])

    def older(self, form=""):
        """The document as a version before this one made it: without a form before v0.14, with 2 after it."""
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(spec.FORM + "\n", form and f"{form}\n"), encoding="utf-8")

    def decision(self, number, text, title="One file"):
        file = self.root / decisions.LOG / f"D-{number}.md"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"# D-{number} {title}\n\n{text}", encoding="utf-8")
        return file

    def section(self, number=11):
        return spec._split(spec.read(self.doc))[1][number].body


class Length(Documents):
    LONG = {8: "Seats and bookings. " * 2700}

    def test_it_binds_while_a_new_technical_document_is_written_and_only_then(self):
        self.fill(self.LONG, level="technical")
        said = " ".join(self.spec()["open"])
        self.assertRegex(said, r"has 8,\d+ words, and at technical at most 8,000. The longest sections are 8 \(8,100\)")
        self.assertIn("docs/specification/<subject>.md", said)
        self.assertIn("8,000", self.spec(outcome="passed", markdown="Read.")["error"])
        self.fill()
        self.assertEqual(self.spec(outcome="passed", markdown="Read.")["open"], [])
        self.fill(self.LONG)  # later, while it is being built: said, and nothing waits
        result = self.spec()
        self.assertEqual(result["open"], [])
        self.assertIn("It binds from the next release or a change of level.", " ".join(result["hints"]))
        self.assertIn("8,000", " ".join(spec.problems(self.root, design=True)[0]))  # save_design

    def test_a_project_in_the_middle_of_its_work_is_only_told(self):
        for form in ("", "<!-- overlord:form 2 -->"):
            with self.subTest(form=form):
                self.setUp()
                self.fill({**self.LONG, 7: test_v10.CALL, 14: "FR-1, NFR-1"}, level="technical")
                self.older(form)
                result = self.spec()
                self.assertIn("No second reader", " ".join(result["open"]))
                self.assertEqual(len(result["open"]), 1)
                self.assertIn("It binds from", " ".join(result["hints"]))
                self.assertEqual(spec.problems(self.root, design=True)[0], [])
                self.doc.write_text(spec.reopened(spec.read(self.doc)), encoding="utf-8")  # the next release
                self.assertIn("8,000", " ".join(self.spec()["open"]))
                self.assertEqual(spec.read(self.doc).count("overlord:form"), 1)

    def test_a_change_of_level_binds_and_the_other_levels_never_do(self):
        self.fill(self.LONG, level="standard")
        self.older()
        result = self.spec(outcome="passed", markdown="Read.")
        self.assertNotIn("8,000", json.dumps(result))
        self.spec(level="technical")
        self.fill({**self.LONG, 11: "### D-1 SQLite\n\nChoice: SQLite."})
        said = " ".join(self.spec()["open"])
        self.assertIn("8,000", said)
        self.assertIn("work.py spec --decisions-to-files", said)

    def test_the_lines_of_a_table_are_no_words(self):
        self.fill({**self.LONG, 9: "| a | - |\n|---|---|\n" + "| one | - |\n" * 900}, level="technical")
        said = " ".join(self.spec()["open"])
        self.assertIn("8 (8,100), 9 (901)", said)
        self.assertEqual(spec.count("| one | - | -- | 2 |\n|---|:-:|\n\n- **three** <!-- not this -->"), 3)

    def test_what_stands_in_two_places_is_a_hint(self):
        said = "A visitor who comes back within ten minutes finds the same seat still reserved under their name."
        self.fill({8: f"Seats.\n\n{said}\n\n```\nthe same example line of code with nine words stands here twice\n```"}, level="technical")
        chapter = self.root / "docs/specification/seats.md"
        chapter.parent.mkdir()
        chapter.write_text(f"# Seats\n\n## Reserved\n\n- {said}\n\n```\nthe same example line of code with nine words stands here twice\n```\n", encoding="utf-8")
        self.decision(2, said)
        result = self.spec()
        self.assertEqual(result["said_twice"], [{"words": said, "in": ["docs/specification.md: 8. Data", "docs/specification/seats.md: Reserved"]}])
        self.assertNotIn("reserved", " ".join(result["open"]))
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("Level: technical", "Level: standard"), encoding="utf-8")
        self.assertNotIn("said_twice", self.spec())


class Log(Documents):
    def test_a_new_document_has_them_in_files_and_lists_them(self):
        self.fill({11: "<!-- write: x -->\n\nSee the list."}, level="standard")
        self.assertEqual(decisions.place(self.root), "docs/specification/decisions/ (one file each)")
        self.decision(1, "Choice: SQLite.", "SQLite, not [Postgres](../data.md)")
        self.decision(10, "Choice: b.")
        old = self.decision(2, "Choice: a.\n\nReplaced by D-10.")
        self.spec()
        rows = ("- [D-1](specification/decisions/D-1.md): SQLite, not Postgres\n- [D-2](specification/decisions/D-2.md): One file, replaced by D-10\n"
                "- [D-10](specification/decisions/D-10.md): One file")
        self.assertEqual(self.section(), "<!-- write: x -->\n\nSee the list.\n\n" + rows)
        self.assertEqual(decisions.following(self.root), "D-11")
        old.unlink()
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("\nSee the list.", "\nAll:"), encoding="utf-8")
        self.spec()
        self.assertEqual(self.section(), "<!-- write: x -->\n\nAll:\n\n" + rows)  # a line is never taken away
        self.assertIn("D-2.md", " ".join(spec.problems(self.root)[0]))  # and one that leads nowhere is named

    def test_the_list_leaves_what_somebody_wrote(self):
        link = "[D-{0}](specification/decisions/D-{0}.md)".format
        self.fill({11: "None."}, level="standard")
        for number, title in ((1, "SQLite"), (2, "Tokio"), (3, "Axum"), (4, "Tauri")):
            self.decision(number, "Choice: a.", title)
        theirs = (f"- {link(1)} and {link(2)} belong together: both are about one server.\n- {link(1)}: SQLite, which the hosting asked for\n"
                  f"- {link(2)}: Tokio\n  - and a note below it\n\nWords between.\n\n- {link(9)}: once planned")
        self.fill({11: theirs})
        for _ in range(2):
            work.work("status", path=self.info)
            self.assertEqual(self.section(), theirs.replace("a note below it", f"a note below it\n- {link(3)}: Axum\n- {link(4)}: Tauri"))
        self.decision(2, "Choice: a.\n\nReplaced by D-4.", "Tokio")
        self.decision(4, "Choice: a.", "Tauri 2")
        hints = " ".join(self.spec()["hints"])
        self.assertIn(f"- {link(2)}: Tokio, replaced by D-4\n  - and a note", self.section())
        self.assertIn(f"- {link(4)}: Tauri\n", self.section())  # its older title may be somebody's words
        self.assertIn("does not say the title of its decision: D-4 “Tauri 2”. ", hints)
        self.fill({11: self.section() + f"\n- {link(4)}: Tauri 2"})  # as two branches can leave it
        self.assertIn("does not say the title of its decision: D-4 “Tauri 2”. ", " ".join(self.spec()["hints"]))

    FORMS = {  # of section 11, as somebody can have it
        "nothing": "", "a word": "None.", "a comment": "<!-- write: x -->", "a comment with an entry": "<!-- such as\n### D-1 <title>\n-->\nBelow:",
        "the form in a code block": "Each looks like this:\n\n```\n### D-1 <title>\n\nProblem.\n```", "a list in a code block": "~~~\n- [D-1](specification/decisions/D-1.md): One file\n~~~\n\nWords.",
        "sources": "Small ones are in the code.\n\n### Sources\n\n- [arc42](https://arc42.org)", "a table": "| Decision | Why |\n|---|---|\n| [D-1](specification/decisions/D-1.md) | fast |\n| [D-2](specification/decisions/D-2.md) | small |",
        "another bullet": "* [D-1](specification/decisions/D-1.md): One file\n* [D-2](specification/decisions/D-2.md): One file", "numbers": "1. [D-1](specification/decisions/D-1.md): One file\n2. [D-2 One file](specification/decisions/D-2.md)",
        "newest first": "- [D-2](specification/decisions/D-2.md): One file\n- [D-1](specification/decisions/D-1.md): One file", "headings": "### [D-1](specification/decisions/D-1.md)\n\nFast.\n\n### [D-2](specification/decisions/D-2.md)\n\nSmall.",
        "groups": "- Data:\n  - [D-1](specification/decisions/D-1.md): One file\n  - [D-2](specification/decisions/D-2.md): One file\n- Screens:\n  - [D-1](specification/decisions/D-1.md): One file",
        "a note with a blank line": "- [D-1](specification/decisions/D-1.md): One file\n\n  A paragraph of it.\n\nWords.", "both in a sentence": "- [D-1](specification/decisions/D-1.md) and [D-2](specification/decisions/D-2.md) belong together.",
        "a quote": "> - [D-1](specification/decisions/D-1.md): One file", "no end of the code": "Words.\n\n```\n### D-1 <title>", "older titles": "- [D-1](specification/decisions/D-1.md): Old\n- [D-1](specification/decisions/D-1.md): One file\n- [D-7](specification/decisions/D-7.md): Gone"}

    def test_a_second_status_changes_nothing_and_no_line_is_lost(self):
        for name, words in self.FORMS.items():
            for newline in ("\n", "\r\n"):
                with self.subTest(form=name, newline=newline):
                    self.setUp()
                    self.fill({11: words}, level="standard")
                    self.doc.write_bytes(self.doc.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", newline.encode()))
                    for number in (1, 2):
                        self.decision(number, "Choice: a.")
                    seen = []
                    for _ in range(3):
                        work.work("status", path=self.info)
                        seen.append(self.doc.read_bytes())
                    self.assertEqual(seen[1:], seen[:1] * 2)
                    after = iter(self.section().split("\n"))
                    self.assertTrue(all(line in after for line in filter(None, words.split("\n"))), self.section())
                    if name in ("a table", "another bullet", "numbers", "newest first", "headings", "groups"):
                        self.assertEqual(self.section(), words)  # they are all there already
                    elif name != "no end of the code":
                        shown = spec._hidden(self.section())
                        self.assertEqual([len(re.findall(rf"(?m)^- \[D-{n}\]\(specification/decisions/D-{n}\.md\): One file$", shown)) for n in (1, 2)], [1, 1], self.section())

    def test_a_new_line_joins_the_list_as_it_is(self):
        link = "[D-{0}](specification/decisions/D-{0}.md): One file".format
        for words, after in ((f"* {link(1)}\n* {link(3)}", f"* {link(1)}\n* {link(2)}\n* {link(3)}"), (f"- {link(2)}\n- {link(3)}\n\nWords.", f"- {link(1)}\n- {link(2)}\n- {link(3)}\n\nWords."),
                             (f"- Data:\n  - {link(2)}\n  - {link(3)}", f"- Data:\n  - {link(2)}\n  - {link(3)}\n- {link(1)}"),
                             (f"- {link(1)}\n\n  Its note.\n\n- {link(3)}", f"- {link(1)}\n\n  Its note.\n\n- {link(2)}\n\n- {link(3)}")):
            with self.subTest(words=words):
                self.setUp()
                self.fill({11: words}, level="standard")
                for number in (1, 2, 3):
                    self.decision(number, "Choice: a.")
                self.spec()
                self.assertEqual(self.section(), after)

    def test_both_places_are_read_in_every_document(self):
        for level, form in (("prototype", spec.FORM), ("standard", ""), ("technical", "<!-- overlord:form 2 -->"), ("standard", spec.FORM)):
            with self.subTest(level=level, form=form):
                self.setUp()
                self.fill({7: test_v10.CALL} if form != spec.FORM else {}, level=level)
                self.older(form)
                before = self.doc.read_bytes()
                self.assertEqual(decisions.place(self.root), "section 11 of docs/specification.md" if level == "prototype" else "docs/specification/decisions/ (one file each)")
                self.assertNotIn("--decisions-to-files", json.dumps(self.spec()))
                self.assertEqual(self.doc.read_bytes(), before)
                self.decision(21, body(ask="yes"))
                self.assertEqual([(d.id, bool(d.file), d.waits) for d in decisions.read(self.root)], [("D-1", False, False), ("D-21", True, True)])
                self.assertEqual(decisions.following(self.root), "D-22")
                self.assertIn("D-21 waits for the user", decisions.undecided(self.root))
                self.assertNotIn("--decisions-to-files", json.dumps(self.spec()))
                self.assertEqual(self.section(), "- [D-21](specification/decisions/D-21.md): One file\n\n" + test_v10.WRITTEN[11])

    OWN = {"README.md": "# Our decisions\n", "0001-sqlite.md": "# 1. SQLite\n\nStatus: accepted\n", "D-1.md": "# SQLite, in detail\n", "D-1-sqlite.md": "# D-1 SQLite, in detail\n", "d3-charts.md": "# D3 for the charts\n",
           "template.md": "# D-<n> <title>\n\n" + body(ask="yes"), "._D-1.md": "\0\1Mac", ".draft/D-9.md": "# D-9 x\n\n" + body(ask="yes"), "archive/D-4.md": "# D-4 Old\n\n" + body(ask="yes") + "Replaced by D-9.\n",
           "notes.txt": "Ask the user: yes?\n", "D-1.png": "", "d-1/plan.md": "# Plan\n"}

    def own(self):
        for name, text in self.OWN.items():
            file = self.root / decisions.LOG / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding="utf-8")

    def test_files_of_the_projects_own_are_left_alone(self):
        for level, form in (("prototype", spec.FORM), ("standard", ""), ("technical", "<!-- overlord:form 2 -->"), ("standard", spec.FORM)):
            with self.subTest(level=level, form=form):
                self.setUp()
                self.fill({7: test_v10.CALL} if form != spec.FORM else {}, level=level)
                self.older(form)
                self.own()
                before = self.every()
                shown = self.spec()
                self.assertEqual((self.every(), decisions.misnamed(self.root, "M7"), decisions.undecided(self.root), decisions.faults(self.root, {"M1"})), (before, "", "", []))
                self.assertEqual([d.waits for d in decisions.read(self.root)], [False, False])
                self.assertEqual([one for one in shown["open"] if "decisions/" in one], [])
                self.assertEqual([hint.split(" is not read")[0][:16] for hint in shown["hints"] if "decisions/" in hint], ["D-1 stands twice"])  # the other one is a copy of it
        (self.root / decisions.LOG / "D-1.md").unlink()
        self.assertIn("docs/specification/decisions/D-1-sqlite.md is not read as a decision. One is named D-<number>.md and stands directly in docs/specification/decisions/.", self.spec()["hints"])

    def every(self):
        return {file.relative_to(self.root).as_posix(): file.read_bytes() for file in (self.root / "docs").rglob("*") if file.is_file()}

    def test_a_level_that_is_raised_in_the_middle_of_the_work(self):
        self.fill(level="prototype")
        self.spec(level="standard")
        self.assertIn("### D-1 SQLite", self.section())
        self.assertEqual(self.spec(chosen="files")["moved"], ["docs/specification/decisions/D-1.md"])
        self.assertEqual(decisions.place(self.root), "docs/specification/decisions/ (one file each)")
        self.fill({11: "### D-2 By hand\n\nChoice: a."})
        self.assertEqual([d.id for d in decisions.read(self.root)], ["D-2", "D-1"])

    def test_the_first_line_and_the_name_of_a_file_agree(self):
        self.fill({11: "None."}, level="standard")
        file = self.decision(3, body())
        self.assertEqual(decisions.faults(self.root, {"M1"}), [])
        file.write_text("# D-4 One file\n\n" + body(), encoding="utf-8")
        self.assertEqual(decisions.faults(self.root, {"M1"}), ["docs/specification/decisions/D-3.md does not begin with “# D-3 <title>”"])


class Deviations(only(test_deviation.Specified)):
    """The questions about a decision of a module, with its file."""

    def setUp(self):
        super().setUp()
        text = self.doc.read_text(encoding="utf-8").replace("### D-1 SQLite\n\n", "")
        self.doc.write_text(text.rstrip() + "\n| 2026-12-19 | D-21, D-22 | M1 |\n", encoding="utf-8")

    def log(self, number, text, newline="\n"):
        file = self.root / decisions.LOG / f"D-{number}.md"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(f"# D-{number} One file\n\n{text}".replace("\n", newline).encode())
        return file

    def test_the_user_agrees_and_is_asked_again_after_a_change(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                self.setUp()
                self.assertIn("write it into docs/specification/decisions/ (one file each) as D-1", self.now()["next_action"])
                file = self.log(21, body(ask="yes"), newline)
                self.assertTrue(self.deviate("passed")["next_action"].startswith("Ask the user about D-21"))
                self.assertIn("not shown", self.spec(approved=True)["error"])
                self.assertTrue(self.spec()["decisions"][0].startswith("### D-21 One file\nModule: M1."))
                self.assertTrue(self.spec(approved=True).get("requirements_accepted"))
                kept = file.read_bytes()
                self.assertIn(b"Agreed by the user on ", kept)
                self.assertEqual(kept.count(b"\n"), kept.count(newline.encode()))
                self.assertTrue(self.now()["next_action"].startswith("Write a failing test"))
                file.write_bytes(kept.replace(b"one file for all", b"two files"))
                self.assertIn("D-21 waits for the user", self.spec()["requirements_changed"])

    def test_the_agent_approves_what_does_not_wait_for_the_user(self):
        file = self.log(21, body(ask="yes"))
        work.work("assign", path=self.info, approvals=["3-plan=auto"])
        self.now()
        self.assertIn("Approved by the agent on ", file.read_text(encoding="utf-8"))
        self.assertIn("- [D-21](specification/decisions/D-21.md): One file\n", self.doc.read_text(encoding="utf-8"))
        self.assertEqual([d.waits for d in decisions.read(self.root)], [False])

    def test_a_file_with_another_name_is_not_passed_over(self):
        self.log(1, "Choice: a.\n")
        folder = self.root / decisions.LOG
        for name, right in (("D-21-one-file.md", "D-21.md"), ("d-21.md", "D-21.md"), ("D-21.markdown", "D-21.md"), ("old/D-21.md", "D-21.md"), ("D-1 again.md", "D-21.md"),
                            ("one-file.md", "D-21.md"), ("why.md", "D-2.md")):
            with self.subTest(name=name):
                file = folder / name
                file.parent.mkdir(exist_ok=True)
                file.write_text(f"# {'D-21 ' * (name != 'why.md')}One file\n\n{body(ask='yes')}", encoding="utf-8")
                says = f"docs/specification/decisions/{name} is not read as a decision. Name it docs/specification/decisions/{right}"
                self.assertIn(says, self.deviate("passed").get("error", ""))
                self.assertIsNone(self.field())
                self.assertIn(says, self.now()["next_action"])
                self.assertIn(says, work.work("gate", path=self.info, item="M1.1.1")["error"])
                self.assertIn(f"docs/specification/decisions/{name} is not read as a decision", " ".join(self.spec()["hints"]))
                file.write_text(file.read_text(encoding="utf-8").replace("M1", "M2"), encoding="utf-8")  # that module asks when it is built
                self.assertTrue(self.now()["next_action"].startswith("Say whether module M1 "))
                file.unlink()
        (folder / "D-1.png").write_bytes(test_v10.png())  # a picture of a decision
        self.assertNotIn("error", self.deviate("passed"))
        self.assertEqual(self.field(), "none")
        for name, text in {**Log.OWN, "D-1.md": "# D-1 One file\n\nChoice: a.\n"}.items():  # and what else a project can have there
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")
        self.assertTrue(self.now()["next_action"].startswith("Write a failing test"), self.now()["next_action"])
        self.assertNotIn("error", self.deviate("passed"))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])

    def test_a_copy_of_a_decision_stops_nothing(self):
        file = self.log(21, body(ask="yes"))
        self.assertTrue(self.deviate("passed")["next_action"].startswith("Ask the user about D-21"))
        (file.parent / "D-21 copy.md").write_bytes(file.read_bytes())
        (file.parent / "D-21 first try.md").write_text("# D-21 One file\n\n" + body(ask="yes").replace("a day", "a week"), encoding="utf-8")
        self.spec()
        self.assertTrue(self.spec(approved=True).get("requirements_accepted"))
        self.assertTrue(self.now()["next_action"].startswith("Write a failing test"), self.now()["next_action"])

    def test_an_older_project_goes_on_where_it_is(self):
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(spec.FORM, "<!-- overlord:form 2 -->").replace("\n## 15.", "\n### D-1 SQLite\n\nChoice: SQLite.\n\n## 15."), encoding="utf-8")
        self.assertNotIn("error", self.deviate("passed"))
        self.assertEqual(self.field(), "none")
        for name, text in {**Log.OWN, "D-3-charts.md": "# D-3 Charts\n\n" + body("M3", ask="yes")}.items():
            (self.root / decisions.LOG / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / decisions.LOG / name).write_text(text, encoding="utf-8")
            self.assertTrue(self.now()["next_action"].startswith("Write a failing test"), name)
        self.red()

    def test_no_question_is_lost_whatever_the_document_says(self):
        """What a waiting approval was lost for: an older project with a file, one that moved with an earlier version, and a list that the agent wrote itself."""
        listed = "- [D-20](specification/decisions/D-20.md): One file\n- [D-21](specification/decisions/D-21.md): One file"
        for name, form, section in (("older", "<!-- overlord:form 2 -->", "### D-20 One file\n\nChoice: a."), ("moved", "", listed), ("moved, with an entry", "", f"{listed}\n\n### D-5 By hand\n\nChoice: a."), ("new", spec.FORM, listed)):
            with self.subTest(name):
                self.setUp()
                self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(spec.FORM, form).replace("\n## 15.", f"\n{section}\n\n## 15."), encoding="utf-8")
                if name != "older":
                    self.log(20, "Choice: a.\n")
                self.log(21, body(ask="yes"))
                self.assertEqual(decisions.following(self.root), "D-22")
                self.assertTrue(self.deviate("passed")["next_action"].startswith("Ask the user about D-21"))
                self.assertEqual(self.field(), "D-21")
                self.assertIn("Ask the user about D-21", work.work("gate", path=self.info, item="M1.1.1")["error"])
                self.assertTrue(self.spec()["decisions"][0].startswith("### D-21 One file"))
                self.assertTrue(self.spec(approved=True).get("requirements_accepted"))
                self.assertTrue(self.now()["next_action"].startswith("Write a failing test"))

    def test_a_number_that_stands_in_both_places(self):
        entry, before = "### D-21 One file\n\n{}", self.doc.read_text(encoding="utf-8")
        write = lambda words: self.doc.write_text(before.replace("\n## 15.", f"\n{entry.format(words)}\n## 15."), encoding="utf-8")  # noqa: E731
        write(body(ask="yes"))
        self.log(21, body(ask="yes"))
        self.assertTrue(self.deviate("passed")["next_action"].startswith("Ask the user about D-21 of"))
        shown = self.spec()  # the same words count once
        self.assertEqual((len(shown["decisions"]), "twice" in json.dumps(shown), "D-21.md" in self.doc.read_text(encoding="utf-8")), (1, False, False))
        for ours, theirs, waits in (("no", "yes", 1), ("yes", "no", 1), ("yes", "yes", 2)):  # a question is asked, whichever place holds it
            with self.subTest(section=ours, file=theirs):
                write(body(ask=ours))
                self.log(21, body(ask=theirs).replace("a day", "a week"))
                self.assertEqual([d.waits for d in decisions.read(self.root)].count(True), waits)
                self.assertTrue(self.now()["next_action"].startswith("Ask the user about D-21 of"))
                shown = self.spec()
                self.assertEqual(len(shown["decisions"]), 2)
                self.assertEqual([hint for hint in shown["hints"] if "twice" in hint],
                                 ["D-21 stands twice, in section 11 and in docs/specification/decisions/, with different words. Keep one, or give the later one the next free ID, D-22."])
                self.assertTrue(self.spec(approved=True).get("requirements_accepted"))
                self.assertTrue(self.now()["next_action"].startswith("Write a failing test"))  # it stops nothing
                self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])
        write(body(ask="yes"))
        (self.root / decisions.LOG / "D-21.md").unlink()
        self.spec()
        self.spec(approved=True)
        self.log(21, body(ask="yes"))  # its words were agreed to in the other place
        self.assertEqual(decisions.undecided(self.root), "")

    def test_one_that_replaces_another_shows_both(self):
        self.log(21, body())
        self.log(22, body(ask="yes", more=" Replaces D-21."))
        self.assertIn("which does not say “Replaced by D-22”", " ".join(work._unlinked(self.info, work._roadmap(self.info)[1])))
        file = self.root / decisions.LOG / "D-21.md"
        file.write_text(file.read_text(encoding="utf-8") + "\nReplaced by D-22.\n", encoding="utf-8")
        self.assertEqual(work._unlinked(self.info, work._roadmap(self.info)[1]), [])
        self.assertEqual([entry[:8] for entry in self.spec()["decisions"]], ["### D-21", "### D-22"])
        self.assertEqual(work._own_decisions(self.info, "M1"), ["D-22 One file (replaces D-21): one file for all."])


ENTRIES = """Small ones are in the code.

### D-1 SQLite

Choice: SQLite. Rejected: Postgres, since one server is enough. See [seats](specification/seats.md#rows), [D-2](#d-2-one-file-for-all-seats) and [the goals](#goals).

### D-2: One file for all `seats`

Module: M1. Ask the user: yes, their files change.

First paragraph
goes on here.

- Problem: two
  - inner, with ![a picture](plan.png)

  A paragraph of the item.
- Choice: one file, as in:

  ```sql
  -- ### D-9 is no heading here
  select [x](#d-1-sqlite);
  ```

#### Rows

<a id="by-hand"></a>By hand. [Back](specification.md#d-1-sqlite).

Replaced by D-3.
Agreed by the user on 2026-12-01. {mark}

### D-3 Two files

Module: M1. Replaces D-2. Ask the user: yes.
- Problem: big. Choice: two files. Rejected, and why: one file. Cost: a day.
- Look at it again when: never. See [the rows](#rows).
Agreed by the user on 2026-12-02. <!-- overlord:agreed 00000000 -->

### D-4 Last

- Problem: a. Choice: b. Rejected, and why: c. Cost: d.
- Look at it again when: e.

The structure follows [arc42](https://arc42.org/overview/)."""


class Move(Documents):
    def begin(self, newline="\n", level="standard", form=""):
        self.setUp()
        digest = decisions._entries("## 11. D\n\n" + ENTRIES.replace("{mark}", "<!-- overlord:agreed 0 -->") + "\n", r"11\.")[1].digest
        chapter = "# Seats\n\n## Rows\n\nSee [why](../specification.md#d-2-one-file-for-all-seats), [rows](../specification.md#rows), [here](/docs/specification.md#by-hand), [goals](../specification.md#goals).\n"
        (self.root / "docs/specification").mkdir(parents=True)
        (self.root / "docs/plan.png").write_bytes(test_v10.png())
        self.fill({3: test_v10.REQUIREMENTS.replace("that is free.", "that is free ([why](#d-1-sqlite))."), 7: test_v10.CALL if form != spec.FORM else test_v10.WRITTEN[7],
                   11: ENTRIES.replace("{mark}", f"<!-- overlord:agreed {digest} --> Said on the phone.")}, level=level)
        self.older(form)
        self.files = {"docs/specification.md": self.doc.read_text(encoding="utf-8"), "docs/specification/seats.md": chapter,
                      "overlord/docs/modules/M1.md": "# M1\n\n[D-4](../../../docs/specification.md#d-4-last) and `[no](../../../docs/specification.md#d-4-last)`\n\n[last]: ../../../docs/specification.md#d-4-last\n",
                      "overlord/docs/checks/M1.md": "[D-4](../../../docs/specification.md#d-4-last)\n",
                      "src/seats.py": "# docs/specification.md#d-2-one-file-for-all-seats\n"}
        for name, text in self.files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(text.replace("\n", newline).encode())
        self.assertEqual(self.spec()["open"][1:], [])  # only the second reader

    def every(self):
        return {file.relative_to(self.root).as_posix(): file.read_bytes() for place in ("docs", "overlord/docs/modules", "overlord/docs/checks", "src") for file in (self.root / place).rglob("*") if file.is_file()}

    def test_every_word_mark_and_date_goes_along(self):
        for newline, form in (("\n", ""), ("\r\n", "<!-- overlord:form 2 -->"), ("\n", spec.FORM)):
            with self.subTest(newline=newline, form=form):
                self.begin(newline, form=form)
                intake._atomic_write(*intake._accept(self.info))
                self.spec(outcome="passed", markdown="Read.")
                before, old = self.every(), decisions.read(self.root)
                self.assertEqual([d.waits for d in old], [False, False, True, False])  # the yes to D-3 was for other words
                plan = self.spec(chosen="files", dry=True)
                self.assertEqual(self.every(), before)
                self.assertEqual(plan["would_move"], [f"docs/specification/decisions/D-{n}.md" for n in (1, 2, 3, 4)])
                done = self.spec(chosen="files")
                self.assertEqual({key: value for key, value in done.items() if key in ("links_corrected", "stays_in_section_11", "still_named_in", "look_at")}, {
                    "links_corrected": ["docs/specification/seats.md", "overlord/docs/modules/M1.md", "overlord/docs/scope-and-acceptance.md"], "stays_in_section_11": "The structure follows [arc42](https://arc42.org/overview/).",
                    "still_named_in": ["overlord/docs/modules/M1.md", "src/seats.py"]})  # in code
                self.assertEqual(done["moved"], plan["would_move"])
                self.assertEqual(self.section(), "Small ones are in the code.\n\n- [D-1](specification/decisions/D-1.md): SQLite\n"
                                 "- [D-2](specification/decisions/D-2.md): One file for all `seats`, replaced by D-3\n- [D-3](specification/decisions/D-3.md): Two files\n"
                                 "- [D-4](specification/decisions/D-4.md): Last\n\nThe structure follows [arc42](https://arc42.org/overview/).")
                new = decisions.read(self.root)
                self.assertEqual([(d.id, d.title, d.waits, d.module, d.replaces, d.replaced_by) for d in new], [(d.id, d.title, d.waits, d.module, d.replaces, d.replaced_by) for d in old])
                read = lambda name: (self.root / name).read_bytes().decode().replace("\r\n", "\n")  # noqa: E731
                self.assertEqual(read("docs/specification/decisions/D-1.md"), "# D-1 SQLite\n\nChoice: SQLite. Rejected: Postgres, since one server is enough. "
                                 "See [seats](../seats.md#rows), [D-2](D-2.md) and [the goals](../../specification.md#goals).\n")
                second, mark = read("docs/specification/decisions/D-2.md"), new[1].digest
                self.assertEqual(second, ENTRIES[ENTRIES.index("### D-2"):ENTRIES.index("### D-3")].rstrip().replace("### D-2:", "# D-2").replace("](plan.png)", "](../../plan.png)")
                                 .replace("(specification.md#d-1-sqlite)", "(D-1.md)").replace("{mark}", f"<!-- overlord:agreed {mark} --> Said on the phone.") + "\n")
                self.assertIn("[the rows](D-2.md#rows)", read("docs/specification/decisions/D-3.md"))
                self.assertEqual(read("docs/specification/seats.md"), "# Seats\n\n## Rows\n\nSee [why](decisions/D-2.md), [rows](decisions/D-2.md#rows), [here](/docs/specification/decisions/D-2.md#by-hand), [goals](../specification.md#goals).\n")
                self.assertEqual(read("overlord/docs/modules/M1.md"), "# M1\n\n[D-4](../../../docs/specification/decisions/D-4.md) and `[no](../../../docs/specification.md#d-4-last)`\n\n[last]: ../../../docs/specification/decisions/D-4.md\n")
                self.assertIn("([why](specification/decisions/D-1.md))", self.section(3))
                after = self.every()
                self.assertEqual(after["overlord/docs/checks/M1.md"], before["overlord/docs/checks/M1.md"])
                for name in (*done["moved"], "docs/specification.md", "docs/specification/seats.md"):
                    self.assertEqual(after[name].count(b"\n"), after[name].count(newline.encode()), name)
                self.assertEqual(intake._changed_requirements(self.info), "")  # only a link in FR-1 changed
                self.assertEqual(spec.reviewed(self.root, "how"), ("passed", True))
                self.assertEqual(self.spec()["open"], [])
                self.assertEqual(self.spec(chosen="files")["moved"], [])
                self.assertEqual(self.every(), after)

    def test_a_move_that_was_interrupted_runs_again(self):
        self.maxDiff = None
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                self.begin(newline)
                before = self.doc.read_bytes()
                self.spec(chosen="files")
                after = self.every()
                self.doc.write_bytes(before)  # the document comes last
                work.work("status", path=self.info)
                self.assertEqual(self.doc.read_bytes(), before)
                self.spec(chosen="files")
                self.assertEqual(self.every(), after)

    def test_numbers_with_a_zero_in_front(self):
        self.begin()
        text = re.sub(r"\bD-([1-4])\b", r"D-0\1", self.files["docs/specification.md"]).replace("#d-1-", "#d-01-").replace("#d-2-", "#d-02-")
        self.doc.write_text(text, encoding="utf-8")
        before = decisions.read(self.root)
        self.assertEqual(self.spec(chosen="files")["moved"], [f"docs/specification/decisions/D-0{n}.md" for n in (1, 2, 3, 4)])
        self.assertEqual([(d.id, d.title, d.replaces) for d in decisions.read(self.root)], [(d.id, d.title, d.replaces) for d in before])
        self.assertEqual(decisions.following(self.root), "D-5")
        self.assertIn("- [D-01](specification/decisions/D-01.md): SQLite\n", self.section())
        self.assertIn("([why](specification/decisions/D-01.md))", self.section(3))
        self.assertEqual(self.spec()["open"][1:], [])

    def test_what_it_refuses(self):
        self.begin()
        file = self.decision(4, "Choice: another one.\n")
        self.spec()
        before = self.every()
        self.assertIn("docs/specification/decisions/D-4.md exists already", self.spec(chosen="files")["error"])
        file.unlink()
        del before["docs/specification/decisions/D-4.md"]
        self.assertEqual(len(self.spec(chosen="files", dry=True)["would_move"]), 4)
        self.assertEqual(self.every(), before)
        self.doc.write_text(self.files["docs/specification.md"].replace("### D-4 Last", "### D-3 Last"), encoding="utf-8")
        self.assertIn("D-3 stands twice", self.spec(chosen="files")["error"])
        self.setUp()
        self.assertIn("The design record keeps its own", self.spec(chosen="files")["error"])
        self.fill(level="prototype")
        self.assertIn("A prototype keeps", self.spec(chosen="files")["error"])

    def test_what_the_agent_has_to_look_at(self):
        self.begin()
        self.doc.write_text(self.files["docs/specification.md"].replace("- Look at it again when: e.\n", "- Look at it again when: e, as [they][1] say.\n\n### Sources\n\nMany.\n\nReplaced by D-9.\n"), encoding="utf-8")
        said = self.spec(chosen="files", dry=True)["look_at"]
        self.assertEqual([re.match(r"D-\d", one)[0] for one in said], ["D-4", "D-4"])
        self.assertIn("links by name", said[0])
        self.assertIn("heading below it", said[1])


    def test_footnotes_and_notes_are_no_links(self):
        notes = "[^1]: Measured on a phone.\n[^2]: See [seats](specification/seats.md).\n[Note]: Measured twice, by hand.\n[1]: plan.png \"The plan\"\n[2]: <plan.png>"
        self.begin()
        self.doc.write_text(self.files["docs/specification.md"].replace("- Look at it again when: e.\n", f"- Look at it again when: e.[^1]\n\n{notes}\n"), encoding="utf-8")
        self.assertNotIn("error", self.spec(chosen="files"))
        made = (self.root / decisions.LOG / "D-4.md").read_text(encoding="utf-8")
        self.assertIn(notes.replace("(specification/", "(../").replace("plan.png", "../../plan.png"), made)
        self.assertNotEqual(decisions._words("[^1]: Measured on a phone."), decisions._words("[^1]: ../Measured on a phone."))
        self.assertNotEqual(decisions._words("[^1]: Measured on a phone."), decisions._words("[^1]: Measured."))


class Branches(only(test_merging.Worktrees)):
    """Two branches that each add a decision."""
    ROW = "\n## 11. Decisions\n\nAll:\n\n- [D-1](specification/decisions/D-1.md): Files\n\n## 12. More\n"

    def prepare(self):
        self.write(self.dev, "docs/specification.md", f"# Seats: Specification\n\nLevel: standard\n\n{spec.MADE}\n{spec.FORM}\n{self.ROW}")
        self.write(self.dev, f"{decisions.LOG}/D-1.md", "# D-1 Files\n\nChoice: plain files.\n")

    def add(self, module, root):
        file = f"{decisions.LOG}/D-2.md"
        self.write(root, file, f"# D-2 A cache for {test_merging.PARTS[module]}\n\n" + body(module, "yes"))
        self.write(root, f"{decisions.LOG}/D-3.md" if module == "M2" else "docs/note.md", f"# D-3 More\n\nModule: M2. Replaces D-2. Ask the user: yes.\nSaid of {module}.\n")
        decisions.settle(root, {"3-plan": "auto"})  # each has its mark
        decisions.list_files(root)
        self.write(root, f"overlord/docs/modules/{module}.md", f"# {module}\n\nBuilds the cache of D-2.\n")

    def test_the_later_one_gets_the_next_number(self):
        for module in ("M1", "M2"):
            root = self.branch(module)
            self.add(module, root)
            self.commit(root, f"{module}: decided")
        self.bring("M1")
        result = self.ok("merge", self.places["M2"])
        self.assertNotIn("conflicts", result, result)
        self.assertEqual(result["new_ids"], {"D-2": "D-4"})
        root = self.places["M2"]
        found = decisions.read(root)
        self.assertEqual([(d.id, d.title, d.waits, d.replaces) for d in found], [
            ("D-1", "Files", False, []), ("D-2", "A cache for one", False, []), ("D-3", "More", False, ["D-4"]), ("D-4", "A cache for two", False, [])])
        self.assertEqual([line[:8] for line in self.read("docs/specification.md", root).splitlines() if line.startswith("- [")], ["- [D-1](", "- [D-2](", "- [D-3](", "- [D-4]("])
        self.assertIn("cache of D-4", self.read("overlord/docs/modules/M2.md", root))
        self.assertEqual(self.git(root, "status", "--porcelain"), "")

    def test_the_same_one_changed_on_both_sides(self):
        for module, line in (("M1", "Replaced by D-5."), ("M2", "Note: seen.")):
            root = self.branch(module)
            self.write(root, f"{decisions.LOG}/D-1.md", f"# D-1 Files\n\nChoice: plain files.\n{line}\n")
            self.commit(root, "Changed")
        self.merge("M1")
        self.merge("M2")
        self.assertEqual(self.read(f"{decisions.LOG}/D-1.md"), "# D-1 Files\n\nChoice: plain files.\nReplaced by D-5.\nNote: seen.\n")

    OLD = "\n## 3. Requirements\n\n- **FR-1**: Books a seat.\n  - Check: a free one is taken.\n\n### Not in this release\n\nNone.\n\n## 11. Decisions\n\n### D-1 Files\n\nChoice: plain files. See [D-2](#d-2-a-cache).\n\n### D-2 A cache\n\n" + body(ask="yes") + "\n## 12. More\n"

    def older(self):
        """dev has its decisions in section 11 still."""
        self.git(self.dev, "rm", "-q", f"{decisions.LOG}/D-1.md")
        self.write(self.dev, "docs/specification.md", f"# Seats: Specification\n\nLevel: standard\n\n{spec.MADE}\n{self.OLD}")
        self.commit(self.dev, "Older")

    def test_both_moved_them_and_one_was_approved(self):
        for first, second in (("M1", "M2"), ("M2", "M1")):  # the approval is on the side that comes earlier, or later
            with self.subTest(first=first):
                self.setUp()
                self.older()
                for module in ("M1", "M2"):
                    root = self.branch(module)
                    decisions.to_files(root)
                    for file, text in decisions.agree(root) if module == "M1" else ():
                        file.write_text(text, encoding="utf-8")
                    self.commit(root, "Moved")
                self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", f"{first.lower()}-{test_merging.PARTS[first]}")
                root = self.places[second]
                result = self.ok("merge", root)
                self.assertFalse({"conflicts", "new_ids"} & result.keys(), result)
                text = self.read(f"{decisions.LOG}/D-2.md", root)
                self.assertEqual((text.count("# D-2 A cache"), text.count("- Choice:"), text.count("Agreed by the user on")), (1, 1, 1), text)
                self.assertEqual([(d.id, d.waits) for d in decisions.read(root)], [("D-1", False), ("D-2", False)])

    def test_one_moved_them_and_the_other_changed_an_entry(self):
        self.older()
        decisions.to_files(self.branch("M1"))
        root = self.branch("M2")
        self.write(root, "docs/specification.md", self.read("docs/specification.md", root).replace("one file for all", "one file for each"))
        for place in self.places.values():
            self.commit(place, "Changed")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-one")
        result = self.do("merge", root)
        self.assertIn("docs/specification.md", result["conflicts"])  # nothing is lost without a word
        self.assertIn("one file for each", self.read("docs/specification.md", root))

    def test_a_conflict_in_a_decision_stays_one_until_it_is_settled(self):
        for module in ("M1", "M2"):
            root = self.branch(module)
            self.write(root, f"{decisions.LOG}/D-1.md", f"# D-1 Files\n\nChoice: files of {module}.\n")
            self.commit(root, "Changed")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-one")
        for _ in range(2):
            self.assertIn(f"{decisions.LOG}/D-1.md", self.do("merge", root)["conflicts"])
            self.git(root, "add", "-A")
        self.write(root, f"{decisions.LOG}/D-1.md", "# D-1 Files\n\nChoice: files of both.\n")
        self.git(root, "add", "-A")
        self.assertNotIn("conflicts", self.ok("merge", root))

    def test_files_of_the_projects_own_are_left_to_git(self):
        self.older()
        charts = "# Charts\n\nHow a conflict looks:\n\n<<<<<<< one\n=======\n>>>>>>> two\n"
        for module in ("M1", "M2"):
            root = self.branch(module)
            self.write(root, f"{decisions.LOG}/D-7.md", charts)
            self.write(root, f"{decisions.LOG}/D-{module[1]}.md", f"# Notes of {module}\n")
            self.commit(root, "Notes")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-one")
        result = self.ok("merge", root)
        self.assertFalse({"conflicts", "new_ids"} & result.keys(), result)
        self.assertEqual([self.read(f"{decisions.LOG}/D-{n}.md", root) for n in (1, 2, 7)], ["# Notes of M1\n", "# Notes of M2\n", charts])
        self.assertNotIn("specification/decisions", self.read("docs/specification.md", root))

    def test_a_new_number_is_free(self):
        for module in ("M1", "M2"):
            root = self.branch(module)
            self.add(module, root)
            if module == "M1":
                self.write(root, f"{decisions.LOG}/D-4.md", "# Our own notes\n")
            self.commit(root, f"{module}: decided")
        self.bring("M1")
        self.assertEqual(self.ok("merge", root)["new_ids"], {"D-2": "D-5"})
        self.assertEqual(self.read(f"{decisions.LOG}/D-4.md", root), "# Our own notes\n")

    def test_with_overlord_out_of_git(self):
        self.git(self.dev, "rm", "-rq", "--cached", "overlord")
        self.write(self.dev, ".gitignore", "/overlord/\n")
        self.commit(self.dev, "Out")
        for module in ("M1", "M2"):
            self.git(self.dev, "switch", "-qc", f"{module.lower()}-{test_merging.PARTS[module]}", "dev")
            self.add(module, self.dev)
            self.commit(self.dev, f"{module}: decided")
        self.git(self.dev, "switch", "-q", "dev")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-one")
        self.git(self.dev, "switch", "-q", "m2-two")
        result = self.ok("merge", self.dev)
        self.assertEqual(result["new_ids"], {"D-2": "D-4"})
        self.assertIn("overlord/docs/modules/M2.md", result["still_named_in"])
        self.assertEqual([(d.id, d.waits) for d in decisions.read(self.dev)], [("D-1", False), ("D-2", False), ("D-3", False), ("D-4", False)])


TLC = "python3 -m tlc docs/specification/models/seats.tla"
PARTS = test_v10.WRITTEN[7].replace("| page | shows and books |", "| `page` | shows and books |\n| [Seats](#8-data) (Rust) | keeps them |\n| tool, `cli` | prints |")
ANSWERS = test_v10.WRITTEN[14].replace("| page | none | a mistake is seen at once |", f"| page | none | a mistake is seen at once |\n| seats | TLA+ | `{TLC}` |\n| Tool, CLI | none: it only prints | |")


class Answers(Documents):
    def test_each_part_needs_one(self):
        self.fill({7: PARTS, 14: ANSWERS}, level="technical")
        self.assertEqual(list(spec.parts(self.root)), ["page", "seats", "tool", "cli"])
        self.assertEqual(self.open(), "")
        for old, new, says in (("| page | none | a mistake is seen at once |\n", "", "each part of section 7: page."), ("a mistake is seen at once", "", ": page. “none” needs its reason"),
                               (f"`{TLC}`", "", "seats has the proof “TLA+” without its one command"), ("| Tool, CLI |", "| Tool |", ": cli.")):
            with self.subTest(new=new, says=says):
                self.fill({7: PARTS, 14: ANSWERS.replace(old, new)})
                self.assertIn(says, self.open())
        self.fill({7: test_v10.CALL, 14: ANSWERS})
        self.assertIn("needs the table that begins with “Part”", self.open())

    def test_a_proof_has_one_command(self):
        for proof, said in (("TLA+", "`docs/specification/models/seats.tla`"), ("TLA+", "`docs/specification/models/`"), ("TLA+", "`docs/specification/models`"), ("TLA+", f"`{TLC}`, reads `seats.tla`"), ("TLA+", "normal tests are enough"), ("TLA+", TLC),
                            ("No proof", "`normal tests are enough`"), ("No proof", "normal tests are enough"), ("not needed", "`make test`"), ("-", "`make test`")):
            with self.subTest(proof=proof, said=said):
                self.fill({7: PARTS, 14: ANSWERS.replace(f"| seats | TLA+ | `{TLC}` |", f"| seats | {proof} | {said} |")}, **({} if self.doc.exists() else {"level": "technical"}))
                self.assertIn(f"14. Verification: seats has the proof “{proof}” without its one command in backticks", self.open())
                self.assertIn("“none” with the reason", self.open())
        for said in (TLC, "./prove", "tools/prove.sh", "cargo kani --harness seats", "java -jar \"/opt/tla tools/tla2tools.jar\" seats.tla"):
            with self.subTest(said=said):
                self.fill({7: PARTS, 14: ANSWERS.replace(f"`{TLC}`", f"`{said}` (two minutes)")})
                self.assertEqual((self.open(), spec.proofs(self.root)["seats"]), ("", [("TLA+", said)]))
        self.fill({7: PARTS, 14: ANSWERS + "\n| seats | Kani | `cargo kani` |"})  # the protocol by its model, and a function
        self.assertEqual((self.open(), spec.proofs(self.root)["seats"]), ("", [("TLA+", TLC), ("Kani", "cargo kani")]))

    def test_the_other_levels_and_older_documents_are_never_asked(self):
        for level, form in (("prototype", spec.FORM), ("standard", spec.FORM), ("technical", "<!-- overlord:form 2 -->"), ("technical", "")):
            with self.subTest(level=level, form=form):
                self.setUp()
                self.fill({14: "FR-1 and NFR-1."}, level=level)
                self.older(form)
                self.assertEqual((spec.parts(self.root), self.open()), (None, ""))
                self.assertNotIn("Proof", json.dumps(self.spec()))


class Design(only(test_v10.Design)):
    def test_the_approval_needs_them(self):
        self.fill(level="technical")
        self.spec(outcome="passed", markdown="Read.")
        saved = self.save()
        self.assertEqual(saved.get("step"), "2.6", saved)
        good = self.doc.read_text(encoding="utf-8")
        for text in (good.replace("| page | none | a mistake is seen at once |", ""), good.replace("| page | shows and books |", "| page | shows and books |\n| jobs | sends |")):
            self.doc.write_text(text, encoding="utf-8")
            self.assertIn("14. Verification needs the table", self.save()["error"])
            self.info.write_text(work._show(self.info.read_text(encoding="utf-8"), self.info, "".join(
                (self.root / "overlord/docs" / name).read_text(encoding="utf-8") for name in ("design-record.md", "roadmap.md"))), encoding="utf-8")
            self.assertIn("14. Verification needs the table", work.work("approve_design", path=self.info, approved=True)["error"])
        self.doc.write_text(good, encoding="utf-8")
        self.assertEqual(self.save()["step"], "2.6")
        self.assertEqual(work.work("approve_design", path=self.info, approved=True)["step"], "2.7")


class Proofs(only(test_v12.SpecifiedModule)):
    def setUp(self):
        super().setUp()
        self.spec(level="technical")
        self.fill({7: PARTS, 14: ANSWERS})
        self.model = self.root / "docs/specification/models/seats.tla"
        self.model.parent.mkdir(parents=True)
        self.model.write_text("one seat, one booking\n", encoding="utf-8")
        (self.root / "tlc.py").write_text("import sys\nsys.exit('two' in open(sys.argv[1]).read())\n", encoding="utf-8")
        self.write_test("# @spec FR-1, NFR-1\n")
        self.board = self.root / "overlord/docs/roadmap.md"

    def heading(self, parts):
        text = re.sub(r" \| parts: [^|\n]*", "", self.board.read_text(encoding="utf-8"))
        self.board.write_text(text.replace("covers: FR-1, NFR-1", f"covers: FR-1, NFR-1 | parts: {parts}"), encoding="utf-8")

    def check(self, command, *files, item="M1"):
        return work.work("check", path=self.info, command=command, files=files, kind="behavior", item=item)

    def red(self):
        self.check(["python3", "check_x.py"], "check_x.py", "main.py", item="M1.1.1")

    def test_a_model_passes_before_the_code(self):
        self.red()
        self.assertIn("does not say which parts of section 7 it builds: add “| parts: page”, or “| parts: none”", self.step())
        self.heading("seat")
        self.assertIn("section 7 has no part seat, which M1 builds", self.step())
        self.heading("none")
        self.assertTrue(self.step().startswith("Write least code"))
        self.heading("Seats, page")
        says = ("The proof of seats (TLA+) has not run. Run work.py check --id M1 --kind behavior --command=python3 --command=-m --command=tlc "
                "--command=docs/specification/models/seats.tla --file=docs/specification/models/seats.tla")
        self.assertIn(says, self.step())
        self.assertIn(says, work.work("gate", path=self.info, item="M1.1.1")["error"])
        words = TLC.split()
        self.assertIn("The proof reads docs/specification/models/seats.tla: include it in files.", self.check(words, "main.py")["error"])
        self.assertIn("Run an existing workspace check script", self.check([*words[:-1], "main.py"], "main.py")["error"])  # no proof that section 14 names
        self.model.write_text("two bookings\n", encoding="utf-8")
        self.assertFalse(self.check(words, "docs/specification/models")["passed"])
        self.assertIn("The proof of seats (TLA+) failed.", self.step())
        self.model.write_text("one booking\n", encoding="utf-8")
        self.assertTrue(self.check(words, "docs/specification/models")["passed"])
        self.assertTrue(self.step().startswith("Write least code"), self.step())
        self.model.write_text("one booking, changed\n", encoding="utf-8")
        self.assertIn("is older than docs/specification/models/seats.tla", self.step())

    def test_the_gate_of_the_module_waits_for_each_proof_of_its_parts(self):
        (self.root / "prove.py").write_text("import sys\nsys.exit('two' in open(sys.argv[1]).read())\n", encoding="utf-8")
        words = self.proof("Hypothesis", "python3 -m prove main.py")  # one that comes after the code
        self.red()
        self.assertTrue(self.step().startswith("Write least code"), self.step())
        (self.root / "main.py").write_text("# @spec FR-1\nprint(1)\n", encoding="utf-8")
        (self.root / "check_x.py").write_text("# @spec FR-1, NFR-1\n", encoding="utf-8")
        for item in ("M1.1.1", "M1.1"):
            self.check(["python3", "check_x.py"], "check_x.py", "main.py", item=item)
            self.assertNotIn("error", work.work("gate", path=self.info, item=item))
        for action in ("hunt", "document"):
            work.work(action, path=self.info, item="M1", outcome="passed" if action == "hunt" else "skipped", markdown="Nothing.")
        self.assertIn("The proof of seats (Hypothesis) has not run.", self.step())
        tests = lambda: self.check(["python3", "check_x.py"], "check_x.py", "main.py")  # noqa: E731
        gate = lambda: work.work("gate", path=self.info, item="M1").get("error", "")  # noqa: E731
        self.assertIn("The proof of seats (Hypothesis) has not run.", tests()["error"])  # said before the tests run
        self.assertTrue(self.check(words, "main.py")["passed"])
        self.assertNotIn("proof", self.step())
        self.assertTrue(tests()["passed"])
        (self.root / "main.py").write_text("# @spec FR-1\nprint(2)\n", encoding="utf-8")
        self.assertIn("is older than main.py", tests()["error"])
        self.check(words, "main.py")
        self.assertTrue(tests()["passed"])
        self.assertEqual(gate(), "")

    def proof(self, name, command):
        self.fill({7: PARTS, 14: ANSWERS.replace(f"| TLA+ | `{TLC}` |", f"| {name} | `{command}` |")})
        self.heading("seats")
        return work._proof_words(command)

    def test_a_tool_outside_of_the_project(self):
        with tempfile.TemporaryDirectory() as folder:
            jar = Path(folder).resolve() / "tla tools.py"
            jar.write_text((self.root / "tlc.py").read_text(encoding="utf-8").replace("argv[1]", "argv[-1]"), encoding="utf-8")
            (self.model.with_suffix(".cfg")).write_text("INIT Init\n", encoding="utf-8")
            words = self.proof("TLA+", f'python3 "{jar.as_posix()}" -config docs/specification/models/seats.cfg docs/specification/models/seats.tla')
            self.assertEqual(words[1], jar.as_posix())
            self.red()
            self.assertIn("The proof reads docs/specification/models/seats.cfg", self.check(words, "docs/specification/models/seats.tla")["error"])
            result = self.check(words, "docs/specification/models")
            self.assertTrue(result.get("passed"), result)
            self.assertTrue(self.step().startswith("Write least code"), self.step())

    def test_a_model_is_held_by_its_own_files(self):
        folder = self.model.parent
        self.model.write_text("---- MODULE seats ----\nEXTENDS Naturals, rows\n", encoding="utf-8")
        for name, text in (("rows.tla", "one\n"), ("seats.cfg", "INIT Init\n"), ("other.tla", "one\n")):
            (folder / name).write_text(text, encoding="utf-8")
        place = "docs/specification/models/"
        self.red()
        for command, needed in ((TLC, ("seats.tla", "seats.cfg", "rows.tla")), ("python3 -m tlc docs/specification/models/seats", ("seats.tla", "seats.cfg", "rows.tla")),
                                ("./prove.sh", ("other.tla", "rows.tla", "seats.tla", "seats.cfg"))):
            with self.subTest(command=command):
                self.proof("TLA+", command)
                self.assertEqual(sorted(re.findall(r"--file=(\S+?)[.,;]?(?= |$)", self.step())), sorted(place + name for name in needed))
                self.assertNotIn("code", self.step().partition("Run work.py check")[2])
        words = self.proof("TLA+", TLC)
        self.assertIn(f"{place}rows.tla", self.check(words, f"{place}seats.tla")["error"])
        self.assertTrue(self.check(words, "docs/specification/models", "main.py")["passed"])  # more than it needs
        for name in ("main.py", f"{place}other.tla"):
            (self.root / name).write_text("print(3)\n", encoding="utf-8")
            self.assertTrue(self.step().startswith("Write least code"), self.step())
        (folder / "rows.tla").write_text("one more\n", encoding="utf-8")
        self.assertIn(f"is older than {place}rows.tla", self.step())

    def test_a_proof_of_code_holds_for_the_code_of_its_module(self):
        (self.root / "kani.py").write_text("print('VERIFICATION:- SUCCESSFUL')\n", encoding="utf-8")
        (self.root / "notes.txt").write_text("notes\n", encoding="utf-8")
        (self.root / "src").mkdir(exist_ok=True)
        for name in ("a.rs", "b.rs", "page.ts"):
            (self.root / "src" / name).write_text("fn one() {}\n", encoding="utf-8")
        words = self.proof("Kani", "python3 -m kani")
        self.red()
        self.assertIn("include the .rs files that it proves", self.check(words, "notes.txt").get("error", ""))  # before any code is known
        (self.root / "check_x.py").write_text("# @spec FR-1, NFR-1\n", encoding="utf-8")
        self.assertTrue(self.check(["python3", "check_x.py"], "check_x.py", "src/a.rs", "src/page.ts", item="M1.1.1")["passed"])
        self.assertIn("The proof reads src/a.rs", self.check(words, "notes.txt").get("error", ""))
        waits = lambda: work._unproven(self.info, work._roadmap(self.info)[1], "M1")  # noqa: E731
        self.assertIn("--file=src/a.rs", waits())
        self.assertNotIn("page.ts", waits())
        self.assertTrue(self.check(words, "src/a.rs")["passed"])
        self.assertEqual(waits(), "")
        self.check(["python3", "check_x.py"], "check_x.py", "src/a.rs", "src/b.rs", "src/page.ts", item="M1.1")
        self.assertIn("The proof of seats (Kani) leaves out src/b.rs", waits())
        self.check(words, "src")
        self.assertEqual(waits(), "")
        (self.root / "src/b.rs").write_text("fn two() {}\n", encoding="utf-8")
        self.assertIn("is older than src/b.rs", waits())
        (self.root / "src/proofs.rs").write_text("#[kani::proof]\nfn holds() {}\n", encoding="utf-8")
        self.check(words, "src/a.rs", "src/b.rs")
        self.assertIn("The proof reads src/proofs.rs", self.check(words, "src/a.rs", "src/b.rs")["error"])
        (self.root / "seats.lean").write_text("theorem one : 1 = 1 := rfl\n", encoding="utf-8")
        self.assertIn("src/page.ts, seats.lean: include them", self.check(self.proof("Lean 4", "python3 -m lake build"), "src/a.rs", "src/b.rs")["error"])
        self.proof("Hypothesis", "python3 check_x.py")  # a command that is a test too: its evidence holds for the module's code
        self.assertTrue(self.check(["python3", "check_x.py"], "check_x.py", item="M1.1.1")["passed"])
        self.assertIn("leaves out src/a.rs, src/b.rs, src/page.ts", waits())

    def test_the_newest_result_counts_whatever_module_made_it(self):
        """M9 is a later module by its number, and its proof is the older one."""
        self.proof("Hypothesis", "python3 check_x.py")
        self.red()
        log = self.root / "overlord/docs/checks/M1.md"
        def record(number, passed, **when):
            return "\n\n<!-- overlord-check " + json.dumps({"id": f"a{number}", "passed": passed, "command": ["python3", "check_x.py"], "cwd": ".", "item": f"M{number}", "files": {"check_x.py": "0"}, **when}) + " -->\n"
        last = lambda: [c["id"] for c in work._checks(self.info) if c["id"][0] == "a"][-1]  # noqa: E731
        begun = log.read_text(encoding="utf-8")
        for nine, one, newest in (({"at": 5e9}, {"at": 6e9}, "a1"), ({"at": 6e9}, {"at": 5e9}, "a9"), ({"finished_at_ns": 5e18}, {"finished_at_ns": 6e18}, "a1"), ({"commit": "old"}, {"at": 6e9}, "a1"), ({"commit": "old"}, {"commit": "new"}, "a1"), ({"commit": "new"}, {"commit": "old"}, "a9")):
            with self.subTest(nine=nine, one=one), mock.patch.object(work, "_commit_times", lambda root, commits: {"old": 10, "new": 20}):
                log.write_text("# Checks\n" + record(1, True, **one), encoding="utf-8")
                log.with_name("M9.md").write_text("# Checks\n" + record(9, False, **nine), encoding="utf-8")
                self.assertEqual(last(), newest)
                self.assertEqual("failed" in work._unproven(self.info, work._roadmap(self.info)[1], "M1"), newest == "a9")
        log.write_text(begun, encoding="utf-8")
        log.with_name("M9.md").unlink()

    def test_git_says_when_a_commit_was_made(self):
        run = lambda *args, **env: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.root, check=True, capture_output=True, text=True, env={**os.environ, **env}).stdout.strip()  # noqa: E731
        run("init", "-q")
        run("commit", "-q", "--allow-empty", "-m", "One", GIT_COMMITTER_DATE="1700000000 +0000")
        head = run("rev-parse", "HEAD")[:12]
        self.assertEqual(work._commit_times(self.root, {head, "0123456789ab"}), {head: 1700000000, "0123456789ab": 0})

    def test_which_proofs_are_made_before_the_code(self):
        for proof, command, early in (("TLA+", "./prove", True), ("PlusCal", "./prove", True), ("model checked", "java -jar tla2tools.jar x.tla", True), ("Kani", "cargo kani", False),
                                      ("Hypothesis", "pytest tests/test_atlas.py", False), ("Lean 4", "lake build --wfail", False)):
            self.assertEqual(work._prover(proof, command.split())[0], early, proof)

    def test_a_command_from_windows(self):
        self.assertEqual(work._proof_words(r'py tools\tlc.py "C:\my tools\a.jar" docs\seats.tla'), ["py", r"tools\tlc.py", r"C:\my tools\a.jar", r"docs\seats.tla"])
        self.assertEqual(work._proof_words("a 'b c' #d"), ["a", "b c", "#d"])
        self.assertEqual(work._proof_words("don't"), ["don't"])

    def test_a_module_under_way_goes_on_as_it_began(self):
        self.red()
        log = self.root / "overlord/docs/checks/M1.md"
        log.write_text(re.sub(r'"overlord":"[\d.]+"', '"overlord":"0.16.0"', log.read_text(encoding="utf-8")), encoding="utf-8")
        self.assertTrue(self.step().startswith("Write least code"), self.step())
        self.assertEqual(work._unproven(self.info, work._roadmap(self.info)[1], "M1"), "")

    def test_the_brief_names_the_chapters_of_the_parts(self):
        self.heading("seats, page")
        for name in ("page.md", "rows.md", "other.md"):
            (self.root / "docs/specification" / name).write_text("# A chapter\n", encoding="utf-8")
        self.fill({7: PARTS.replace("(#8-data)", "(specification/rows.md)"), 14: ANSWERS})
        rm = work._roadmap(self.info)[1]
        self.assertEqual([doc.name for doc in spec.about(self.root, work._parts(rm.items["M1"]))], ["page.md", "rows.md"])
        set_cursor(self.info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan M1.")
        with mock.patch.object(roadmap, "position", return_value=("3.1", "M1", "Plan M1.")):
            brief = work._brief(self.info, {"step": "3.1", "status": "Active", "next_action": "Plan M1."})
        self.assertIn("- docs/specification.md\n- docs/specification/page.md\n- docs/specification/rows.md\n", brief)

    def test_what_is_left_of_a_module_keeps_its_parts(self):
        rm = roadmap.Roadmap.parse("# Roadmap\n\nVersion: 0.0.0\n\n### [ ] M1 A | depends: none | parts: seats\n- [ ] M1.1 F X\n\n## Backlog\n")
        self.assertEqual(roadmap._leftovers(rm, rm.items["M1"]).fields["parts"], "seats")

    def test_kani_without_a_harness_proves_nothing(self):
        said = "No proof harnesses (functions with #[kani::proof]) were found to verify."
        self.assertIn("no proof", work._ran_no_test(["cargo", "kani"], self.root, 0, said))
        self.assertEqual(work._ran_no_test(["cargo", "kani"], self.root, 0, "VERIFICATION:- SUCCESSFUL"), "")


class Readme(only(test_v12.SpecifiedModule)):
    def test_a_long_one_is_named_and_never_refused(self):
        rm = self.root / "overlord/docs/roadmap.md"
        rm.write_text(re.sub(r"- \[ \] (M1\.1.*)", r"- [x] \1", rm.read_text(encoding="utf-8")), encoding="utf-8")
        for words, more, named in ((390, "```\n" + "code and more " * 300 + "\n```\n| - | - |\n", False), (410, "", True)):
            with self.subTest(words=words), mock.patch.object(roadmap, "document"):
                (self.root / "README.md").write_text("word " * words + "\n\n" + more, encoding="utf-8")
                result = work.work("document", path=self.info, item="M1", files=["README.md"], outcome="passed")
                self.assertNotIn("error", result)
                self.assertEqual("README.md has 410 words, and about 300 are enough" in " ".join(result.get("hints", [])), named)
                self.assertNotIn("hints", work.work("document", path=self.info, item="M1", outcome="skipped", markdown="Nothing new."))


    def test_every_setting_is_explained(self):
        said = (REPO / "docs/settings.md").read_text(encoding="utf-8")
        for file in sorted((REPO / "overlord/_config").iterdir()):
            self.assertIn(f"(../overlord/_config/{file.name})", said)
        for name in ("limits", "branches", "affected", "pipeline"):
            for key in json.loads((REPO / f"overlord/_config/{name}.json").read_text(encoding="utf-8")):
                self.assertIn(f"`{key}`", said)

    def test_overlords_own_is_short(self):
        self.assertEqual(work._long_readme(REPO), {})


class Stack(unittest.TestCase):
    def test_the_defaults_and_their_words(self):
        path = REPO / "overlord/tooling/info.md"
        for needs, stack in ((["script"], "Python"), (["cli"], "Rust"), (["native"], "Rust"), (["web_ui", "backend_api", "relational_db"], "React, TypeScript, Tailwind CSS, FastAPI, PostgreSQL"),
                             (["desktop_ui", "local_db"], "Rust, Tauri, React, TypeScript, SQLite"), (["backend_heavy", "web_ui"], "React, TypeScript, Tailwind CSS, Rust")):
            self.assertEqual(work._propose_stack(path, needs), stack)
        self.assertTrue(ui_plan.visual_interface("", work._propose_stack(path, ["desktop_ui"])))
        words = (REPO / "overlord/2_architecture_and_planning/2_high_level_architecture/skills.md").read_text(encoding="utf-8")
        for need in work._stack_defaults(path):
            self.assertIn(f"`{need}`", words)


class NoGit(only(test_v15.Folder)):
    def at(self, step, new=True):
        self.write("overlord/tooling/info.md", re.sub(r"(?m)^- \[.\] New(?=\r?$)", f"- [{'x' if new else ' '}] New", self.read("overlord/tooling/info.md")))
        set_cursor(self.info, step, intake.STEPS[step][0] if step in intake.STEPS else f"overlord/{work.STEPS[step][0]}/skills.md", "Go on.")
        return intake.no_git(self.read("overlord/tooling/info.md"), self.info).get("no_git", "")

    def test_a_new_project_gets_a_repository_with_its_setup(self):
        self.install()
        self.assertEqual([self.at(step) for step in ("1.1", "1.3", "2.1", "2.6")], [""] * 4)
        self.assertIn("run `work.py first_commit`", self.at("2.7"))
        self.assertNotIn("Ask", self.at("2.7"))
        self.assertIn("Ask the user once", self.at("3.1"))  # one that goes on without: it may be meant
        with mock.patch.object(shutil, "which", return_value=None):
            self.assertIn("not installed", self.at("2.7"))
            self.assertEqual(self.at("3.1"), "")
        with mock.patch.object(Path, "home", return_value=self.root):  # everything private would be in it
            self.assertEqual(self.at("3.1"), "")
            self.assertIn("home folder", self.at("2.7"))
            self.assertIn("home folder", self.do("first_commit")["error"])
        self.assertFalse((self.root / ".git").exists())
        self.repository()
        self.assertEqual(self.at("2.7") + self.at("3.1"), "")

    def test_the_first_commit_holds_no_key_and_no_data_of_the_user(self):
        self.install()
        self.at("2.7")
        key = "api_key = 'k3Jd92Lm" + "x8Qp71Zr55Tt'\n"
        for name, text in (("main.py", "print(1)\n"), ("settings.py", key), (".env", "A=1\n"), (".env.example", "A=\n"), ("certs/server.key", "x"), ("shop.db", "x"), (".gitignore", self.read(".gitignore") + "dist/\n"), ("dist/a.js", "x")):
            self.write(name, text)
        mine = [".aws/credentials", ".env", ".env.local", ".netrc", ".ssh/config", "certs/server.key", "deploy/prod.env", "deploy/tls.PEM", "shop.db", *(f"data/{n}.sqlite" for n in range(9))]
        for name in mine + ["deploy/.env.sample", "docs/env.md", "src/site.env.js"]:
            self.write(name, "x")
        with mock.patch.dict(os.environ, self.WHO):
            self.assertIn("settings.py:1", self.do("first_commit")["error"])
            self.assertEqual(self.git("rev-list", "--all"), "")
            self.assertIn("run `work.py first_commit`", self.at("2.7"))  # a repository without a commit is none yet
            self.assertNotIn("Ask", self.at("3.1", new=False) + self.at("3.1"))
            self.assertIn("run `work.py first_commit`", self.at("3.1"))
            self.at("2.7")
            self.write("settings.py", "import os\n")
            result = self.ok("first_commit")
            self.assertEqual(sorted(result["not_committed"]), sorted(mine))
            self.assertLessEqual({"deploy/.env.sample", "docs/env.md", "src/site.env.js"}, self.in_commits())
            self.assertEqual((self.git("branch", "--show-current").strip(), len(result["committed"]) > 3), ("main", True))
            self.assertLessEqual({"main.py", "settings.py", ".env.example", ".gitignore"}, self.in_commits())
            self.assertFalse([name for name in self.in_commits() if name.startswith("overlord/") or name in (".env", "dist/a.js")])
            self.assertIn("has commits already", self.do("first_commit")["error"])
            self.git("checkout", "-q", "--orphan", "pages")  # a branch without a commit in a project that has some
            self.assertEqual(self.at("2.7"), "")
            self.assertIn("has commits already", self.do("first_commit")["error"])

    WHO = {f"GIT_{role}_{part}": "t@example.com" for role in ("AUTHOR", "COMMITTER") for part in ("NAME", "EMAIL")}

    def test_the_first_commit_leaves_large_files_and_other_repositories_open(self):
        self.install()
        self.at("2.7")
        self.write("main.py", "print(1)\n")
        self.write("model.bin", "x" * 2000)
        with mock.patch.dict(os.environ, self.WHO), mock.patch.object(work, "LARGE", 1000):
            for name in ("lib/begun", "lib/new"):
                self.write(f"{name}/a.py", "print(2)\n")
                self.git("init", "-q", name)
            self.git("-C", "lib/begun", "add", "-A")
            self.git("-C", "lib/begun", "commit", "-qm", "One")
            result = self.ok("first_commit")
        self.assertEqual(result["not_committed"], ["lib/begun/", "lib/new/", "model.bin"])
        self.assertIn("main.py", self.in_commits())
        self.assertFalse([name for name in self.in_commits() if name.startswith(("lib", "model"))])

    def test_a_first_commit_after_git_add(self):
        self.install()
        self.at("2.7")
        self.write(".gitignore", "node_modules/\n")
        self.git("init", "-q")
        self.git("add", "-A")
        with mock.patch.dict(os.environ, self.WHO):
            self.assertIn("git rm -r --cached overlord", self.do("first_commit")["error"])

    def test_the_first_commit_takes_overlord_along_only_when_somebody_chose_that(self):
        rules = {"new": "node_modules/\n", "their own": "/overlord/\nnode_modules/\n", "none": None}  # the setup wrote the file anew
        for chosen, holds, asks in (("", False, False), ("alone", False, False), ("team", True, False), ("on", True, False), ("before v0.17", False, True)):
            for name, rule in rules.items():
                with self.subTest(chosen=chosen, rules=name):
                    self.setUp()
                    self.install()
                    self.at("2.7")
                    if chosen == "before v0.17":
                        self.write("overlord/tooling/info.md", re.sub(r"(?m)^- Worked on:.*\n", "", self.read("overlord/tooling/info.md")))
                        update._marks(self.root, {update.ATTRIBUTES: True})[update.ATTRIBUTES]()  # as every update did then
                    elif chosen:
                        self.ok("in_git", chosen=chosen)
                    if chosen == "team":
                        self.write(".gitattributes", "* text=auto\n")
                    (self.root / ".gitignore").unlink(missing_ok=True)
                    if rule and not holds:
                        self.write(".gitignore", rule)
                    self.write("main.py", "print(1)\n")
                    with mock.patch.dict(os.environ, self.WHO):
                        if asks and name != "their own":
                            self.assertIn("No: work.py in_git --off", self.do("first_commit")["error"])
                            self.assertFalse((self.root / ".git").exists())
                            self.ok("in_git", chosen="team" if name == "none" else "off")
                        self.ok("first_commit")
                    self.assertEqual(bool([one for one in self.in_commits() if "overlord" in one]), holds or asks and name == "none", sorted(self.in_commits())[:9])
                    self.assertIn("main.py", self.in_commits())
                    if rule and not holds:
                        self.assertIn("node_modules/", self.read(".gitignore").splitlines())

    def test_a_home_folder_whose_settings_are_in_git_is_not_the_projects_repository(self):
        self.install()
        home = self.root.parent
        around = lambda *words: subprocess.run(["git", *words], cwd=home, check=True, capture_output=True, text=True).stdout  # noqa: E731
        (home / ".gitignore").write_text("*\n", encoding="utf-8")
        with mock.patch.dict(os.environ, self.WHO), mock.patch.object(Path, "home", return_value=home):
            around("init", "-q")
            around("add", "-f", ".gitignore")
            around("commit", "-qm", "My settings")
            self.assertIn("Ask the user once", self.at("3.1", new=False))
            self.assertIn("run `work.py first_commit`", self.at("2.7"))
            self.write("main.py", "print(1)\n")
            self.ok("first_commit")
            self.assertIn("main.py", self.in_commits())
            self.assertFalse([name for name in self.in_commits() if name.startswith("overlord/")])
            self.assertEqual((self.at("2.7"), around("log", "--format=%s").split("\n")[0]), ("", "My settings"))
            shutil.rmtree(self.root / ".git")
            around("add", "-f", "--", f"{self.root.name}/main.py")
            self.assertEqual(self.at("2.7"), "")  # this one holds the project too

    def test_a_folder_that_git_does_not_trust(self):
        self.install()
        self.write("empty", "")
        strange = {"GIT_TEST_ASSUME_DIFFERENT_OWNER": "1", "GIT_CONFIG_GLOBAL": str(self.root / "empty")}
        for made in (False, True):
            self.assertEqual("first_commit" in self.at("2.7"), not made)
            with mock.patch.dict(os.environ, strange):
                if made:
                    self.assertIn("`git config --global --add safe.directory ", self.at("2.7"))
                self.assertIn("does not trust", self.do("first_commit")["error"])  # also when it has just made the repository itself
                self.assertIn("`git config --global --add safe.directory ", self.at("2.7"))
            self.assertEqual("first_commit" in self.at("2.7"), not made)
            if not made:
                self.repository()

    def test_an_established_one_is_asked_about_until_the_user_says_no(self):
        self.install()
        self.assertEqual(self.at("1.1", new=False), "")
        self.assertIn("Ask the user once", self.at("1.2", new=False))
        self.assertIn("Ask the user once", self.do("resume")["no_git"])
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "user", "git": false}')
        self.assertEqual(self.at("1.2", new=False), "")
        self.assertNotIn("no_git", self.do("resume"))

    def test_the_versions_of_another_program_count(self):
        self.install()
        (self.root / ".hg").mkdir()
        self.assertEqual(self.at("2.7"), "")
        (self.root / ".hg").rmdir()
        (self.root.parent / ".git").mkdir()  # empty: no repository
        self.assertIn("first_commit", self.at("2.7"))


class Team(only(test_v15.Folder)):
    NEW = {"answer": "new", "purpose": "Seats for a theatre", "expected_step": "1.1"}

    def advance(self, **more):
        return intake.advance(info_path=self.info, **more)

    def field(self):
        return re.search(r"(?m)^- Worked on:(.*)$", self.read("overlord/tooling/info.md"))[1].strip()

    def test_it_is_asked_with_the_first_questions_and_once(self):
        for chosen, field, team in (("alone", "Alone", False), ("team", "In a team", True)):
            for answer in ("new", "established"):
                with self.subTest(chosen=chosen, answer=answer):
                    self.setUp()
                    self.repository()
                    self.install()
                    with mock.patch.object(intake, "left_out", side_effect=AssertionError):  # git is asked only when the answer counts
                        self.assertNotIn("ask_team", intake.resume(self.info))  # first what to build
                    self.assertIn("alone or in a team", self.advance(**(self.NEW if answer == "new" else {"answer": answer}))["ask_team"])
                    self.do("handoff", sender="claude-code", receiver="codex")
                    for asked in (self.do("resume"), self.do("status"), intake.resume(self.info)):  # the next model asks it, when the first one did not
                        self.assertIn("work.py in_git --alone or --team", asked["ask_team"])
                    result = self.do("in_git", chosen=chosen)
                    self.assertNotIn("error", result)
                    self.assertEqual((result["team"], result["overlord_in_git"], self.field()), (team, team, field))
                    with mock.patch.object(intake, "left_out", side_effect=AssertionError):
                        for said in (self.do("resume"), intake.resume(self.info)):
                            self.assertEqual((said.get("ask_team"), said["team"]), (None, team))
                    self.assertEqual(self.git("check-ignore", "overlord/agent.md", fails=team).strip(), "" if team else "overlord/agent.md")

    def test_nobody_is_asked_whose_commits_hold_overlord(self):
        self.repository()
        self.install(in_git=True)
        result = self.advance(**self.NEW)
        self.assertEqual((result.get("ask_team"), result["team"], self.field()), (None, True, ""))

    def test_the_answer_waits_for_the_repository(self):
        for chosen in ("team", "alone"):
            with self.subTest(chosen=chosen):
                self.setUp()
                self.install()
                self.assertIn("ask_team", self.advance(**self.NEW))
                result = self.do("in_git", chosen=chosen)
                self.assertEqual("no git repository yet" in result.get("next_action", ""), chosen == "team")
                self.repository()  # commits all that git does not leave out
                self.assertEqual("overlord/agent.md" in self.git("ls-files"), chosen == "team")
                said = self.do("resume")
                self.assertEqual((said["team"], said["overlord_in_git"], "ask_team" in said), (chosen == "team", chosen == "team", False))

    def test_an_info_without_its_heading_goes_on_as_before(self):
        self.repository()
        self.install()
        self.advance(**self.NEW)
        good = self.read("overlord/tooling/info.md")
        for bad in (good.replace("### Project Info", "### About the project"), good + "\n### Project Info\n\n- Name: again\n"):
            self.write("overlord/tooling/info.md", bad)
            for said in (self.do("resume"), self.do("status"), intake.resume(self.info)):
                self.assertFalse({"team", "ask_team"} & said.keys(), said)
                self.assertIn(said.get("error"), (None, "The status page could not be written."))  # as in v0.16.0
                self.assertTrue(said["step"])
            before = self.git("status", "--porcelain", "--ignored")
            self.assertIn("Project Info", self.do("in_git", chosen="team")["error"])
            self.assertEqual((self.read("overlord/tooling/info.md"), self.git("status", "--porcelain", "--ignored")), (bad, before))  # nothing half done

    def test_an_older_project_is_not_asked_and_can_say_it(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                self.setUp()
                self.repository()
                self.install()
                info = "overlord/tooling/info.md"
                self.write(info, self.read(info).replace("\r\n", "\n").replace("- Worked on:\n", "").replace("\n", newline))
                update.update(REPO, self.root)
                for said in (self.advance(**self.NEW), self.do("resume"), self.do("status")):
                    self.assertFalse({"team", "ask_team"} & said.keys())
                self.assertEqual(self.do("in_git", chosen="team", dry=True)["status"], "Preview")
                self.assertNotIn("Worked on", self.read(info))
                self.assertTrue(self.do("in_git", chosen="team")["team"])
                self.assertIn("- Reference documents:\n- Worked on: In a team\n\n## Resume Cursor", self.read(info).replace("\r\n", "\n"))


if __name__ == "__main__":
    unittest.main()
