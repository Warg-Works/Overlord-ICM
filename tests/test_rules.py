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

    def test_a_rule_of_this_project_alone_is_not_taken_back_everywhere(self):
        self.rule("Speak plainly.")
        for _ in ("without a file of lessons", "with one"):
            said = work.work("rule", path=self.info, markdown="Speak plainly.", chosen="everywhere", cancel=True)
            self.assertEqual(said["error"], "This rule holds in this project alone. Take it back without --everywhere.")
            self.lessons.write_text("# Lessons\n", encoding="utf-8")
        self.assertIn("There is no such rule", work.work("rule", path=self.info, markdown="Never.", chosen="everywhere", cancel=True)["error"])

    def test_a_byte_that_is_no_utf8_among_the_lessons_stays_and_blocks_nothing(self):
        self.lessons.write_bytes(b"# Lessons\r\n\r\n- Caf\xe9 first.\r\n- [user] Two digits.\r\n")
        self.assertIn("- Two digits.", self.brief())
        self.assertIn("lessons", work.work("lesson", path=self.info, markdown="Close files."))
        self.assertEqual(self.rule("Speak plainly.", everywhere=True)["rules"], ["- Two digits.", "- Speak plainly."])
        self.assertNotIn("error", work.work("rule", path=self.info, markdown="Two digits.", chosen="everywhere", cancel=True))
        self.assertEqual(self.lessons.read_bytes(), b"# Lessons\r\n\r\n- Caf\xe9 first.\r\n- Close files.\r\n- [user] Speak plainly.\r\n")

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
        inner, other = self.dev / "my shop", self.dev / "my-shop"
        for place in (inner, other):
            place.mkdir()
            workspace.make_workspace(place)
        self.ok("rule", self.dev, markdown="Speak plainly.")
        self.assertEqual(work._rules(inner / "overlord/tooling/info.md"), [])
        self.ok("rule", inner, markdown="Two digits.")
        self.assertEqual(work._rules(other / "overlord/tooling/info.md"), [])
        self.assertEqual(work._rules(inner / "overlord/tooling/info.md"), ["- Two digits."])

    def test_what_an_older_version_kept_for_a_folder_goes_on_unless_two_projects_share_it(self):
        inner, other = self.dev / "my shop", self.dev / "my-shop"
        inner.mkdir()
        workspace.make_workspace(inner)
        self.commit(self.dev, "A project within")
        old = self.dev / ".git/overlord-rules-my-shop.txt"
        old.write_text("+ Speak plainly.\n", encoding="utf-8")
        self.assertEqual(work._rules(inner / "overlord/tooling/info.md"), ["- Speak plainly."])
        self.assertFalse(old.exists())
        self.assertEqual(work._rules(inner / "overlord/tooling/info.md"), ["- Speak plainly."])
        other.mkdir()
        workspace.make_workspace(other)
        self.commit(self.dev, "Another")
        old.write_text("+ Whose is it?\n", encoding="utf-8")
        self.assertEqual([work._rules(one / "overlord/tooling/info.md") for one in (inner, other)], [["- Speak plainly."], []])


class OnSeveralComputers(InEveryFolder):
    """What git's folder keeps holds only until the notes on dev say the same. From then on they decide, on every computer."""

    def elsewhere(self, *rules):
        """Another computer changes the rules on dev, and this one gets it."""
        self.write(self.dev, "overlord/docs/session-notes.md", "# Session Notes\n\n## Rules from the user\n\n" + "".join(f"- {one}\n" for one in rules))
        self.commit(self.dev, "Notes")

    def kept(self):
        file = work._said_here(self.dev)
        return [row for row in file.read_text(encoding="utf-8").splitlines() if row[0] != "@"] if file.is_file() else []

    def test_a_rule_taken_back_on_another_computer_does_not_return(self):
        self.ok("rule", self.dev, markdown="Speak plainly.")
        self.assertEqual(self.kept(), ["+ Speak plainly."])
        self.commit(self.dev, "Notes")
        first = self.branch("M1")
        self.assertEqual(self.seen(first), ["- Speak plainly."])
        self.assertEqual(self.kept(), [])  # dev says so now
        self.elsewhere("Two digits.")
        for place in (self.dev, first):  # the notes of M1 still have the old one
            self.assertEqual(self.seen(place), ["- Two digits."], place.name)

    def test_nor_when_this_computer_slept_through_all_of_it(self):
        self.elsewhere("Two digits.")
        self.ok("rule", self.dev, markdown="Speak plainly.")
        self.ok("rule", self.dev, markdown="Two digits.", cancel=True)
        self.commit(self.dev, "Notes")
        self.elsewhere("Two digits.")  # the one is taken back, the other said again
        self.assertEqual(self.kept(), ["+ Speak plainly.", "- Two digits."])
        self.assertEqual(self.seen(self.dev), ["- Two digits."])
        self.assertEqual(self.kept(), [])

    def test_what_is_said_again_here_holds_although_dev_took_it_back_before(self):
        self.elsewhere("Speak plainly.")
        first = self.branch("M1")
        self.elsewhere()
        self.ok("rule", first, markdown="Speak plainly.")
        self.assertEqual([self.seen(place) for place in (first, self.dev)], [["- Speak plainly."]] * 2)

    def test_the_lines_of_version_0_23_are_settled_too(self):
        self.elsewhere("Speak plainly.", "Two digits.", "Third.")
        self.elsewhere("Two digits.", "Third.")
        (self.dev / ".git/overlord-rules.txt").write_text("+ Speak plainly.\n+ Two digits.\n- Third.\n+ New.\n- Old.\n", encoding="utf-8")
        self.write(self.dev, "overlord/docs/session-notes.md", "# Session Notes\n\n## Rules from the user\n\n- Two digits.\n")  # as v0.23.0 took the third one out
        self.assertEqual(self.seen(self.dev), ["- Two digits.", "- New."])
        self.assertEqual(self.kept(), ["- Third.", "+ New."])

    def test_a_rule_taken_back_leaves_the_notes_of_the_branch_that_has_it(self):
        self.commit(self.dev, "Set up")
        first, second = self.branch("M1"), self.branch("M2")
        self.ok("rule", first, markdown="Speak plainly.")
        self.commit(first, "Notes")
        self.ok("rule", second, markdown="Speak plainly.", cancel=True)
        for place in (self.dev, first, second):
            self.assertEqual(self.seen(place), [], place.name)
        self.assertEqual(self.kept(), ["- Speak plainly."])  # dev never had it, but M1 would bring it
        self.build("M1")
        self.assertNotIn("Speak plainly.", self.read("overlord/docs/session-notes.md", first))
        self.assertEqual([self.seen(place) for place in (self.dev, first)], [[], []])
        self.assertEqual(self.kept(), [])

    def test_what_is_said_again_holds_although_a_folder_here_takes_it_out_of_dev(self):
        self.elsewhere("Speak plainly.")
        first, second = self.branch("M1"), self.branch("M2")
        self.ok("rule", first, markdown="Speak plainly.", cancel=True)
        self.commit(first, "Notes")
        self.ok("rule", second, markdown="Speak plainly.")
        for _ in range(2):
            self.assertEqual([self.seen(place) for place in (self.dev, first, second)], [["- Speak plainly."]] * 3)
        self.build("M1")
        self.assertIn("## Rules from the user\n\n- Speak plainly.\n", self.read("overlord/docs/session-notes.md", first))
        self.finish("M1")
        self.merge("M1")
        self.assertEqual([self.seen(place) for place in (self.dev, first, second)], [["- Speak plainly."]] * 3)
        self.assertEqual(self.kept(), [])

    def test_a_rule_that_another_computer_said_again_survives_the_update_from_0_23(self):
        """v0.23.0 kept “- rule” without the state of dev that it was said to."""
        self.elsewhere("Speak plainly.")
        self.elsewhere()
        self.elsewhere("Speak plainly.")
        (self.dev / ".git/overlord-rules.txt").write_text("+ Speak plainly.\n- Speak plainly.\n", encoding="utf-8")
        first = self.branch("M1")
        self.assertEqual(self.seen(first), ["- Speak plainly."])
        self.build("M1")
        self.assertIn("Speak plainly.", self.read("overlord/docs/session-notes.md", first))

    def test_also_when_dev_never_took_it_out(self):
        """Said and taken back here before a commit, and said by another computer since."""
        self.elsewhere("Speak plainly.")
        (self.dev / ".git/overlord-rules.txt").write_text("+ Speak plainly.\n- Speak plainly.\n", encoding="utf-8")
        self.assertEqual(self.seen(self.branch("M1")), ["- Speak plainly."])
        self.assertEqual(self.kept(), [])

    def again(self):
        """M1 takes a rule back, passes its last gate and is committed. Then the user says it again in the folder of M2."""
        self.elsewhere("Speak plainly.")
        first, second = self.branch("M1"), self.branch("M2")
        self.ok("rule", first, markdown="Speak plainly.", cancel=True)
        self.build("M1")
        self.finish("M1")
        self.assertNotIn("Speak plainly.", self.read("overlord/docs/session-notes.md", first))
        self.assertIn("The notes on m1-one say otherwise: run work.py merge there before it goes into dev.", self.ok("rule", second, markdown="Speak plainly.")["next_action"])
        return first, second

    def test_said_again_after_the_last_gate_of_a_module_it_comes_back_with_its_merge(self):
        for dev_moved in (True, False):
            with self.subTest(dev_moved=dev_moved):
                first, second = self.again()
                if dev_moved:
                    self.write(self.dev, "src/more.py", "D = 4\n")
                    self.commit(self.dev, "More")
                r = self.merge("M1")
                self.assertIn("committed", r)
                self.assertIn("Speak plainly.", self.read("overlord/docs/session-notes.md"))
                self.assertEqual([self.seen(place) for place in (self.dev, first, second)], [["- Speak plainly."]] * 3)
                self.assertEqual(self.kept(), [])
            self.doCleanups()
            self.setUp()

    def test_a_branch_whose_notes_git_does_not_know_yet_merges(self):
        """As after install with only .gitignore committed. Nobody ever said a rule."""
        notes = "overlord/docs/session-notes.md"
        self.git(self.dev, "rm", "-q", "--cached", notes)
        self.git(self.dev, "commit", "-qm", "Without the notes")
        self.git(self.dev, "switch", "-q", "-c", "m1-one")
        hook = self.dev / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho not today >&2\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        for _ in range(2):  # each time with the reason
            with self.assertRaisesRegex(ValueError, "Git said: not today$"):
                self.do("merge", self.dev)
            self.assertEqual(self.git(self.dev, "status", "--porcelain", "--", notes), f"?? {notes}\n")
        hook.unlink()
        r = self.ok("merge", self.dev)
        self.assertEqual((r["merged"], "committed" in r), ("", True))
        self.assertEqual(self.git(self.dev, "show", "--name-only", "--format=", "HEAD").split(), [notes])
        self.assertNotIn("committed", self.ok("merge", self.dev))

    def test_a_hook_that_refuses_the_rules_keeps_the_branch_out_of_dev(self):
        first, _ = self.again()
        hook = self.dev / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho not today >&2\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        before = self.git(first, "rev-parse", "HEAD")
        for words in ("^Git did not commit overlord/docs/session-notes.md, where the user's rules stand. Repair that, commit this file, then run work.py merge again. Git said: not today$",
                      "^Commit overlord/docs/session-notes.md first. If git refuses that, its answer says what to repair.$"):
            with self.assertRaisesRegex(ValueError, words):
                self.do("merge", first)
        self.assertEqual(self.git(first, "rev-parse", "HEAD"), before)
        self.assertIn("Speak plainly.", self.read("overlord/docs/session-notes.md", first))
        hook.unlink()
        self.git(first, "commit", "-qam", "Notes")
        self.assertIn("may go into dev", self.ok("merge", first)["next_action"])

    def test_taken_back_in_the_folder_of_dev_and_said_again_elsewhere_before_the_commit(self):
        self.elsewhere("Speak plainly.")
        first = self.branch("M1")
        self.ok("rule", self.dev, markdown="Speak plainly.", cancel=True)
        self.assertNotIn("say otherwise", self.ok("rule", first, markdown="Speak plainly.")["next_action"])
        self.assertEqual(self.git(self.dev, "status", "--porcelain"), "")
        self.assertEqual([self.seen(place) for place in (self.dev, first)], [["- Speak plainly."]] * 2)
        self.ok("rule", self.dev, markdown="New.")
        self.ok("rule", first, markdown="New.", cancel=True)
        self.assertEqual(self.git(self.dev, "status", "--porcelain"), "")

    def test_the_same_when_dev_is_open_in_a_folder_of_its_own(self):
        self.elsewhere("Speak plainly.")
        first, own = self.branch("M1"), self.base / "project-dev"
        self.git(self.dev, "switch", "-q", "main")
        self.git(self.dev, "worktree", "add", "-q", str(own), "dev")
        self.ok("rule", own, markdown="Speak plainly.", cancel=True)
        self.assertNotIn("Speak plainly.", self.read("overlord/docs/session-notes.md", own))
        self.assertNotIn("say otherwise", self.ok("rule", first, markdown="Speak plainly.")["next_action"])
        self.assertEqual(self.git(own, "status", "--porcelain"), "")
        self.assertEqual([self.seen(place) for place in (own, first)], [["- Speak plainly."]] * 2)
        self.ok("rule", own, markdown="New.")
        self.ok("rule", first, markdown="New.", cancel=True)
        self.assertEqual(self.git(own, "status", "--porcelain"), "")

    def test_a_finished_branch_that_was_squashed_into_dev_says_nothing_any_more(self):
        self.elsewhere("Speak plainly.")
        first, second = self.branch("M1"), self.branch("M2")
        self.ok("rule", first, markdown="Speak plainly.", cancel=True)
        self.commit(first, "Notes")
        self.assertIn("The notes on m1-one say otherwise", self.ok("rule", second, markdown="Speak plainly.")["next_action"])
        self.ok("rule", second, markdown="Speak plainly.", cancel=True)
        self.git(self.dev, "merge", "-q", "--squash", "m1-one")
        self.commit(self.dev, "M1, squashed")
        self.assertNotIn("say otherwise", self.ok("rule", second, markdown="Speak plainly.")["next_action"])
        self.assertEqual([self.seen(place) for place in (self.dev, first, second)], [["- Speak plainly."]] * 3)
        self.commit(second, "Notes")
        self.ok("merge", second)  # brings dev in, and the rule back
        self.bring("M2")
        self.assertIn("Speak plainly.", self.read("overlord/docs/session-notes.md"))
        self.assertEqual([self.seen(place) for place in (self.dev, first)], [["- Speak plainly."]] * 2)
        self.elsewhere()  # another computer takes it back
        self.assertEqual(self.seen(self.dev), [])

    def test_a_rule_taken_back_in_the_folder_of_a_module_changes_no_file_that_dev_is_merged_into(self):
        self.elsewhere("Speak plainly.")
        first = self.branch("M1")
        self.ok("rule", first, markdown="Speak plainly.", cancel=True)
        self.assertEqual(self.git(self.dev, "status", "--porcelain"), "")
        self.assertEqual([self.seen(place) for place in (self.dev, first)], [[], []])
        self.build("M1")
        self.finish("M1")
        self.merge("M1")
        self.assertNotIn("Speak plainly.", self.read("overlord/docs/session-notes.md"))
        self.assertEqual((self.seen(self.dev), self.kept()), ([], []))

    def test_said_again_on_a_branch_that_had_it_before_dev_took_it_out(self):
        self.elsewhere("Speak plainly.")
        first = self.branch("M1")
        self.elsewhere()
        self.ok("rule", first, markdown="Speak plainly.")
        self.ok("merge", first)
        self.bring("M1")
        self.assertEqual((self.seen(self.dev), self.kept()), (["- Speak plainly."], []))
        self.assertIn("Speak plainly.", self.read("overlord/docs/session-notes.md"))

    def test_the_server_knows_more_than_the_dev_of_this_computer(self):
        self.elsewhere("Speak plainly.")
        self.git(self.dev, "switch", "-q", "-c", "there")
        self.elsewhere("Two digits.")
        self.git(self.dev, "update-ref", "refs/remotes/origin/dev", "there")
        self.git(self.dev, "switch", "-q", "dev")
        self.assertEqual(self.seen(self.dev), ["- Two digits."])

    def test_a_byte_that_is_no_utf8_blocks_nothing(self):
        (self.dev / ".git/overlord-rules.txt").write_bytes(b"+ Speak plainly.\n+ Caf\xe9.\n")
        self.assertEqual(self.seen(self.dev), ["- Speak plainly.", "- Caf\ufffd."])


for _name in [n for n in dir(InEveryFolder) if n.startswith("test_")]:
    setattr(OnSeveralComputers, _name, None)  # they run above


if __name__ == "__main__":
    unittest.main()
