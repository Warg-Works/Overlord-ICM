"""A module gets at most `max_hunts` bug hunts. When the last one fails, what it found becomes a follow-up module and the module goes on,
unless 3.6-hunt waits for the user: then they choose, the follow-up module recommended."""
from pathlib import Path
import sys
import tempfile
import unittest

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
        self.assertIn("add a task for each bug", roadmap._unfixed(rm, rm.items["M1"])[2])

    def test_the_follow_up_module_is_planned_from_the_findings(self):
        rm, _ = hunts(board("auto"), 3)
        rm.items["M1"].fields.update(docs="d", inspected="i", gate="g", signoff="2026-12-21")
        rm.items["M1"].done = rm.items["M2"].done = True
        rm.items["M2"].fields.update(signoff="2026-12-21")
        step, item, said = roadmap.position(Roadmap.parse(rm.render()), [])
        self.assertEqual((step, item), ("3.1", "M3"))
        self.assertIn("overlord/docs/reviews/M1.md", said)


class User(unittest.TestCase):
    def test_the_user_chooses_with_the_follow_up_module_recommended(self):
        rm, choice = hunts(board("user"), 3, approved=True)
        self.assertEqual(choice, "")
        self.assertNotIn("M3", rm.items)
        said = roadmap._unfixed(rm, rm.items["M1"])[2]
        self.assertIn("Ask the user", said)
        self.assertLess(said.index("follow-up module"), said.index("one more hunt"))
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


for _name in [n for n in dir(Project) if n.startswith("test_") and n not in vars(Project)]:
    setattr(Project, _name, None)  # those of test_v12 run there


if __name__ == "__main__":
    unittest.main()
