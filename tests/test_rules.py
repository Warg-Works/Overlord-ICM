"""What the user wants from now on: kept in one place, and in full in every step brief."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_merging  # noqa: E402
import test_v04  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402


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
        for _ in "twice":
            self.assertEqual(self.rule("Prices are shown with two digits.")["rules"], ["- Ask before a new library.", "- Prices are shown with two digits."])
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

    def test_the_notes_keep_how_their_lines_end(self):
        for end in ("\n", "\r\n"):
            for notes in ("# Session Notes\n\n## Rules from the user", "# Session Notes\n\n## Rules from the user\n\n## Open questions\n\n- Which bank?\n"):
                with self.subTest(end=end, notes=notes):
                    self.notes.write_bytes(notes.replace("\n", end).encode())
                    self.assertEqual(self.rule("Speak plainly.").get("rules"), ["- Speak plainly."])
                    left = notes.partition("## Open")[2]
                    self.assertEqual(self.notes.read_bytes().decode(), ("# Session Notes\n\n## Rules from the user\n\n- Speak plainly.\n" + (left and f"\n## Open{left}")).replace("\n", end))

    def test_a_rule_can_be_taken_back(self):
        self.notes.write_text("# Session Notes\n\n## Rules from the user\n\n- Speak plainly.\n  Also in messages.\n- Two digits.\n\n## Open questions\n", encoding="utf-8")
        self.rule("Money is never a float.", everywhere=True)
        back = lambda words, chosen="": work.work("rule", path=self.info, markdown=words, chosen=chosen, cancel=True)  # noqa: E731
        self.assertEqual(back("- Speak plainly.")["rules"], ["- Two digits.", "- Money is never a float."])
        self.assertEqual(self.notes.read_text(encoding="utf-8"), "# Session Notes\n\n## Rules from the user\n\n- Two digits.\n\n## Open questions\n")
        self.assertIn("--everywhere", back("Money is never a float.")["error"])
        self.assertIn("- Two digits.", back("Three digits.")["error"])
        self.assertEqual(back("Money is never a float.", "everywhere")["rules"], ["- Two digits."])
        self.assertNotIn("float", self.lessons.read_text(encoding="utf-8"))

    def test_resume_gives_the_rules_where_there_is_no_brief(self):
        self.rule("Speak plainly.")
        self.rule("Money is never a float.", everywhere=True)
        self.assertNotIn("rules", work.work("resume", path=self.info))  # its brief has them
        for step, folder in (("2.1", "1_user_flows"), ("2.5", "5_ui_and_ux"), ("2.7", "7_set_up_project")):
            workspace.set_cursor(self.info, step, f"overlord/2_architecture_and_planning/{folder}/skills.md", "Go on.")
            self.assertEqual(work.work("resume", path=self.info)["rules"], ["- Speak plainly.", "- Money is never a float."], step)
        self.notes.write_bytes(b"\xff" + self.notes.read_bytes())  # saved by an editor in another encoding: nobody is kept from going on
        self.assertEqual(work.work("resume", path=self.info)["rules"], ["- Speak plainly.", "- Money is never a float."])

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


class InEveryFolder(test_merging.Worktrees):
    """A rule holds for the whole project, whatever folder or branch it is said in."""

    def setUp(self):
        super().setUp()
        before = os.environ["OVERLORD_LESSONS"]
        self.addCleanup(os.environ.__setitem__, "OVERLORD_LESSONS", before)
        os.environ["OVERLORD_LESSONS"] = str(self.base / "lessons.md")

    def seen(self, place):
        """The rules that a brief and a hunter get there."""
        path = place / "overlord/tooling/info.md"
        brief = work._step_brief(path, {"step": "3.4", "status": "Active", "next_action": "Write least code"})
        hunter = work._review("", path, "M1", None, "", False, hunting=True)[2]["reviewer"].get("rules", [])
        self.assertEqual([line for line in brief.partition("## Rules from the user\n\n")[2].partition("\n\n")[0].splitlines()], hunter)
        return hunter

    def test_a_rule_reaches_every_folder_from_every_folder(self):
        first = self.branch("M1")
        self.ok("rule", self.dev, markdown="Said in the project.")
        self.assertEqual(self.ok("rule", self.dev, markdown="--force is never used.")["rules"][-1], "- --force is never used.")
        self.ok("rule", self.dev, markdown="--force is never used.", cancel=True)
        second = self.branch("M2")
        self.ok("rule", second, markdown="Said in the second.")
        for place in (self.dev, first, second):
            self.assertEqual(sorted(self.seen(place)), ["- Said in the project.", "- Said in the second."], place.name)
        self.ok("rule", first, markdown="Said in the project.", cancel=True)
        for place in (self.dev, first, second):
            self.assertEqual(self.seen(place), ["- Said in the second."], place.name)
        self.ok("rule", second, markdown="Said in the project.")
        self.assertEqual(sorted(self.seen(first)), ["- Said in the project.", "- Said in the second."])

    def test_a_line_written_by_hand_in_the_projects_folder_counts_too(self):
        first = self.branch("M1")
        self.write(self.dev, "overlord/docs/session-notes.md", "# Session Notes\n\n## Rules from the user\n\n- Written by hand.\n")
        self.assertEqual(self.seen(first), ["- Written by hand."])

    def test_a_rule_holds_on_a_branch_that_does_not_have_it_yet(self):
        self.git(self.dev, "switch", "-q", "-c", "m1-print")
        said = self.ok("rule", self.dev, markdown="Speak plainly.")
        self.assertIn("Commit overlord/docs/session-notes.md", said["next_action"])
        self.commit(self.dev, "Notes")
        self.git(self.dev, "switch", "-q", "-c", "m2-scan", "dev")
        self.assertEqual(self.seen(self.dev), ["- Speak plainly."])
        self.assertEqual(self.git(self.dev, "status", "--porcelain"), "")

    def test_two_projects_in_one_repository_keep_their_rules_apart(self):
        inner = self.dev / "shop"
        inner.mkdir()
        workspace.make_workspace(inner)
        self.ok("rule", self.dev, markdown="Speak plainly.")
        self.assertEqual(work._rules(inner / "overlord/tooling/info.md"), [])


if __name__ == "__main__":
    unittest.main()
