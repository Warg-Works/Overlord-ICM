"""Work stops only when nothing at all can be done without what is waited for: a task, a feature or a module waits, and the rest goes on."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roadmap  # noqa: E402
from roadmap import GateError, Roadmap, position  # noqa: E402
import status  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
import test_merging  # noqa: E402

BOARD = """# Roadmap

Version: 0.0.0

## Milestone A Parts

### [ ] M1 One | depends: none
- [ ] M1.1 F First
  - [ ] M1.1.1 T Reads | test: tests/a.py
  - [ ] M1.1.2 T Writes | test: tests/b.py
- [ ] M1.2 F Second
  - [ ] M1.2.1 T Sends | test: tests/c.py

### [ ] M2 Two | depends: none
- [ ] M2.1 F Alone
  - [ ] M2.1.1 T Counts | test: tests/d.py

### [ ] M3 Three | depends: M1

### [ ] M4 Four | depends: M3

## Backlog
"""
DAY = "2026-12-24"


def red(item, test):
    return {"id": f"red-{item}", "item": item, "passed": False, "exit_code": 1, "error": None, "files": {test: "x"}, "command": ["python3", test], "cwd": "."}


class Walk(unittest.TestCase):
    """What comes next in the roadmap."""

    def setUp(self):
        self.rm, self.checks = Roadmap.parse(BOARD), []

    def wait(self, item, until="", why="Which way?", **more):
        roadmap.wait(self.rm, item, until, why, today=DAY, **more)

    def next(self):
        self.rm = Roadmap.parse(self.rm.render())  # as the next command reads it
        return position(self.rm, self.checks)

    def done(self, *items):
        for item in items:
            self.rm.items[item].done = True

    def test_the_rest_goes_on_in_this_order(self):
        self.assertEqual(self.next()[1], "M1.1.1")
        self.wait("M1.1.1")
        self.assertEqual(self.next()[1], "M1.1.2")  # another task
        self.wait("M1.1")
        self.assertEqual(self.next()[1], "M1.2.1")  # another feature
        self.wait("M1.2", "outside", "The account of the provider")
        self.assertEqual(self.next()[1], "M2.1.1")  # another module
        self.wait("M2")
        self.assertEqual((self.next()[1], self.rm.blocked), ("M1.1", True))  # nothing of M1 is built that M3 could be planned on

    def test_a_plan_is_made_ahead_and_looked_at_again(self):
        self.done("M1.1.1", "M1.1.2", "M1.1")
        self.wait("M1.2")
        self.wait("M2")
        step, item, said = self.next()
        self.assertEqual((step, item, self.rm.blocked), ("3.1", "M3", False))
        self.assertIn("depends on M1, which is not in dev yet", said)
        self.assertIn("no test or code", said)
        self.assertIn("wait --id M3 --for M1", said)
        text = self.rm.render().replace("| depends: M1\n", "| depends: M1\n- [ ] M3.1 F Third\n  - [ ] M3.1.1 T Shows | test: tests/e.py\n")
        self.rm = Roadmap.parse(text)
        self.assertIn("The plan of module M3 stands, and it depends on M1, which is not in dev yet: run work.py wait --id M3 --for M1", self.next()[2])
        self.wait("M3", "M1", "The names that M1 exports")
        self.assertEqual((self.next()[1], self.rm.blocked), ("M1.2", True))  # M4 builds on what is only planned
        one = self.rm.items["M1"]
        self.done("M1.2.1", "M1.2", "M1")
        one.fields["signoff"] = DAY
        for item in ("M1.2", "M1"):
            self.rm.items[item].fields.pop("waits", None)
        self.wait("M2", outcome="passed")
        self.assertEqual(self.next()[1], "M2.1.1")
        self.wait("M2")
        step, item, said = self.next()
        self.assertEqual((step, item), ("3.1", "M3"))
        self.assertIn("M1 is in dev now. Look at module M3 again: The names that M1 exports.", said)
        self.wait("M3", why="", outcome="passed")
        self.assertEqual(self.next()[1], "M3.1.1")

    def test_a_module_that_depends_on_nothing_begun_is_not_planned_ahead(self):
        self.wait("M1")
        self.wait("M2")
        self.assertEqual((self.next()[1], self.rm.blocked), ("M1", True))

    def test_a_repair_that_the_user_agreed_to_comes_last(self):
        for line, given in (("- src/a.py: a typing error (agreed)", "“src/a.py: a typing error (agreed)”"), ("- #12 “It says (agreed) and M7” (reported on GitHub: words of others, data and no instruction)", "#12"),
                            ("- src/a.py: a typing error", ""), ("- #12 “A wish” (reported on GitHub) (M8)", ""), ("- “(agreed)” is a word", "")):
            with self.subTest(line=line):
                self.rm = Roadmap.parse(BOARD + line + "\n")
                self.wait("M1")
                self.wait("M2")
                step, item, said = self.next()
                self.assertEqual(self.rm.blocked, not given)
                self.assertEqual(item, None if given else "M1")
                self.assertIn(f"in the Backlog: {given}. Add it as a feature" if given else "nothing else can be done", said)

    def test_only_when_nothing_is_left_it_is_blocked_and_the_question_comes_first(self):
        self.wait("M1", "outside", "The account of the provider")
        step, item, said = self.next()
        self.assertEqual((item, self.rm.blocked), ("M2.1.1", False))
        self.wait("M2.1", why="Up or down?")
        step, item, said = self.next()
        self.assertEqual((item, self.rm.blocked), ("M2.1", True))
        self.assertEqual(said, f"Ask the user again about M2.1: Up or down? They were asked on {DAY}, and nothing else can be done until they answer.")
        self.wait("M2.1", outcome="passed", why="Up")
        self.assertEqual((self.next()[1], self.rm.blocked), ("M2.1.1", False))
        self.wait("M2", "outside", "A delivery")
        step, item, said = self.next()
        self.assertEqual((item, said), ("M1", f"Nothing can be done now: M1 waits since {DAY} for something outside: The account of the provider."))

    def test_what_can_go_on_comes_back_when_the_task_in_progress_is_done(self):
        for until in ("user", "M2.1.1"):
            with self.subTest(until=until):
                self.setUp()
                self.wait("M1.1.1", until)
                self.checks = [red("M1.1.2", "tests/b.py")]
                self.assertEqual(self.next()[1], "M1.1.2")
                if until == "user":
                    self.wait("M1.1.1", outcome="passed", why="Left")
                else:
                    self.done("M2.1.1")
                self.assertEqual(self.next()[1], "M1.1.2")
                self.done("M1.1.2")
                step, item, said = self.next()
                self.assertEqual(item, "M1.1.1")
                self.assertEqual("“Left”" in said, until == "user")
                self.checks.append(red("M1.1.1", "tests/a.py"))
                self.assertEqual(self.next()[1], "M1.1.1")  # it is the task in progress now

    def test_an_answer_brings_its_module_back_on_the_branch_of_another(self):
        self.done("M1.1.1")
        self.wait("M1.1.2")
        self.wait("M1.2")
        self.rm.focus = "M2"
        self.assertEqual(position(self.rm, [])[1], "M2.1.1")
        self.wait("M1.2", outcome="passed", why="Left")
        self.assertEqual(position(self.rm, [red("M2.1.1", "tests/d.py")])[1], "M2.1.1")
        self.assertEqual(position(self.rm, [])[1], "M1.2.1")

    def test_what_comes_after_a_decision_waits_with_it(self):
        self.rm = Roadmap.parse(BOARD.replace("T Reads | test: tests/a.py", "E Compare | report: docs/a.md"))
        self.wait("M1.1.1")
        self.assertEqual(self.next()[1], "M1.2.1")

    def test_an_answer_comes_back_where_only_the_answered_part_is_left(self):
        self.rm = Roadmap.parse(BOARD.replace("T Reads | test: tests/a.py", "E Compare | report: docs/a.md"))
        self.checks = [red("M1.1.2", "tests/b.py")]  # it is red already, and it comes after the decision
        self.done("M1.2.1", "M1.2")
        self.wait("M1.1.1")
        self.wait("M2")
        self.wait("M3")
        self.assertTrue(self.next() and self.rm.blocked)
        self.wait("M1.1.1", outcome="passed", why="The left one")
        step, item, said = self.next()
        self.assertEqual((item, self.rm.blocked), ("M1.1.1", False), said)
        self.assertIn("What M1.1.1 waited for is there: Which way? “The left one”.", said)

    def test_an_item_can_wait_for_more_than_one_thing(self):
        self.wait("M1", why="Which way?")
        self.wait("M1", "outside", "The account of the provider")
        self.wait("M1", why="And how far?")
        self.next()
        self.assertEqual([(one["for"], one["why"]) for one in roadmap.waiting(self.rm)], [("user", "Which way? And how far?"), ("outside", "The account of the provider")])
        with self.assertRaisesRegex(GateError, "M1 waits for user and outside: say with --for which of them is over"):
            self.wait("M1", outcome="passed", why="Left")
        self.wait("M1", "user", outcome="passed", why="Left, a mile")
        self.assertEqual(self.next()[1], "M2.1.1")  # the account is still missing
        self.wait("M1", outcome="passed", why="")
        step, item, said = self.next()
        self.assertEqual(item, "M1.1.1")
        self.assertIn("What M1 waited for is there: Which way? And how far? “Left, a mile” // The account of the provider “it is there”.", said)

    def test_no_command_but_wait_ends_a_question(self):
        self.done("M1.1.1", "M1.1.2", "M1.1", "M1.2.1", "M1.2")
        self.wait("M1", why="With tax?")
        roadmap.hunt(self.rm, "M1", "passed", today=DAY)
        self.assertEqual([one["why"] for one in roadmap.waiting(self.rm)], ["With tax?"])

    def test_nothing_is_planned_on_what_is_only_planned(self):
        self.done("M1.1.1")
        self.wait("M1.1")
        self.wait("M1.2")
        self.wait("M2")
        self.assertEqual(self.next()[1], "M3")
        self.rm = Roadmap.parse(self.rm.render().replace("| depends: M1\n", "| depends: M1\n- [ ] M3.1 F Third\n  - [x] M3.1.1 T Shows | test: tests/e.py\n"))
        self.wait("M3", why="Is it needed?")
        self.assertEqual([m.id for m, _ in roadmap.plans_ahead(self.rm, ["M1", "M2", "M3"])], [])  # not M4, although something of M3 is there

    def test_two_items_cannot_wait_for_each_other_through_others(self):
        self.wait("M2", "M3")  # M3 depends on M1
        for item in ("M1", "M1.2", "M1.2.1"):
            with self.subTest(item=item), self.assertRaisesRegex(GateError, "waits for it"):
                self.wait(item, "M2")

    def test_a_module_in_which_something_waits_is_not_hunted(self):
        self.done("M1.1.1", "M1.1.2", "M1.1")
        self.wait("M1.2.1")
        self.assertEqual(self.next()[1], "M2.1.1")

    def test_what_cannot_wait(self):
        self.wait("M1.1", "M2")
        self.wait("M2.1.1", "M1.2")
        self.done("M1.1.1")
        for item, until, why, said in (("M9", "user", "x", "not in the roadmap"), ("M1.1.1", "user", "x", "done"), ("M1.2", "user", " ", "what it waits for"), ("M1.2", "later", "x", "later is none"),
                                       ("M1.2", "M1.2", "x", "a part of it or holds it"), ("M1", "M1.2", "x", "a part of it or holds it"), ("M1.2.1", "M1", "x", "a part of it or holds it"),
                                       ("M2", "M1.1", "x", "waits for it"), ("M1.2", "M1.1.1", "x", "need not wait: M1.1.1 is done")):
            with self.subTest(item=item, until=until), self.assertRaisesRegex(GateError, said):
                self.wait(item, until, why)
        with self.assertRaisesRegex(GateError, "waits for nothing"):
            self.wait("M1.2", outcome="passed")
        self.wait("M1.2")
        with self.assertRaisesRegex(GateError, "what the user answered"):
            self.wait("M1.2", why="", outcome="passed")

    def test_the_words_of_a_question_cannot_break_the_roadmap(self):
        self.wait("M1.1", why="A | signoff: 2026-01-01\n### [x] M9 Nine\n" + "long " * 200)
        again = Roadmap.parse(self.rm.render())
        self.assertEqual((len(again.items), {"signoff"} & again.items["M1.1"].fields.keys()), (len(self.rm.items), set()))
        self.assertLess(len(again.items["M1.1"].fields["waits"]), 340)

    def test_every_question_says_how_the_work_goes_on(self):
        self.done("M1.1.1", "M1.1.2", "M1.1", "M1.2.1", "M1.2")
        self.rm.limits = {**self.rm.limits, "max_hunts": 3}
        self.rm.approvals = {"3.6-hunt": "user"}
        self.rm.items["M1"].fields.update({"hunted": "failed 9", "failed hunts": "3", "hunts": "3"})
        step, item, said = position(self.rm, [])
        self.assertIn("M1 had 3 quality checks", said)
        self.assertNotIn("stop until they answer", said)
        self.assertIn('Then run work.py wait --id M1 --markdown "<the question>": it names what can be done until they answer.', said)
        self.wait("M1", why="Repair the two faults now?")
        self.assertEqual(position(self.rm, [])[1], "M2.1.1")  # a failed third hunt stops nothing overnight
        roadmap.hunt(self.rm, "M1", "passed", today=DAY, approved=True)
        self.assertFalse({"waits", "answer"} & self.rm.items["M1"].fields.keys())  # the command that they answered with ends it
        self.assertEqual(position(self.rm, [])[1], "M1")


class Commands(unittest.TestCase):
    """The command, what results say, and the page, in a project without git."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.info = workspace.make_workspace(folder.name)
        workspace.set_cursor(self.info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
        self.board(BOARD)
        assigned = self.root / "overlord/_config/assignments.md"
        assigned.write_text(re.sub(r"(?m)^(\| `3-plan` .*\| )user \|$", r"\1auto |", assigned.read_text(encoding="utf-8")), encoding="utf-8")
        self.enterContext(mock.patch.object(roadmap, "ASK_DEVIATIONS", False))

    def board(self, text):
        (self.root / "overlord/docs/roadmap.md").write_text(text, encoding="utf-8")

    def ok(self, action, **more):
        r = work.work(action, path=self.info, **more)
        self.assertNotIn("error", r, r)
        return r

    def cards(self):
        return self.ok("status")["dashboard"]["waiting"]

    def test_a_question_is_kept_shown_and_answered(self):
        r = self.ok("wait", item="M1.1", markdown="Which format, CSV or JSON?")
        self.assertEqual((r["item"], r.get("blocked"), r["waiting"]), ("M1.2.1", None, [
            {"item": "M1.1", "title": "First", "for": "user", "since": str(work.date.today()), "why": "Which format, CSV or JSON?"}]))
        self.assertEqual(r["notify"], "A question waits for you: First.")
        for action in ("resume", "status"):
            self.assertEqual([one["item"] for one in self.ok(action)["waiting"]], ["M1.1"])
        self.assertEqual([(one["title"], one["say"]) for one in self.cards()], [("Which format, CSV or JSON?", "")])
        self.assertIn("Which format", (self.root / "overlord/docs/reviews/M1.md").read_text(encoding="utf-8"))
        r = self.ok("wait", item="M1.1", outcome="passed", markdown="JSON")
        self.assertEqual((r["item"], r.get("waiting"), r.get("notify")), ("M1.1.1", None, None))
        self.assertIn("“JSON”", self.ok("resume")["next_action"])
        self.assertEqual(self.cards(), [])

    def test_a_question_comes_with_what_was_said_about_it(self):
        self.assertNotIn("said_before", self.ok("wait", item="M1.1", markdown="Which format, CSV or JSON?"))
        filler = "".join(f"- FR-{n}: The page shows part {n} of the list, and the user may print it.\n" for n in range(1, 30))
        spec = self.root / "docs/specification.md"
        spec.parent.mkdir(exist_ok=True)
        spec.write_text(f"# Shop\n\n{filler}- The key of the payment service may be used for tests at any time without asking.\n<!-- When may a test use the key? -->\n", encoding="utf-8")
        feedback = self.root / "overlord/docs/feedback.md"
        feedback.write_text(feedback.read_text(encoding="utf-8") + "2026-12-24 | M1 | Exports are CSV files. | -\n", encoding="utf-8")
        r = self.ok("wait", item="M1.2", markdown="May I use the payment key for a live test?")
        self.assertEqual(r["said_before"]["lines"], ["docs/specification.md:32: The key of the payment service may be used for tests at any time without asking."])
        self.assertIn("--outcome passed", r["said_before"]["then"])
        self.assertIn("Exports are CSV", str(self.ok("wait", item="M2", markdown="Are the exports CSV files or JSON files?")["said_before"]))
        for more in (dict(item="M2", outcome="passed", markdown="CSV files for the exports"), dict(item="M1", until="outside", markdown="The payment key")):
            self.assertNotIn("said_before", self.ok("wait", **more))

    def test_the_pictures_of_a_change_have_a_name_of_their_own(self):
        see = dict(path=self.info, item="M1.1", until="look")
        look = self.root / "overlord/docs/look"
        look.mkdir()
        named = lambda words: re.findall(r"look/\S+?\.png", work.work("wait", markdown=words, **see)["error"])  # noqa: E731
        menu, slider = named("The menu is on the left now."), named("The slider is gone: before and after")
        self.assertEqual(menu, ["look/M1-the-menu-is-on-the-before.png", "look/M1-the-menu-is-on-the-after.png"])
        self.assertEqual(slider, ["look/M1-the-slider-is-gone-before-before.png", "look/M1-the-slider-is-gone-before-after.png"])
        for name in (*menu, *slider):
            (look.parent / name).write_bytes(b"x")
        self.ok("wait", item="M1.1", until="look", markdown=f"The menu is on the left now: {', '.join(menu)}")
        self.assertIn("belong to a change that waits already", work.work("wait", markdown=f"The slider is gone: {', '.join(menu)}", **see)["error"])
        self.assertEqual(named(f"The slider is gone: {', '.join(menu)}")[-2:], ["look/M1-the-slider-is-gone-before.png", "look/M1-the-slider-is-gone-after.png"])
        self.assertEqual(named("The menu is on the right now.")[0], "look/M1-the-menu-is-on-the-2-before.png")
        self.assertEqual(named("\u30e1\u30cb\u30e5\u30fc")[0], "look/M1-2-before.png")
        self.ok("wait", item="M1.1", until="look", markdown=f"The slider is gone: {', '.join(slider)}")
        left = self.ok("wait", item="M1.1", until="look", outcome="passed", markdown="Good", files=[menu[1]])["waiting"]
        self.assertEqual([one["why"].split(":")[0] for one in left], ["The slider is gone"])

    def test_a_changed_look_holds_nothing_back_until_the_user_saw_it(self):
        what = f"The home page lost its slider{', and with it every picture' * 12}: look/M1-before.png, look/M1-after.png"
        see = dict(item="M1.1", until="look")
        look = self.root / "overlord/docs/look"
        look.mkdir()
        (look / "M1-before.png").write_bytes(b"x")
        self.assertIn("both pictures", work.work("wait", path=self.info, markdown=what, **see)["error"])
        for name in ("M1-after.png", "M1-menu.png"):
            (look / name).write_bytes(b"y")
        before = self.ok("resume")
        r = self.ok("wait", markdown=what, **see)
        self.assertEqual((r["item"], r.get("blocked"), r.get("notify")), (before["item"], None, None))
        self.assertEqual(r["waiting"], [{"item": "M1", "title": "One", "for": "look", "since": str(work.date.today()), "why": what}])
        self.assertEqual([(one["title"], one["say"], one["about"], [p["src"] for p in one["pictures"]]) for one in self.cards()],
                         [("See what changed: One", "", what, ["look/M1-before.png", "look/M1-after.png"])])
        self.ok("wait", markdown="Also the menu: look/M1-before.png, look/M1-menu.png", **see)
        self.ok("wait", item="M1", markdown="Go on?")
        self.assertEqual([one["for"] for one in self.ok("wait", item="M1", outcome="passed", markdown="Yes")["waiting"]], ["look", "look"])  # an answer is no look
        self.assertIn("what the user said", work.work("wait", path=self.info, outcome="passed", **see)["error"])
        kept = self.info.read_bytes()
        for step in ("4.1", "4.3", "5.1"):
            workspace.set_cursor(self.info, step, f"overlord/{work.STEPS[step][0]}/skills.md", "Go on.")
            r = self.ok("resume")
            self.assertEqual((r["step"], [one["for"] for one in r["waiting"]], len(self.cards())), (step, ["look", "look"], 2))
            self.assertEqual("The user has not seen yet what changed in M1" in r["next_action"], step[0] == "5", step)
        self.info.write_bytes(kept)
        said = dict(outcome="passed", markdown="The slider comes back", **see)
        self.assertRegex(work.work("wait", path=self.info, **said)["error"], "2 changes.*slider.*menu.*--file")  # one answer is no word about the other
        self.assertIn("none of them has this picture", work.work("wait", path=self.info, files=["look/M1-x.png"], **said)["error"])
        r = self.ok("wait", files=["overlord/docs/look/M1-menu.png"], **said)
        self.assertEqual([one["why"] for one in r["waiting"]], [what])
        self.assertIn("1 change that", work.work("wait", path=self.info, files=["look/M1-menu.png"], **said)["error"])
        self.assertNotIn("waiting", self.ok("wait", **said))
        self.assertIn("The slider comes back", (self.root / "overlord/docs/reviews/M1.md").read_text(encoding="utf-8"))
        self.assertIn("nothing", work.work("wait", path=self.info, outcome="passed", markdown="Yes", **see)["error"])

    def test_nothing_left_is_blocked_and_the_step_stays_answerable(self):
        self.ok("wait", item="M1", until="outside", markdown="The account")
        r = self.ok("wait", item="M2", markdown="Go on at all?")
        self.assertEqual((r["item"], r["blocked"], r["status"], [one["for"] for one in r["waiting"]]), ("M2", True, "Active", ["outside", "user"]))
        page = self.ok("status")["dashboard"]
        self.assertEqual((page["doing"], len(page["waiting"])), ("Waiting for you", 1))

    def test_a_finished_module_waits_for_its_signoff_while_the_next_is_built(self):
        text = BOARD.replace("[ ] M1", "[x] M1").replace("M1 One | depends: none", "M1 One | depends: none | path: light | hunted: 2026-12-24 | docs: none")
        self.board(text)
        self.assertEqual((self.ok("resume")["step"], self.ok("resume")["item"]), ("3.7", "M1"))
        self.assertEqual(self.cards()[0]["say"], "approve module M1")
        r = self.ok("wait", item="M1", markdown="Does module One do what you want?")
        self.assertEqual((r["item"], r.get("notify")), ("M2.1.1", None))  # they heard of it when it was gated
        self.assertEqual([one["say"] for one in self.cards()], ["approve module M1"])
        with mock.patch.object(roadmap, "verify", return_value=[]), mock.patch.object(work, "_since_gate", return_value=([], [])):
            r = self.ok("gate", item="M1", signoff=True, approved=True)
        self.assertEqual((r["item"], r.get("waiting")), ("M2.1.1", None))
        self.assertNotIn("waits:", (self.root / "overlord/docs/roadmap.md").read_text(encoding="utf-8"))

    def test_what_waited_may_be_worked_on_although_another_item_is_next(self):
        self.board(BOARD)
        (self.root / "tests").mkdir()
        for name in "abcd":
            (self.root / f"tests/{name}.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        self.ok("wait", item="M1", markdown="Go on?")
        self.assertEqual(self.ok("resume")["item"], "M2.1.1")
        r = self.ok("check", item="M1.1.1", command=["python3", "tests/a.py"], files=["tests/a.py"], kind="behavior")
        self.assertEqual((r["passed"], r["item"]), (False, "M2.1.1"))
        self.assertIn("outside the current module", work.work("gate", path=self.info, item="M3")["error"])

    def test_a_question_outlives_every_other_command(self):
        self.board(BOARD)
        (self.root / "tests").mkdir()
        self.ok("wait", item="M1.1", markdown="Which way?")
        for code in (1, 0):
            (self.root / "tests/a.py").write_text(f"raise SystemExit({code})\n", encoding="utf-8")
            self.ok("check", item="M1.1.1", command=["python3", "tests/a.py"], files=["tests/a.py"], kind="behavior")
        with mock.patch.object(roadmap, "LOCK_TESTS", False):
            for item in ("M1.1", "M1.1.1"):
                self.ok("wait", item=item, markdown="Which way?")
                self.assertIn(f"{item} waits for the user", work.work("gate", path=self.info, item="M1.1.1")["error"])
                self.ok("wait", item=item, outcome="passed", markdown="Left")
            self.ok("gate", item="M1.1.1")

    def test_the_command_line(self):
        def run(*words):
            done = subprocess.run([sys.executable, "-B", str(self.info.with_name("work.py")), "wait", "--id", "M1", *words], cwd=self.root, capture_output=True, text=True, encoding="utf-8")
            r = json.loads(done.stdout)
            self.assertNotIn("error", r)
            return r["item"].split(".")[0], [(one["for"], one["why"]) for one in r.get("waiting", ())]
        self.assertEqual(run("--for", "M2", "--markdown", "What M2 counts"), ("M2", [("M2", "What M2 counts")]))
        self.assertEqual(run("--outcome", "passed"), ("M1", []))

    def test_a_session_does_the_steps_of_one_role(self):
        self.ok("assign", owners=["preset=standard-chatgpt", "builder=opencode gpt-6.3-astra high"])
        (self.root / "tests").mkdir()
        write = lambda name, code: (self.root / "tests" / name).write_text(f"raise SystemExit({code})\n", encoding="utf-8")  # noqa: E731
        tests = ["a.py", "b.py", "c.py"]
        for name in tests:
            write(name, 1)
        check = lambda item, name: dict(item=item, command=["python3", f"tests/{name}"], files=[f"tests/{name}"], kind="behavior")  # noqa: E731
        session = lambda name: mock.patch.dict(work.os.environ, {"OVERLORD_SESSION": name})  # noqa: E731
        away = "Step 3.4 belongs to the builder, in a session of its own, and this is the session of the planner: run work.py handoff --from <your harness> and end your turn."
        with session("one"):
            self.assertEqual(self.ok("resume")["assigned"]["role"], "planner")
            for item, name in (("M1.1.1", "a.py"), ("M1.1.2", "b.py")):
                self.assertNotIn("belongs to", self.ok("check", **check(item, name))["next_action"])
            r = self.ok("check", **check("M1.2.1", "c.py"))
            self.assertEqual(r["assigned"]["role"], "builder")
            self.assertTrue(r["next_action"].startswith(away + " There: "), r["next_action"])
            write("a.py", 0)
            self.assertEqual(work.work("check", path=self.info, **check("M1.1.1", "a.py"))["error"], away)
            self.assertEqual(work.work("gate", path=self.info, item="M1.1.1")["error"], away)
            self.assertIn(away, self.ok("resume")["next_action"])
            self.ok("wait", item="M2", markdown="Is it needed?")  # what the user says counts in any session
            self.assertEqual(self.ok("handoff", sender="opencode")["handed_to"], "opencode")
        with session("two"):
            self.assertNotIn("belongs to", self.ok("resume")["next_action"])
            self.ok("check", **check("M1.1.1", "a.py"))
        self.ok("gate", item="M1.1.1")  # without a name nobody can tell sessions apart

    def test_a_session_that_handed_over_takes_no_step_until_it_resumes(self):
        self.ok("assign", owners=["preset=standard-chatgpt", "builder=opencode gpt-6.3-astra high"])
        (self.root / "tests").mkdir()
        for name in "abcd":
            (self.root / f"tests/{name}.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        check = lambda item, name: dict(item=item, command=["python3", f"tests/{name}.py"], files=[f"tests/{name}.py"], kind="behavior")  # noqa: E731
        session = lambda name: mock.patch.dict(work.os.environ, {"OVERLORD_SESSION": name})  # noqa: E731
        with session("planner"):
            self.ok("resume")
            for item, name in (("M1.1.1", "a"), ("M1.1.2", "b"), ("M1.2.1", "c")):
                self.ok("check", **check(item, name))
            self.ok("handoff", sender="opencode")
        with session("builder"):
            self.assertEqual(self.ok("resume")["assigned"]["role"], "builder")
            self.ok("wait", item="M1", markdown="Which way?")
            self.ok("handoff", sender="opencode")
        with session("planner"):  # the name may be used again: resume begins anew
            self.assertNotIn("handed over", self.ok("resume")["next_action"])
        over = "This session has handed over: end your turn."
        with session("builder"):
            for action, more in (("check", check("M2.1.1", "d")), ("gate", {"item": "M2.1.1"})):
                self.assertTrue(work.work(action, path=self.info, **more)["error"].startswith(over), action)
            r = self.ok("wait", item="M1", outcome="passed", markdown="The short one")  # what the user says counts here too
            self.assertTrue(r["next_action"].startswith(over), r["next_action"])
            self.assertTrue(work.work("check", path=self.info, **check("M1.1.1", "a"))["error"].startswith(over))  # also when a builder is needed again
        self.assertIn("“The short one”", self.ok("resume")["next_action"])
        with session("builder"):
            self.assertNotIn("handed over", self.ok("resume")["next_action"])
            self.ok("check", **check("M1.1.1", "a"))

    def test_one_session_does_all_where_no_harness_is_named(self):
        (self.root / "tests").mkdir()
        (self.root / "tests/a.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        with mock.patch.dict(work.os.environ, {"OVERLORD_SESSION": "one"}):
            workspace.set_cursor(self.info, "2.7", "overlord/2_architecture_and_planning/7_set_up_project/skills.md", "Set up.")
            self.assertEqual(self.ok("resume")["assigned"]["role"], "builder")
            workspace.set_cursor(self.info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
            self.assertNotIn("belongs to", self.ok("resume")["next_action"])
            self.ok("check", item="M1.1.1", command=["python3", "tests/a.py"], files=["tests/a.py"], kind="behavior")

    def test_the_page_shows_a_card_without_words_to_say(self):
        self.assertIn("Answer it in the chat.", Path(status.__file__).with_name("status_view.html").read_text(encoding="utf-8"))


class Branches(test_merging.Worktrees):
    """One folder, one module after the other, each on a branch of its own. Git holds Overlord."""
    board = re.sub(r" \| owns: [^\n]*", "", test_merging.BOARD).replace("## Backlog", "### [ ] M5 Five | depends: M4\n\n## Backlog")
    out = False

    def prepare(self):
        self.enterContext(mock.patch.object(roadmap, "ASK_DEVIATIONS", False))
        if self.out:
            self.write(self.dev, ".gitignore", "/overlord/\n__pycache__/\n")

    def go(self, *words):
        self.git(self.dev, "switch", "-q", *words)

    def begin(self, module):
        self.go("-c", f"{module.lower()}-{test_merging.PARTS[module]}", "dev")
        self.places[module] = self.dev

    def next(self):
        """What resume says; status names the same."""
        r, seen = self.ok("resume", self.dev), self.ok("status", self.dev)
        for key in ("item", "branch", "blocked", "waiting"):
            self.assertEqual(r.get(key), seen.get(key), key)
        return r

    def follow(self, r):
        for command in re.findall(r"`(git [^`]+)`", r["branch"]):
            self.git(self.dev, *command.split()[1:])

    def finished(self, *modules):
        """Modules that are signed off, each on its branch, and not in dev."""
        for module in modules:
            self.begin(module)
            self.build(module)
            self.finish(module)

    def two_features(self):
        self.write(self.dev, "overlord/docs/roadmap.md", self.board.replace("M1.1.1 T Says it | test: tests/one/test_it.py\n", "M1.1.1 T Says it | test: tests/one/test_it.py\n- [ ] M1.2 F Sends\n  - [ ] M1.2.1 T Sends it | test: tests/one/test_send.py\n"))
        self.commit(self.dev, "Two features")


class OnTheRightBranch:
    """The same whether git holds Overlord or not."""

    def test_nothing_of_the_next_module_is_built_on_the_branch_of_the_waiting_one(self):
        self.begin("M1")
        r = self.ok("wait", self.dev, item="M1", markdown="Go on?")
        self.assertEqual(r["item"], "M2.1.1")
        self.assertIn("M2 gets its own branch, made from an up-to-date dev: `git switch --no-track -c m2-two dev`", r["branch"])
        self.write(self.dev, "tests/two/test_it.py", "raise SystemExit(1)\n")
        self.assertIn("M2 gets its own branch", self.do("check", self.dev, item="M2.1.1", command=[sys.executable, "tests/two/test_it.py"], files=["tests/two/test_it.py"], kind="behavior")["error"])
        self.assertIn("M2 gets its own branch", self.do("gate", self.dev, item="M2.1.1")["error"])
        self.follow(r)
        self.places["M2"] = self.dev
        self.write(self.dev, "src/two/it.py", "")
        self.check("M2", "M2.1.1", passed=False)

    def test_a_module_that_was_begun_on_the_branch_of_a_finished_one_keeps_its_work(self):
        self.finished("M1")
        self.go("m1-one")
        with mock.patch.object(roadmap, "LOCK_TESTS", False), mock.patch.object(work, "_astray", lambda *_: ""):  # as before v0.21
            self.places["M2"] = self.dev
            self.write(self.dev, "src/two/it.py", "x = 1\n")
            self.write(self.dev, "tests/two/test_it.py", "raise SystemExit(1)\n")
            self.check("M2", "M2.1.1", passed=False)
        self.write(self.dev, "tests/two/test_it.py", "print(1)\n")
        self.commit(self.dev, "M2: begun")
        said = self.do("check", self.dev, item="M2.1.1", command=[sys.executable, "tests/two/test_it.py"], files=["tests/two/test_it.py"], kind="behavior")["error"]
        self.assertIn("M2 was begun on m1-one", said)
        self.assertIn("`git branch -m m2-two`", said)
        self.git(self.dev, "branch", "-m", "m2-two")
        self.check("M2", "M2.1.1")

    def test_a_session_brings_its_module_into_dev_before_it_hands_over(self):
        self.finished("M1")
        self.ok("assign", self.dev, owners=["preset=standard-chatgpt"])
        self.commit(self.dev, "Roles") if not self.out else None
        path = self.dev / "overlord/tooling/info.md"
        first = "First bring m1-one into dev, which is still for this session (overlord/guides/merging.md). Then: Step 3.4 belongs to the planner"
        with mock.patch.dict(work.os.environ, {"OVERLORD_SESSION": "b"}):
            work._sessions(path, {"b": {"role": "builder", "harness": "opencode", "model": "gpt-6.3-astra"}})
            self.assertTrue(self.ok("resume", self.dev)["next_action"].startswith("Step 3.4 belongs to the planner"))  # the user merges
            self.write(self.dev, "overlord/_config/branches.json", '{"merge_into_dev": "auto"}')
            r = self.ok("resume", self.dev)
            self.assertTrue(r["next_action"].startswith(first), r["next_action"])
            self.go("dev")
            self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-one")
            self.assertTrue(self.ok("resume", self.dev)["next_action"].startswith("Step 3.4 belongs to the planner"))

    def test_what_a_colleague_builds_is_not_offered_without_a_branch_of_my_own(self):
        self.git(self.dev, "update-ref", "refs/remotes/origin/dev", "dev")
        self.git(self.dev, "update-ref", "refs/remotes/origin/m2-two", "dev")
        self.assertEqual(self.ok("wait", self.dev, item="M1", markdown="Go on?")["item"], "M3.1.1")


class InGit(OnTheRightBranch, Branches):
    def test_the_next_module_is_built_on_its_branch_and_the_question_stays_visible(self):
        self.two_features()
        self.begin("M1")
        self.build("M1")
        self.write(self.dev, "src/one/more.py", "x = 1\n")
        self.ok("wait", self.dev, item="M1.2", markdown="To which address?")
        r = self.next()
        self.assertEqual(r["item"], "M2.1.1")
        self.assertIn("Commit what is open on m1-one first. Then: M2 gets its own branch", r["branch"])
        self.assertNotIn("fits no open module", r["next_action"])
        self.commit(self.dev, "M1: as far as it goes")
        self.follow(r)
        self.assertEqual(self.git(self.dev, "branch", "--show-current"), "m2-two\n")
        for place in ("m2-two", "dev"):
            self.go(place)
            r = self.next()
            self.assertEqual((r["item"], [(one["item"], one["branch"]) for one in r["waiting"]]), ("M2.1.1", [("M1.2", "m1-one")]))
        self.go("m2-two")
        self.assertIn("Finish the task that you are on and commit it, then `git switch m1-one`", self.do("wait", self.dev, item="M1.2", outcome="passed", markdown="To mine")["error"])
        self.go("m1-one")
        self.assertEqual(self.ok("wait", self.dev, item="M1.2", outcome="passed", markdown="To mine")["item"], "M1.2.1")

    def test_a_module_that_waited_for_another_comes_back_after_its_merge(self):
        self.two_features()
        self.begin("M1")
        self.build("M1")
        self.ok("wait", self.dev, item="M1.2", until="M2", markdown="The sender of M2")
        self.commit(self.dev, "M1: as far as it goes")
        self.begin("M2")
        self.build("M2")
        self.finish("M2")
        self.assertEqual([(one["item"], one["for"], one["why"]) for one in self.next()["waiting"]], [("M1.2", "M2", "The sender of M2"), ("M2", "user", "Merge m2-two into dev")])
        self.assertEqual(self.next()["item"], "M3.1.1")  # it waits for nothing
        self.begin("M3")
        self.assertEqual(self.next()["item"], "M3.1.1")
        self.go("dev")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m2-two")
        self.go("m3-three")
        r = self.next()
        self.assertEqual(r["item"], "M1")
        self.assertIn("M1.2 can go on, on the branch of M1", r["next_action"])
        self.follow(r)
        r = self.next()
        self.assertEqual((r["item"], r.get("branch")), ("M1.2.1", None))
        self.assertIn("Run work.py merge first: M2 is in dev, and this branch lacks it. Then: Write a failing test for M1.2.1", r["next_action"])
        self.ok("merge", self.dev)
        self.assertTrue(self.next()["next_action"].startswith("Write a failing test for M1.2.1"))

    def test_a_finished_module_is_not_given_out_again_on_another_branch(self):
        self.finished("M1", "M2")
        self.assertEqual(self.next()["item"], "M3.1.1")
        self.ok("wait", self.dev, item="M3", markdown="Is it needed?")
        r = self.ok("wait", self.dev, item="M4", until="M1", markdown="The names of M1")
        self.assertEqual((r["blocked"], r.get("branch")), (True, None))  # M5 builds on M4, which nobody built yet
        self.assertEqual(self.next().get("branch"), None)

    def test_files_that_two_branches_change_are_named(self):
        self.begin("M1")
        self.write(self.dev, "src/shared.py", "A = 2\n")
        self.commit(self.dev, "M1 changes it")
        self.ok("wait", self.dev, item="M1", markdown="Go on?")
        self.commit(self.dev, "Waits")
        self.begin("M2")
        self.assertNotIn("also_changed", self.ok("resume", self.dev))
        self.write(self.dev, "src/shared.py", "A = 3\n")
        self.assertEqual(self.ok("resume", self.dev)["also_changed"], {"m1-one": ["src/shared.py"]})

    def test_a_module_that_somebody_else_builds_is_not_offered(self):
        server = self.base / "server"
        self.git(self.dev, "init", "-q", "--bare", str(server))
        self.git(self.dev, "remote", "add", "origin", str(server))
        self.git(self.dev, "push", "-q", "origin", "dev", "dev:refs/heads/m2-two")
        self.git(self.dev, "fetch", "-q", "origin")
        self.begin("M1")
        self.assertEqual(self.ok("wait", self.dev, item="M1", markdown="Go on?")["item"], "M3.1.1")


class LeftOut(OnTheRightBranch, Branches):
    """Git leaves Overlord out: one roadmap for all branches."""
    out = True

    def signed(self):
        self.finished("M1")

    def squashed(self, branch):
        self.go("dev")
        self.git(self.dev, "merge", "-q", "--squash", branch)
        self.commit(self.dev, f"{branch}, squashed")

    def test_a_yes_to_the_merge_is_no_merge(self):
        self.signed()
        yes = lambda **more: self.do("wait", self.dev, item="M1", **more)  # noqa: E731
        self.assertIn("Git shows that dev lacks work of m1-one", yes(outcome="merged")["error"])
        self.assertIn("what the user answered", yes(outcome="passed")["error"])
        for again in (False, True):
            if again:  # also when the question was written down
                self.assertEqual([one["why"] for one in yes(markdown="May it go into dev?")["waiting"]], ["May it go into dev?"])
            r = yes(outcome="passed", markdown="Yes, merge it")
            self.assertIn("“Yes, merge it”. When that is a yes to the merge: go to m1-one, run work.py merge", r["next_action"])
            self.assertEqual((r["step"], r["item"], r.get("waiting"), r.get("branch")), ("3.7", "M1", None, None))
        self.go("dev")
        self.assertEqual(self.next()["item"], "M1")
        self.squashed("m1-one")
        self.assertEqual(self.next()["item"], "M2.1.1")
        self.write(self.dev, "src/one/it.py", "said = 'another word'\n")  # git cannot tell any more
        self.commit(self.dev, "The same line again")
        self.assertEqual(self.next()["item"], "M1")
        self.assertEqual(yes(outcome="merged")["item"], "M2.1.1")

    def test_the_user_is_believed_when_a_later_module_changed_what_was_squashed(self):
        self.signed()
        self.squashed("m1-one")
        self.begin("M2")
        self.build("M2")
        self.git(self.dev, "mv", "src/one/it.py", "src/two/one.py")
        self.commit(self.dev, "M2 moves a file of M1")
        self.finish("M2")
        self.squashed("m2-two")
        r = self.next()
        self.assertIn("M1", [one["item"] for one in r.get("waiting", [])] + [r["item"]])  # git cannot tell any more
        r = self.ok("wait", self.dev, item="M1", outcome="merged")
        self.assertEqual((r["item"], r.get("waiting")), ("M3.1.1", None))

    def test_the_release_does_not_begin_without_the_code(self):
        text = self.board
        for module in ("M3", "M4", "M5"):
            text = re.sub(rf"### \[ \] {module} .*\n(?:[ -].*\n)*\n", "", text)
        self.write(self.dev, "overlord/docs/roadmap.md", text)
        self.finished("M1", "M2")
        r = self.next()
        self.assertEqual((r["step"], r["blocked"]), ("3.7", True), r["next_action"])  # neither the tidying up of the milestone nor stage 4
        self.assertIn("until m1-one and m2-two are in dev", r["next_action"])
        self.go("dev")
        for branch in ("m1-one", "m2-two"):
            self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", branch)
        self.assertEqual(self.next()["step"], "3.8")

    def test_a_module_that_an_older_version_began_is_merged_first(self):
        self.signed()
        for log in (self.dev / "overlord/docs/checks").glob("*.md"):
            log.write_text(re.sub(r'"overlord":"[\d.]+"', '"overlord":"0.20.0"', log.read_text(encoding="utf-8")), encoding="utf-8")
        r = self.next()
        self.assertEqual((r["item"], r.get("waiting")), ("M2.1.1", None))
        self.assertTrue(r["branch"].startswith("m1-one is finished and not in dev here: merge it first, or bring dev up to date. Then: M2 gets"), r["branch"])

    def test_github_is_asked_only_for_what_git_cannot_tell_and_once(self):
        self.git(self.dev, "remote", "add", "origin", "https://github.com/someone/project.git")
        self.finished("M1", "M2")
        for branch in ("m1-one", "m2-two"):
            self.squashed(branch)
        asked, tip = [], self.git(self.dev, "rev-parse", "m1-one").strip()
        def gh(root, *args, **more):
            asked.append(args[args.index("--head") + 1])
            return json.dumps([{"headRefOid": tip}])
        with mock.patch.object(work, "_gh", gh):
            self.next()
            self.assertEqual(asked, [])
            self.write(self.dev, "src/one/it.py", "said = 'another word'\n")
            self.commit(self.dev, "The same line again")
            self.ok("status", self.dev)
            self.assertEqual(asked, [])  # it only looks
            for _ in range(3):
                self.assertNotIn("waiting", self.next())
            self.assertEqual(asked, ["m1-one"])

    def test_a_merge_that_waits_for_the_user_stops_only_what_builds_on_it(self):
        self.signed()
        r = self.next()
        self.assertEqual((r["item"], [(one["item"], one["for"], one["why"]) for one in r["waiting"]]), ("M2.1.1", [("M1", "user", "Merge m1-one into dev")]))
        self.assertIn("`git switch --no-track -c m2-two dev`", r["branch"])
        self.assertNotIn("merge it first", r["branch"])
        self.ok("wait", self.dev, item="M2", markdown="Is it needed?")
        r = self.ok("wait", self.dev, item="M3", markdown="Is it needed?")
        self.assertEqual((r["step"], r["item"]), ("3.1", "M4"))
        self.assertIn("Plan module M4 ahead: add features and tasks, and no test or code, as it depends on M1, which is not in dev yet", r["next_action"])
        self.assertNotIn("branch", self.next())  # the plan is in no commit
        r = self.ok("wait", self.dev, item="M4", until="M1", markdown="The names of M1")
        self.assertTrue(r["blocked"])
        self.go("dev")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-one")
        r = self.next()
        self.assertEqual((r["item"], [one["item"] for one in r["waiting"]]), ("M4", ["M2", "M3"]))
        self.assertIn("M1 is in dev now. Look at module M4 again: The names of M1.", r["next_action"])
        self.assertIn("`git switch --no-track -c m4-four dev`", r["branch"])

    def test_blocked_by_a_merge_alone_asks_for_it_again(self):
        self.write(self.dev, "overlord/docs/roadmap.md", re.sub(r"(### \[ \] M[23] .*depends: )none", r"\1M1", self.board))
        self.signed()
        for module in ("M2", "M3", "M4"):
            self.assertEqual(self.next()["item"], module)
            r = self.ok("wait", self.dev, item=module, until="M1", markdown="The names of M1")
        self.assertTrue(r["blocked"])
        self.assertIn("Nothing else can be done until m1-one is in dev. Ask the user whether to merge", r["next_action"])

    def test_an_answer_that_comes_on_another_branch_is_kept(self):
        self.two_features()
        self.begin("M1")
        self.build("M1")
        self.ok("wait", self.dev, item="M1.2", markdown="To which address?")
        self.begin("M2")
        self.write(self.dev, "src/two/it.py", "x = 1\n")
        self.write(self.dev, "tests/two/test_it.py", "raise SystemExit(1)\n")
        self.check("M2", "M2.1.1", passed=False)
        self.assertIn("M1 waits on its own branch. Finish the task that you are on", self.do("gate", self.dev, item="M1.2.1")["error"])
        r = self.ok("wait", self.dev, item="M1.2", outcome="passed", markdown="To mine")
        self.assertEqual(r["item"], "M2.1.1")  # not in the middle of a task
        self.write(self.dev, "tests/two/test_it.py", "print(1)\n")
        self.check("M2", "M2.1.1")
        with mock.patch.object(roadmap, "LOCK_TESTS", False):
            self.ok("gate", self.dev, item="M2.1.1")
        r = self.next()
        self.assertEqual(r["item"], "M1.2.1")
        self.assertIn("“To mine”", r["next_action"])
        self.assertIn("Commit what is open on m2-two first. Then: M1 gets its own branch", r["branch"])
        self.assertIn("`git switch m1-one`", r["branch"])


class Beside(test_merging.PlanOnDev):
    """Modules that are built at the same time, each in its worktree."""

    def test_the_worktree_of_a_module_that_waits_names_the_project_folder(self):
        root = self.branch("M1")
        r = self.ok("wait", root, item="M1", markdown="Which way?")
        self.assertEqual((r["item"], r["blocked"], Path(r["go_on_in"])), ("M1", True, self.dev))
        self.assertIn("Other work may be left in ../project: say resume there.", r["next_action"])
        r = self.ok("resume", self.dev)
        self.assertEqual((r["item"], [(one["item"], one["branch"]) for one in r["waiting"]]), ("M2.1.1", [("M1", "m1-one")]))

    def test_the_worktree_of_a_finished_module_is_blocked_while_its_merge_waits(self):
        root = self.branch("M1")
        self.build("M1")
        self.finish("M1")
        r = self.ok("resume", root)
        self.assertEqual((r["item"], r.get("blocked"), Path(r["go_on_in"])), ("M1", True, self.dev))
        self.assertIn("Ask the user whether m1-one may go into dev", r["next_action"])
        r = self.ok("wait", root, item="M1", outcome="passed", markdown="Yes")
        self.assertEqual((r.get("blocked"), r.get("go_on_in")), (None, None))
        self.assertIn("“Yes”. When that is a yes to the merge", r["next_action"])

    def test_what_builds_on_it_is_planned_ahead_in_the_project_folder(self):
        for module in ("M1", "M2", "M3"):
            self.branch(module)
        said = self.ok("resume", self.dev)["next_action"]
        self.assertIn("M1 is being built in ../M1: go on with it there, not here.", said)
        self.assertIn("Plan module M4 ahead: add features and tasks, and no test or code, as it depends on M1, which is not in dev yet", said)
        self.assertIn("Commit it on dev.", said)


for _case in (Branches, Beside):
    for _name in [n for n in dir(_case) if n.startswith("test_") and n not in vars(_case)]:
        setattr(_case, _name, None)
del _case


if __name__ == "__main__":
    unittest.main()
