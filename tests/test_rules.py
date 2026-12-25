"""What the user wants from now on: kept in one place, and in full in every step brief."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_v04  # noqa: E402
import work  # noqa: E402


class Rules(test_v04.V04):
    SAVED = {"step": "3.4", "status": "Active", "next_action": "Write a failing test for M1.1.1 at check_x.py and run check."}

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lessons = Path(folder.name) / "lessons.md"
        self.addCleanup(os.environ.__setitem__, "OVERLORD_LESSONS", os.environ["OVERLORD_LESSONS"])
        os.environ["OVERLORD_LESSONS"] = str(self.lessons)
        self.notes = self.docs / "session-notes.md"

    def rule(self, words, everywhere=False):
        return work.work("rule", path=self.info, markdown=words, chosen="everywhere" if everywhere else "")

    def brief(self, **saved):
        return work._step_brief(self.info, {**self.SAVED, **saved})

    def test_a_rule_goes_into_the_session_notes_once_and_into_the_brief_of_every_role(self):
        self.notes.write_text("# Session Notes\n\n## Rules from the user\n\n- Ask before a new library.\n\n## Working on this project\n\n- The tests need a database.\n", encoding="utf-8")
        self.assertEqual(self.rule("Prices are shown with two digits.")["rules"], 2)
        self.assertEqual(self.rule("Prices are shown with two digits.")["rules"], 2)
        self.assertEqual(self.notes.read_text(encoding="utf-8"), "# Session Notes\n\n## Rules from the user\n\n- Ask before a new library.\n- Prices are shown with two digits.\n\n"
                                                                 "## Working on this project\n\n- The tests need a database.\n")
        for step, action in (("3.1", "Plan module M1"), ("3.4", self.SAVED["next_action"]), ("3.4", "Write least code to make M1.1.1 pass"), ("3.6", "Hunt for bugs in module M1"), ("3.6", "Review module M1")):
            self.assertIn("## Rules from the user\n\n- Ask before a new library.\n- Prices are shown with two digits.\n\n## ", self.brief(step=step, next_action=action), action)
        self.rule("M1.1 is shown to me first.")
        self.assertEqual(self.brief(next_action="Write least code to make M1.1.1 pass").count("M1.1 is shown to me first."), 1)  # and not again among the notes on this module

    def test_a_rule_for_all_projects_is_no_lesson_and_newer_lessons_do_not_push_it_out(self):
        self.assertNotIn("error", self.rule("Money is never a float.", everywhere=True))
        for number in range(12):
            work.work("lesson", path=self.info, markdown=f"Lesson {number}.", to_step="3.4")
        brief = self.brief()
        self.assertIn("## Rules from the user\n\n- Money is never a float.\n\n## Lessons from earlier work\n\n- [3.4] Lesson 11.\n", brief)
        self.assertNotIn("Lesson 3.", brief)
        self.assertFalse(self.notes.is_file() and "Money" in self.notes.read_text(encoding="utf-8"))
        self.assertIn("without the project's name", self.rule(f"In {self.root.name} money is never a float.", everywhere=True)["error"])
        self.assertIn("one line", self.rule("First.\nSecond.")["error"])

    def test_notes_without_the_heading_get_it_before_their_first_section(self):
        self.notes.write_text("# Session Notes\n\nShort.\n\n## Open questions\n\n- Which bank?\n", encoding="utf-8")
        self.rule("Speak plainly.")
        self.assertEqual(self.notes.read_text(encoding="utf-8"), "# Session Notes\n\nShort.\n\n## Rules from the user\n\n- Speak plainly.\n\n## Open questions\n\n- Which bank?\n")
        self.notes.unlink()
        self.rule("Speak plainly.")
        self.assertEqual(self.notes.read_text(encoding="utf-8"), "# Session Notes\n\n## Rules from the user\n\n- Speak plainly.\n")

    def test_a_brief_that_was_written_before_the_rule_has_it_too(self):
        (self.docs / "step-brief.md").write_text(self.brief() + "The handoff said more.\n", encoding="utf-8")
        self.assertNotIn("## Rules", self.brief())
        for rules in (["Speak plainly."], ["Speak plainly.", "No new library."]):
            self.rule(rules[-1])
            self.assertIn("\n\n## Rules from the user\n\n" + "".join(f"- {one}\n" for one in rules) + "\n## ", brief := self.brief())
            self.assertIn("The handoff said more.", brief)
            (self.docs / "step-brief.md").write_text(brief, encoding="utf-8")

    def test_who_hunts_or_reviews_gets_the_rules_too(self):
        self.rule("Speak plainly.")
        self.assertEqual(work._review("", self.info, "M1", None, "", False, hunting=True)[2]["reviewer"]["rules"], ["- Speak plainly."])


if __name__ == "__main__":
    unittest.main()
