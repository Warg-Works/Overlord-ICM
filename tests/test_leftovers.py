"""A module gets at most `max_hunts` bug hunts. When the last one fails, what it found becomes a follow-up module and the module goes on,
unless 3.6-hunt waits for the user: then they choose, the follow-up module recommended."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import choices  # noqa: E402
import limits  # noqa: E402
import roadmap  # noqa: E402
from roadmap import GateError, Roadmap  # noqa: E402
import test_v12  # noqa: E402
import work  # noqa: E402

BOARD = ("# Roadmap\n\nVersion: 0.0.0\n\n## Milestone A One\n\nLists.\n\n### [ ] M1 {title} | depends: none\n- [x] M1.1 F X | gate: g\n"
         "  - [x] M1.1.1 T Y | test: t.py | red: a | green: b\n### [ ] M2 Other | depends: none\n\n## Milestone B Two\n\nMore.\n\n## Backlog\n")


def board(approval, title="Lists", **chosen):
    rm = Roadmap.parse(BOARD.format(title=title))
    rm.approvals = {"3.6-hunt": approval}
    rm.limits = {**limits.DEFAULTS, **chosen}
    return rm


def fixed(rm):
    """Somebody added a task for what the last hunt found."""
    n = sum(1 for i in rm.items.values() if i.kind == "task") + 1
    again = Roadmap.parse(rm.render().replace("### [ ] M2", f"- [x] M1.{n} F Fix: it | gate: g\n  - [x] M1.{n}.1 T Z | test: t.py | red: a | green: b\n### [ ] M2"))
    again.approvals, again.limits = rm.approvals, rm.limits
    return again


def hunts(rm, times, approved=False):
    choice = ""
    for n in range(times):
        if n:
            rm = fixed(rm)
        choice = roadmap.hunt(rm, "M1", "failed", today="2026-12-21", approved=approved and n >= 2)
    return rm, choice


class Setting(unittest.TestCase):
    def test_max_hunts_is_a_limit(self):
        self.assertEqual(limits.DEFAULTS["max_hunts"], 3)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "overlord/_config").mkdir(parents=True)
            for bad in (0, 11, "3"):
                (Path(folder) / limits.FILE).write_text(f'{{"max_hunts": {bad if not isinstance(bad, str) else chr(34) + bad + chr(34)}}}', encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "max_hunts"):
                    limits.read(folder)

    def test_the_settings_say_how_the_two_hunt_limits_go_together(self):
        said = (Path(__file__).resolve().parents[1] / "docs/settings.md").read_text(encoding="utf-8")
        self.assertIn("`max_hunts`", said)


class Auto(unittest.TestCase):
    def test_the_last_failed_hunt_makes_a_follow_up_module(self):
        for approval, title in (("auto", "Lists"), ("risky", "Store the data"), ("risky", "Lists")):
            with self.subTest(approval=approval, title=title):
                rm, choice = hunts(board(approval, title), 3, approved=title != "Lists")  # risky asks at failed_hunts for a risky module, as before
                self.assertIn("M3 M1 leftovers", choice)
                one, new = rm.items["M1"], rm.items["M3"]
                self.assertEqual((new.title, new.fields), ("M1 leftovers", {"depends": "M1", "findings": "overlord/docs/reviews/M1.md"}))
                self.assertEqual(one.fields["leftovers"], "M3")
                self.assertTrue(roadmap.hunted(rm, one))
                again = Roadmap.parse(rm.render())  # it stands in the roadmap, at the end of the module's milestone
                self.assertEqual([m.id for m in again.modules()], ["M1", "M2", "M3"])
                self.assertLess(rm.render().index("### [ ] M3 M1 leftovers | depends: M1"), rm.render().index("## Milestone B"))
                again.approvals, again.limits = rm.approvals, rm.limits
                step, item, said = roadmap.position(again, [])
                self.assertEqual((step, item), ("3.6", "M1"))
                self.assertIn("Document module M1", said)  # it goes on: documents, its tests once more at the gate, review, signoff

    def test_below_the_last_hunt_it_fixes_and_hunts_again(self):
        rm, _ = hunts(board("auto"), 2)
        self.assertNotIn("M3", rm.items)
        self.assertIn("add a task for each defect", roadmap._unfixed(rm, rm.items["M1"])[2])

    def test_the_follow_up_module_is_planned_from_the_findings(self):
        rm, _ = hunts(board("auto"), 3)
        rm.items["M1"].fields.update(docs="d", inspected="i", gate="g", signoff="2026-12-21")
        rm.items["M1"].done = rm.items["M2"].done = True
        rm.items["M2"].fields.update(signoff="2026-12-21")
        step, item, said = roadmap.position(Roadmap.parse(rm.render()), [])
        self.assertEqual((step, item), ("3.1", "M3"))
        self.assertIn("overlord/docs/reviews/M1.md", said)
        self.assertNotIn("rule behind", said)

    def test_a_follow_up_of_a_follow_up_begins_with_the_rule_behind_both(self):
        text = BOARD.format(title="Lists").replace("### [ ] M2 Other | depends: none\n", "### [ ] M2 M1 leftovers | depends: M1 | findings: overlord/docs/reviews/M1.md | leftovers: M3 | signoff: 2026-12-22\n"
                                                   "### [ ] M3 M2 leftovers | depends: M2 | findings: overlord/docs/reviews/M2.md\n")
        rm = Roadmap.parse(text.replace("| depends: none\n- [x]", "| depends: none | leftovers: M2 | signoff: 2026-12-21\n- [x]"))
        said = roadmap._develop(rm, [], [], rm.items["M3"])[2]
        for part in ("overlord/docs/reviews/M2.md", "overlord/docs/reviews/M1.md", "rule behind", "has not seen your plan", "M3.md", "deviate --id M3"):
            self.assertIn(part, said)


class Urgent(unittest.TestCase):
    """A module that uses or changes what such a finding touches waits for its repair. No other does."""

    def placed(self, *others, urgent=True, holds=(), later=""):
        rm = board("auto")
        text = rm.render().replace("### [ ] M2 Other | depends: none\n", "".join(f"### {line}\n" for line in others)).replace("More.\n", f"More.\n{later}")
        rm = Roadmap.parse(text)
        rm.approvals, rm.limits = {"3.6-hunt": "auto"}, {**limits.DEFAULTS, "max_hunts": 1}
        self.choice = roadmap.hunt(rm, "M1", "failed", today="2026-12-21", urgent=urgent, holds=holds)
        again = Roadmap.parse(rm.render())
        self.assertEqual([m.id for m in again.modules() if roadmap._depends(again, m)], [])  # nothing waits for a module that comes later
        return {m.id: m.fields.get("depends") for m in again.modules()}

    BOARD = ("[ ] M2 Looks | depends: none", "[ ] M3 Report | depends: M1", "[ ] M4 Export | depends: M2, M3", "[ ] M5 Help | depends: M2")

    def test_it_comes_before_the_first_module_that_uses_what_is_wrong(self):
        found = self.placed(*self.BOARD, holds=["M4"])
        self.assertEqual(list(found.items()), [("M1", "none"), ("M2", "none"), ("M3", "M1"), ("M6", "M1"), ("M4", "M2, M3, M6"), ("M5", "M2")])
        self.assertIn("M6 M1 leftovers before M4, which uses what it touches", self.choice)
        self.assertEqual(self.placed("[ ] M2 Looks | depends: none", holds=["M2"])["M2"], "M3")  # it changes it, and named nothing that it builds on

    def test_what_nobody_uses_is_repaired_before_the_milestone_goes_into_main(self):
        for urgent in (True, False):
            found = self.placed(*self.BOARD, urgent=urgent)
            self.assertEqual(list(found.items()), [("M1", "none"), ("M2", "none"), ("M3", "M1"), ("M4", "M2, M3"), ("M5", "M2"), ("M6", "M1")])
            self.assertIn("M6 M1 leftovers, to be done before its milestone goes into main", self.choice)

    def test_the_report_has_to_say_whom_an_urgent_finding_holds_up(self):
        with self.assertRaisesRegex(GateError, r"`Holds up: M3` or `Holds up: none`: only they wait for the repair\. These build on M1: M3 Report, M4 Export$"):
            self.placed(*self.BOARD, holds=None)
        with self.assertRaisesRegex(GateError, "names M9, which is no module"):
            self.placed(*self.BOARD, holds=["M3", "M9"])
        self.assertEqual(list(self.placed("[ ] M2 Help | depends: none", holds=None)), ["M1", "M2", "M3"])  # nobody can wait

    def test_a_module_of_a_later_milestone_can_wait_for_it_too(self):
        found = self.placed("[ ] M2 Help | depends: none", holds=["M3"], later="\n### [ ] M3 Report | depends: M1\n")
        self.assertEqual(list(found.items()), [("M1", "none"), ("M2", "none"), ("M4", "M1"), ("M3", "M1, M4")])

    def test_one_that_has_begun_is_not_interrupted(self):
        found = self.placed("[ ] M2 Report | depends: M1\n- [x] M2.1 F X | gate: g\n  - [x] M2.1.1 T Y | test: u.py | red: a | green: b", "[ ] M3 Export | depends: M2", holds=["M2", "M3"])
        self.assertEqual(list(found.items()), [("M1", "none"), ("M2", "M1"), ("M4", "M1"), ("M3", "M2, M4")])

    def test_one_that_is_built_in_parallel_has_begun_on_its_own_branch(self):
        rm = board("auto")
        rm.limits["max_hunts"] = 1
        there = Roadmap.parse(rm.render().replace("### [ ] M2 Other | depends: none\n", "### [ ] M2 Other | depends: none\n- [x] M2.1 F X | gate: g\n  - [x] M2.1.1 T Y | test: u.py | red: a | green: b\n"))
        self.assertEqual([m.id for m in roadmap.can_wait(rm, rm.items["M1"])], ["M2"])
        rm.others = lambda: {"M2": there}
        self.assertEqual(roadmap.can_wait(rm, rm.items["M1"]), [])
        roadmap.hunt(rm, "M1", "failed", today="2026-12-25", urgent=True, holds=["M2"])
        self.assertEqual(rm.items["M2"].fields["depends"], "none")


class Main(unittest.TestCase):
    """What a follow-up module repairs is in dev already: dev goes into main after it."""
    TEXT = ("# Roadmap\n\nVersion: 0.1.0-2\nReleased: 0.0.0\n\n## Milestone A One\n\n### [x] M1 Lists | depends: none | leftovers: M3 | signoff: 2026-12-21\n"
            "### [ ] M3 M1 leftovers | depends: M1 | findings: overlord/docs/reviews/M1.md\n\n## Milestone B Two\n\n### [x] M2 Send | depends: M1 | signoff: 2026-12-21\n\n"
            "## Milestone C Three\n\n### [ ] M4 M2 leftovers | depends: M2 | findings: overlord/docs/reviews/M2.md\n\n## Backlog\n")

    def merges(self, text, now="dev"):
        with mock.patch.object(work, "_lines", lambda root: (now, "main", "dev", ["dev"], ["dev"])), mock.patch.object(work, "_inside", lambda *_: False), \
                mock.patch.object(work, "_due", lambda *_: None), mock.patch.object(work, "_open", lambda root: ["x"]), tempfile.TemporaryDirectory() as root:
            rm = Roadmap.parse(text)
            return work._open_merge(Path(root), rm), work._merges(Path(root), rm, complete=True).get("merge", "")

    def test_it_holds_back_the_merge_into_main_in_every_milestone_that_has_begun(self):
        self.assertEqual([m.id for m in roadmap.before_main(Roadmap.parse(self.TEXT))], ["M3"])  # M4: the user moved it to later
        self.assertEqual(self.merges(self.TEXT), ("", "dev goes into main only after M3 M1 leftovers, which repairs what a last quality check found."))
        said = self.merges(self.TEXT, "m2-send")[1]
        self.assertIn("m2-send into dev", said)
        self.assertNotIn("dev into main", said)
        self.assertTrue(said.endswith("dev goes into main only after M3 M1 leftovers, which repairs what a last quality check found."), said)

    def test_when_it_is_done_the_milestone_goes_into_main(self):
        done = self.TEXT.replace("[ ] M3 M1 leftovers | depends: M1", "[x] M3 M1 leftovers | depends: M1 | signoff: 2026-12-22")
        self.assertEqual(roadmap.before_main(Roadmap.parse(done)), [])
        one, other = self.merges(done)
        self.assertIn("dev into main", one)
        self.assertIn("dev into main", other)


class User(unittest.TestCase):
    def test_the_user_chooses_with_the_follow_up_module_recommended(self):
        rm, choice = hunts(board("user"), 3, approved=True)
        self.assertEqual(choice, "")
        self.assertNotIn("M3", rm.items)
        said = roadmap._unfixed(rm, rm.items["M1"])[2]
        self.assertIn("Ask the user", said)
        self.assertLess(said.index("follow-up module"), said.index("one more quality check"))
        self.assertIn("Recommended: a follow-up module", said)
        with self.assertRaises(GateError):
            roadmap.hunt(rm, "M1", "passed", today="2026-12-21")  # not without the user
        roadmap.hunt(rm, "M1", "passed", today="2026-12-21", approved=True)  # their choice: the follow-up module
        self.assertEqual(rm.items["M1"].fields["leftovers"], "M3")
        self.assertIn("M3", rm.items)

    def test_one_more_hunt_after_fixes_is_a_hunt(self):
        rm, _ = hunts(board("user"), 3, approved=True)
        rm = fixed(rm)
        roadmap.hunt(rm, "M1", "passed", today="2026-12-21", approved=True)
        self.assertNotIn("M3", rm.items)
        self.assertNotIn("leftovers", rm.items["M1"].fields)


class Project(test_v12.Finish):
    def test_on_auto_the_third_failed_hunt_moves_on(self):
        work.work("assign", path=self.info, approvals=["3.6-hunt=auto"])
        self.fail_twice()
        self.add("- [ ] M1.3 F Fix: two\n  - [ ] M1.3.1 T Two | test: check_x.py\n")
        self.build("M1.3.1", "M1.3")
        r = self.hunt("failed", "main.py:3 is wrong")
        self.assertEqual((r.get("error"), r["step"]), (None, "3.6"), r)
        self.assertIn("Document module M1", r["next_action"])
        self.assertIn("### [ ] M2 M1 leftovers | depends: M1 | findings: overlord/docs/reviews/M1.md", self.roadmap())
        self.assertIn("main.py:3 is wrong", (self.docs / "reviews/M1.md").read_text(encoding="utf-8"))
        self.assertIn("follow-up module M2", (self.root / choices.FILE).read_text(encoding="utf-8"))

    def test_what_the_modules_check_finds_red_is_repaired_also_when_no_hunt_is_left(self):
        self.last_hunt("auto", "main.py:3 is wrong")
        self.assertTrue(self.document()["next_action"].startswith("Run `work.py check --id M1`"))
        self.write("check_x.py", test_v12.test_v09.FAIL)
        self.check("M1")
        for approval in ("auto", "user"):  # 3.6-hunt decides about hunts alone
            work.work("assign", path=self.info, approvals=[f"3.6-hunt={approval}"])
            said = work.work("resume", path=self.info)
            self.assertEqual((said["step"], said["assigned"]["key"]), ("3.6", "3.6-test"))
            self.assertTrue(said["next_action"].startswith("Repair what the last check of M1 found red, without a question: no limit on quality checks counts here. Then run `work.py check --id M1`"), said["next_action"])
        self.write("check_x.py", test_v12.test_v09.PASS)
        self.assertTrue(self.check("M1")["next_action"].startswith("Run `work.py check --id M1`"))
        self.assertNotIn("error", self.gate("M1"))

    def last_hunt(self, approval, found):
        """The third hunt fails, with a module after this one that builds on it."""
        work.work("assign", path=self.info, approvals=[f"3.6-hunt={approval}"])
        self.fail_twice()
        self.add("- [ ] M1.3 F Fix: two\n  - [ ] M1.3.1 T Two | test: check_x.py\n")
        self.build("M1.3.1", "M1.3")
        board = self.docs / "roadmap.md"
        board.write_text(self.roadmap().replace("## Backlog", "### [ ] M2 Report | depends: M1\n### [ ] M3 Help | depends: none\n\n## Backlog"), encoding="utf-8")
        return self.hunt("failed", found, approved=approval == "user")

    def order(self):
        return [m.id for m in work._roadmap(self.info)[1].modules()]

    def test_the_hunter_marks_what_must_not_wait_and_for_whom(self):
        before = self.last_hunt("auto", "- Urgent: main.py:3 writes the old sum over the new one\n- Backlog: main.py:9 is slow")
        self.assertIn("These build on M1: M2 Report", before["error"])
        self.assertEqual(self.order(), ["M1", "M2", "M3"])  # nothing was recorded
        self.assertNotIn("writes the old sum", (self.docs / "reviews/M1.md").read_text(encoding="utf-8"))
        self.assertIn("They are M2 Report, M3 Help.", self.hunt()["reviewer"]["later"])
        self.assertNotIn("error", self.hunt("failed", "- Urgent: main.py:3 writes the old sum over the new one.\n  Holds up: M2.\n- Urgent: main.py:5 forgets a line. Holds up: none\n- Backlog: M3 is slow"))
        self.assertEqual(self.order(), ["M1", "M4", "M2", "M3"])
        self.assertIn("### [ ] M2 Report | depends: M1, M4\n### [ ] M3 Help | depends: none\n", self.roadmap())

    def test_the_names_can_go_on_in_the_next_line_and_end_with_the_list(self):
        self.last_hunt("auto", "- Urgent: main.py:3 writes the old sum over the new one. (Holds up: M2 (its\n  table),\n  and `M3`, not M1.)")
        self.assertIn("### [ ] M2 Report | depends: M1, M4\n### [ ] M3 Help | depends: M4\n", self.roadmap())

    def test_the_names_can_have_their_titles_as_in_the_brief(self):
        self.last_hunt("auto", "- Urgent: main.py:3 writes the old sum over the new one. Holds up: M2 Report, M3 Help. Nothing else reads it.")
        self.assertIn("### [ ] M2 Report | depends: M1, M4\n### [ ] M3 Help | depends: M4\n", self.roadmap())

    def test_a_module_that_no_finding_touches_goes_on_and_the_status_says_what_main_waits_for(self):
        self.last_hunt("auto", "- Urgent: main.py:3 writes the old sum over the new one. Holds up: none")
        self.assertEqual(self.order(), ["M1", "M2", "M3", "M4"])
        self.assertIn("### [ ] M2 Report | depends: M1\n", self.roadmap())
        status = work.work("status", path=self.info)
        self.assertEqual(status["before_main"], [{"module": "M4", "title": "M1 leftovers", "findings": "overlord/docs/reviews/M1.md"}])
        self.assertEqual([(m["id"], m.get("before_main")) for m in status["dashboard"]["milestones"][0]["modules"]], [("M1", None), ("M2", None), ("M3", None), ("M4", True)])

    def test_only_the_last_hunt_asks_whom_a_finding_holds_up(self):
        self.features()
        board = self.docs / "roadmap.md"
        board.write_text(self.roadmap().replace("## Backlog", "### [ ] M2 Report | depends: M1\n\n## Backlog"), encoding="utf-8")
        self.assertNotIn("later", self.hunt()["reviewer"])
        self.assertNotIn("error", self.hunt("failed", "- Urgent: main.py:3 writes the old sum over the new one"))
        self.assertNotIn("before_main", work.work("status", path=self.info))

    def test_the_mark_holds_when_the_user_chooses_the_follow_up_module_later(self):
        self.last_hunt("user", "- Urgent: main.py:3 writes the old sum over the new one. Holds up: M2")
        self.assertEqual(self.order(), ["M1", "M2", "M3"])
        log = self.docs / "reviews/M1.md"
        log.write_text(log.read_text(encoding="utf-8").replace(": quality check, failed\n", ": bug hunt, failed\n"), encoding="utf-8")  # as before v0.25.0
        self.hunt("passed", "The user wants it so.", approved=True)
        self.assertEqual(self.order(), ["M1", "M4", "M2", "M3"])

    def test_without_the_mark_it_waits(self):
        self.last_hunt("auto", "main.py:3 is wrong")
        self.assertEqual(self.order(), ["M1", "M2", "M3", "M4"])


for _name in [n for n in dir(Project) if n.startswith("test_") and n not in vars(Project)]:
    setattr(Project, _name, None)  # those of test_v12 run there


if __name__ == "__main__":
    unittest.main()
