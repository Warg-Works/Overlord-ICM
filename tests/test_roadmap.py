import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import roadmap  # noqa: E402
from roadmap import GateError, Roadmap, RoadmapError, gate, is_red, position, verify  # noqa: E402

SAMPLE = """# Roadmap

Version: 0.2.3.4

## Milestone A: Accounts
### [x] M1 Auth core | depends: none | gate: 4f2a9c1e0b7d
- [x] M1.1 F Register user | gate: 9a8b
  - [x] M1.1.1 T User entity + repository | test: tests/test_user.py | red: 1c2d green: 3e4f
### [ ] M2 Sessions | depends: M1
- [ ] M2.1 F Sign in
  - [ ] M2.1.1 T Password verify service | test: tests/test_pw.py
## Backlog
- [ ] F Password reset (target: M2) | added 2026-12-20 from feedback
"""


# SAMPLE with module M1 signed off, so position() lands in M2
BASE = SAMPLE.replace("gate: 4f2a9c1e0b7d\n", "gate: 4f2a9c1e0b7d | signoff: ab\n")


def signed(text):
    return text.replace("### [ ] M2 Sessions | depends: M1",
                        "### [x] M2 Sessions | depends: M1 | signoff: ab")


class RoadmapTests(unittest.TestCase):
    def test_parse_items_and_version(self):
        rm = Roadmap.parse(SAMPLE)
        self.assertEqual(rm.version, "0.2.3.4")
        t = rm.items["M1.1.1"]
        self.assertEqual(t.kind, "task")
        self.assertEqual(t.parent, "M1.1")
        self.assertEqual(t.fields["test"], "tests/test_user.py")
        self.assertTrue(t.done)
        self.assertEqual(rm.items["M2"].fields["depends"], "M1")
        self.assertEqual([m.id for m in rm.modules()], ["M1", "M2"])
        self.assertEqual([i.id for i in rm.descendants("M2")], ["M2.1", "M2.1.1"])
        self.assertEqual([i.id for i in rm.children("M2")], ["M2.1"])

    def test_parse_rejects_duplicate_id(self):
        with self.assertRaisesRegex(RoadmapError, r"line \d+"):
            Roadmap.parse(SAMPLE + "### [ ] M2 again\n")

    def test_parse_rejects_wrong_indent(self):
        with self.assertRaisesRegex(RoadmapError, r"line \d+"):
            Roadmap.parse(SAMPLE.replace("- [ ] M2.1 F", "### [ ] M2.1 F"))

    def test_parse_rejects_orphan_task(self):
        bad = SAMPLE.replace("- [ ] M2.1 F Sign in\n", "")
        with self.assertRaisesRegex(RoadmapError, r"line \d+"):
            Roadmap.parse(bad)

    def test_parse_rejects_malformed_item_line(self):
        for bad in ("- [ ] M2.2\n", "### [ ]M3 x\n", "  - [ ] M2.1.1.1 T x\n", "- [?] M2.2 F x\n"):
            with self.assertRaisesRegex(RoadmapError, r"line 13"):
                Roadmap.parse(SAMPLE.replace("## Backlog\n", "## Backlog\n" + bad))

    def test_parse_rejects_misindented_and_star_items(self):
        for bad in ("    - [ ] M2.2 F x\n", "* [ ] M2.2 F x\n", "  * [ ] M2.1.2 T x\n", "#### [ ] M3 x\n"):
            with self.assertRaisesRegex(RoadmapError, r"line 13"):
                Roadmap.parse(SAMPLE.replace("## Backlog\n", "## Backlog\n" + bad))
        Roadmap.parse(SAMPLE + "* [ ] F Idea without an id\n    - [ ] Note without an id\n")

    def test_parse_rejects_bad_version_line(self):
        with self.assertRaisesRegex(RoadmapError, r"line 3"):
            Roadmap.parse(SAMPLE.replace("Version: 0.2.3.4", "Version: 0.2"))

    def test_render_rejects_version_change_without_version_line(self):
        rm = Roadmap.parse(SAMPLE.replace("Version: 0.2.3.4\n", ""))
        self.assertEqual(rm.render(), SAMPLE.replace("Version: 0.2.3.4\n", ""))
        rm.version = "0.2.1.1"
        with self.assertRaises(RoadmapError):
            rm.render()

    def test_render_round_trip_preserves_unknown_lines(self):
        rm = Roadmap.parse(SAMPLE)
        self.assertEqual(rm.render(), SAMPLE)
        rm.items["M2.1.1"].fields["test"] = "t.py"
        a, b = SAMPLE.split("\n"), rm.render().split("\n")
        diff = [(x, y) for x, y in zip(a, b) if x != y]
        self.assertEqual(len(a), len(b))
        self.assertEqual(diff, [("  - [ ] M2.1.1 T Password verify service | test: tests/test_pw.py",
                                 "  - [ ] M2.1.1 T Password verify service | test: t.py")])

    def test_render_new_key_and_tick(self):
        rm = Roadmap.parse(SAMPLE)
        rm.items["M2.1.1"].fields["red"] = "abc"
        rm.items["M2.1.1"].done = True
        self.assertIn("  - [x] M2.1.1 T Password verify service | test: tests/test_pw.py | red: abc",
                      rm.render())

    def test_position_plans_module_without_tasks(self):
        text = BASE.replace("  - [ ] M2.1.1 T Password verify service | test: tests/test_pw.py\n", "")
        step, item, action = position(Roadmap.parse(text), [])
        self.assertEqual((step, item), ("3.1", "M2"))
        self.assertIn("M2", action)

    def test_position_feature_without_tasks(self):
        text = BASE.replace("  - [ ] M2.1.1 T Password verify service | test: tests/test_pw.py\n", "")
        text = text.replace("## Backlog", "- [ ] M2.2 F Other\n  - [ ] M2.2.1 T x | test: a.py\n## Backlog")
        rm = Roadmap.parse(text)
        # M2.1 has no tasks but M2.2 does
        step, item, _ = position(rm, [])
        self.assertEqual((step, item), ("3.3", "M2.1"))

    def test_position_red_then_green(self):
        rm = Roadmap.parse(BASE)
        step, item, action = position(rm, [])
        self.assertEqual((step, item), ("3.4", "M2.1.1"))
        self.assertIn("failing test", action)
        red = {"id": "c1", "item": "M2.1.1", "passed": False, "exit_code": 1,
               "error": None, "files": {"tests/test_pw.py": "h"}}
        step, item, action = position(rm, [red])
        self.assertEqual(step, "3.4")
        self.assertIn("pass", action)

    def test_position_feature_then_module_then_user_check(self):
        rm = Roadmap.parse(BASE)
        rm.items["M2.1.1"].done = True
        self.assertEqual(position(rm, [])[:2], ("3.5", "M2.1"))
        rm.items["M2.1"].done = True
        self.assertEqual(position(rm, [])[:2], ("3.6", "M2"))
        self.assertIn("quality --id M2", position(rm, [])[2])
        rm.items["M2"].fields["hunted"] = TODAY
        self.assertIn("Document module M2", position(rm, [])[2])
        rm.items["M2"].fields["docs"] = TODAY
        self.assertIn("Run `work.py check --id M2`", position(rm, [])[2])
        rm.items["M2"].done = True
        rm.items["M2"].fields["gate"] = "ff"
        step, item, action = position(rm, [])
        self.assertEqual((step, item), ("3.6", "M2"))
        self.assertIn("review --id M2", action)
        rm.items["M2"].fields["inspected"] = TODAY
        self.assertEqual(position(rm, [])[:2], ("3.7", "M2"))

    def test_position_all_signed_off(self):
        self.assertEqual(position(Roadmap.parse(signed(BASE)), [])[:2], ("4.1", None))

    def test_position_no_modules(self):
        with self.assertRaises(RoadmapError):
            position(Roadmap.parse("# Roadmap\n\nVersion: 0.0.0.0\n"), [])

    def test_is_red(self):
        c = {"item": "i", "passed": False, "exit_code": 1, "error": None, "files": {"t.py": "h"}}
        self.assertTrue(is_red(c, "i", "t.py"))
        self.assertFalse(is_red({**c, "error": "timeout"}, "i", "t.py"))
        self.assertFalse(is_red({**c, "exit_code": None}, "i", "t.py"))
        self.assertFalse(is_red(c, "i", "other.py"))
        self.assertFalse(is_red({"passed": False, "exit_code": 1, "files": {"t.py": "h"}}, "i", "t.py"))


TODAY = "2026-12-13"
RED = {"id": "r1", "item": "M2.1.1", "passed": False, "exit_code": 1, "error": None,
       "files": {"tests/test_pw.py": "h"}}
GREEN = {"id": "g1", "item": "M2.1.1", "passed": True, "exit_code": 0, "error": None,
         "files": {"tests/test_pw.py": "h2"}}
FEAT = {"id": "f1", "item": "M2.1", "passed": True, "exit_code": 0, "error": None,
        "files": {"tests/test_pw.py": "h2"}}
MOD = {"id": "m1", "item": "M2", "passed": True, "exit_code": 0, "error": None,
       "files": {"tests/test_pw.py": "h2"}}


def gated_children(rm):
    """Mark M2.1.1 and M2.1 as gated by RED/GREEN/FEAT."""
    t, f = rm.items["M2.1.1"], rm.items["M2.1"]
    t.done, f.done = True, True
    t.fields.update(red="r1", green="g1")
    f.fields["gate"] = "f1"
    return rm


class GateTests(unittest.TestCase):
    def test_gate_task_red_then_green(self):
        rm = Roadmap.parse(BASE.replace("Version: 0.2.3.4", "Version: 0.1.1.1"))
        self.assertIs(gate(rm, "M2.1.1", [RED, GREEN], today=TODAY), GREEN)
        t = rm.items["M2.1.1"]
        self.assertTrue(t.done)
        self.assertEqual((t.fields["red"], t.fields["green"]), ("r1", "g1"))
        self.assertEqual(rm.version, "0.1.1.1")

    def test_gate_task_leaves_the_version(self):
        rm = Roadmap.parse(BASE)
        gate(rm, "M2.1.1", [RED, GREEN], today=TODAY)
        self.assertEqual(rm.version, "0.2.3.4")

    def test_gate_task_requires_red_before_green(self):
        rm = Roadmap.parse(BASE)
        with self.assertRaisesRegex(GateError, "failing"):
            gate(rm, "M2.1.1", [GREEN, RED], today=TODAY)
        self.assertEqual(rm.render(), BASE)
        self.assertFalse(rm.items["M2.1.1"].done)

    def test_gate_task_ignores_timeout_red(self):
        rm = Roadmap.parse(BASE)
        with self.assertRaises(GateError):
            gate(rm, "M2.1.1", [{**RED, "error": "timeout", "exit_code": None}, GREEN], today=TODAY)

    def test_gate_task_green_must_run_test_file(self):
        rm = Roadmap.parse(BASE)
        with self.assertRaises(GateError):
            gate(rm, "M2.1.1", [RED, {**GREEN, "files": {"other.py": "h"}}], today=TODAY)

    def test_gate_task_requires_test_field(self):
        rm = Roadmap.parse(BASE.replace(" | test: tests/test_pw.py", ""))
        with self.assertRaisesRegex(GateError, "test:"):
            gate(rm, "M2.1.1", [RED, GREEN], today=TODAY)

    def test_gate_unknown_and_done_items(self):
        rm = Roadmap.parse(BASE)
        with self.assertRaises(GateError):
            gate(rm, "M9", [], today=TODAY)
        with self.assertRaises(GateError):
            gate(rm, "M1.1.1", [], today=TODAY)

    def test_gate_feature_requires_children(self):
        rm = Roadmap.parse(BASE)
        with self.assertRaises(GateError):
            gate(rm, "M2.1", [RED, GREEN, FEAT], today=TODAY)

    def test_gate_feature_after_child_green(self):
        rm = Roadmap.parse(BASE)
        gate(rm, "M2.1.1", [RED, GREEN], today=TODAY)
        with self.assertRaises(GateError):
            gate(rm, "M2.1", [RED, FEAT, GREEN], today=TODAY)
        self.assertIs(gate(rm, "M2.1", [RED, GREEN, FEAT], today=TODAY), FEAT)
        self.assertTrue(rm.items["M2.1"].done)
        self.assertEqual(rm.items["M2.1"].fields["gate"], "f1")

    def test_feature_and_module_gates_need_every_task_test(self):
        rm = Roadmap.parse(BASE)
        gate(rm, "M2.1.1", [RED, GREEN], today=TODAY)
        with self.assertRaisesRegex(GateError, "tests/test_pw.py"):
            gate(rm, "M2.1", [RED, GREEN, {**FEAT, "files": {"main.py": "h"}}], today=TODAY)
        rm = gated_children(Roadmap.parse(BASE))
        with self.assertRaisesRegex(GateError, "tests/test_pw.py"):
            gate(rm, "M2", [RED, GREEN, FEAT, {**MOD, "files": {}}], today=TODAY)
        self.assertFalse(rm.items["M2"].done)
        self.assertEqual(len(verify(rm, [RED, GREEN, {**FEAT, "files": {}}], [rm.items["M2.1"]])), 1)

    def test_gate_module_requires_signed_off_dependency(self):
        checks = [RED, GREEN, FEAT, MOD]
        rm = gated_children(Roadmap.parse(SAMPLE))
        with self.assertRaisesRegex(GateError, "M1"):
            gate(rm, "M2", checks, today=TODAY)
        rm = gated_children(Roadmap.parse(BASE))
        self.assertIs(gate(rm, "M2", checks, today=TODAY), MOD)
        self.assertEqual(rm.items["M2"].fields["gate"], "m1")

    def test_gate_module_check_must_follow_feature_gate(self):
        rm = gated_children(Roadmap.parse(BASE))
        with self.assertRaises(GateError):
            gate(rm, "M2", [RED, GREEN, MOD, FEAT], today=TODAY)

    def test_gate_refuses_signed_off_module_task(self):
        rm = Roadmap.parse(signed(BASE))
        with self.assertRaisesRegex(GateError, "Fix: <problem>"):
            gate(rm, "M2.1.1", [RED, GREEN], today=TODAY)

    def test_signoff_requires_approval(self):
        rm = gated_children(Roadmap.parse(BASE))
        with self.assertRaises(GateError):
            gate(rm, "M2", [], today=TODAY, signoff=True, approved=True)  # not gated yet
        gate(rm, "M2", [RED, GREEN, FEAT, MOD], today=TODAY)
        with self.assertRaisesRegex(GateError, "approve module"):
            gate(rm, "M2", [], today=TODAY, signoff=True)
        self.assertNotIn("signoff", rm.items["M2"].fields)
        with self.assertRaisesRegex(GateError, "quality check"):
            gate(rm, "M2", [], today=TODAY, signoff=True, approved=True)
        rm.items["M2"].fields.update(hunted=TODAY, docs="none")
        with self.assertRaisesRegex(GateError, "fresh eyes"):
            gate(rm, "M2", [], today=TODAY, signoff=True, approved=True)
        rm.items["M2"].fields["inspected"] = TODAY
        self.assertIsNone(gate(rm, "M2", [], today=TODAY, signoff=True, approved=True))
        self.assertEqual(rm.items["M2"].fields["signoff"], TODAY)

    def test_reopen_clears_gate_keeps_children(self):
        rm = gated_children(Roadmap.parse(BASE))
        gate(rm, "M2", [RED, GREEN, FEAT, MOD], today=TODAY)
        # nothing new: unticks only the module so its check can rerun (changed files at signoff)
        self.assertIsNone(gate(rm, "M2", [], today=TODAY, reopen=True))
        self.assertFalse(rm.items["M2"].done)
        self.assertTrue(rm.items["M2.1"].done)
        gate(rm, "M2", [RED, GREEN, FEAT, MOD], today=TODAY)
        text = rm.render().replace("## Backlog", "- [ ] M2.2 F Fix login copy\n## Backlog")
        rm = Roadmap.parse(text)
        self.assertIsNone(gate(rm, "M2", [], today=TODAY, reopen=True))
        m = rm.items["M2"]
        self.assertFalse(m.done)
        self.assertNotIn("gate", m.fields)
        self.assertEqual(m.fields["depends"], "M1")
        self.assertTrue(rm.items["M2.1"].done)
        self.assertEqual(rm.items["M2.1"].fields["gate"], "f1")
        self.assertTrue(rm.items["M2.1.1"].done)

    def test_reopen_refuses_signed_off_module(self):
        rm = Roadmap.parse(signed(BASE))
        with self.assertRaises(GateError):
            gate(rm, "M2", [], today=TODAY, reopen=True)

    def test_verify_catches_hand_tick(self):
        text = ("Version: 0.0.0.0\n### [ ] M2 A | depends: none\n- [ ] M2.1 F f\n"
                "  - [x] M2.1.1 T t | test: tests/test_pw.py | red: aaaaaaaaaaaa | green: g1\n")
        msgs = verify(Roadmap.parse(text), [RED, GREEN])
        self.assertEqual(len(msgs), 1)
        self.assertIn("M2.1.1", msgs[0])
        self.assertEqual(verify(Roadmap.parse(text.replace("aaaaaaaaaaaa", "r1")), [RED, GREEN]), [])
        self.assertEqual(len(verify(Roadmap.parse(text.replace("aaaaaaaaaaaa", "r1")), [GREEN, RED])), 1)

    def test_verify_catches_missing_gate(self):
        msgs = verify(Roadmap.parse("### [x] M1 A | depends: none\n"), [])
        self.assertEqual(len(msgs), 1)
        self.assertIn("M1", msgs[0])

    def test_verify_accepts_baseline(self):
        text = ("Version: 0.0.0.0\n### [x] M1 Existing | gate: baseline | signoff: baseline\n"
                "### [ ] M2 New | depends: M1\n- [x] M2.1 F f | gate: f1\n"
                "  - [x] M2.1.1 T t | test: tests/test_pw.py | red: r1 | green: g1\n")
        rm = Roadmap.parse(text)
        self.assertEqual(verify(rm, [RED, GREEN, FEAT]), [])
        self.assertIs(gate(rm, "M2", [RED, GREEN, FEAT, MOD], today=TODAY), MOD)


TASK2 = "  - [ ] M2.1.2 T Lockout | test: tests/test_lock.py\n"
RED2 = {"id": "r2", "item": "M2.1.2", "passed": False, "exit_code": 1, "error": None,
        "files": {"tests/test_lock.py": "h"}}
GREEN2 = {"id": "g2", "item": "M2.1.2", "passed": True, "exit_code": 0, "error": None,
          "files": {"tests/test_lock.py": "h"}}
BOTH = {"tests/test_pw.py": "h2", "tests/test_lock.py": "h"}
FEAT2 = {**FEAT, "id": "f2", "files": BOTH}
MOD2 = {**MOD, "id": "m2", "files": BOTH}
# hand-written module M2 with one feature and one task, used by the verify probes
PROBE = ("Version: 0.0.0.0\n### [x] M1 Old | gate: baseline | signoff: baseline\n"
         "### [ ] M2 New | depends: M1\n- [x] M2.1 F f | gate: {fgate}\n"
         "  - [{tmark}] M2.1.1 T t | test: tests/test_pw.py{tfields}\n")
TICKED = " | red: r1 | green: g1"


class GateHoleTests(unittest.TestCase):
    def test_reopen_first_then_new_task_reopens_feature(self):
        rm = Roadmap.parse(BASE)
        log = [RED, GREEN, FEAT, MOD]
        for item in ("M2.1.1", "M2.1", "M2"):
            gate(rm, item, log, today=TODAY)
        gate(rm, "M2", [], today=TODAY, reopen=True)  # reopened before the fix task was added
        rm = Roadmap.parse(rm.render().replace("## Backlog\n", TASK2 + "## Backlog\n"))
        gate(rm, "M2", [], today=TODAY, reopen=True)
        self.assertFalse(rm.items["M2.1"].done)
        with self.assertRaisesRegex(GateError, "not gated"):  # all ticked but module ungated: nothing to reopen
            gate(gated_children(Roadmap.parse(BASE)), "M2", [], today=TODAY, reopen=True)

    def test_reopen_unticks_feature_with_new_task(self):
        rm = Roadmap.parse(BASE)
        log = [RED, GREEN, FEAT, MOD]
        gate(rm, "M2.1.1", log, today=TODAY)
        gate(rm, "M2.1", log, today=TODAY)
        gate(rm, "M2", log, today=TODAY)
        rm = Roadmap.parse(rm.render().replace("## Backlog\n", TASK2 + "## Backlog\n"))
        gate(rm, "M2", [], today=TODAY, reopen=True)
        f = rm.items["M2.1"]
        self.assertFalse(f.done)
        self.assertNotIn("gate", f.fields)
        self.assertTrue(rm.items["M2.1.1"].done)
        log += [MOD2]
        with self.assertRaises(GateError):
            gate(rm, "M2", log, today=TODAY)
        with self.assertRaises(GateError):
            gate(rm, "M2.1", log + [FEAT2], today=TODAY)
        log += [RED2, GREEN2]
        gate(rm, "M2.1.2", log, today=TODAY)
        with self.assertRaises(GateError):
            gate(rm, "M2", log + [MOD2], today=TODAY)
        log += [FEAT2]
        self.assertIs(gate(rm, "M2.1", log, today=TODAY), FEAT2)
        log += [MOD2]
        self.assertIs(gate(rm, "M2", log, today=TODAY), MOD2)

    def test_module_gate_and_signoff_need_every_descendant_done(self):
        # hand state: module and feature ticked, a task under them is not
        text = BASE.replace("- [ ] M2.1 F Sign in", "- [x] M2.1 F Sign in | gate: f1")
        text = text.replace("  - [ ] M2.1.1 T Password verify service | test: tests/test_pw.py",
                            "  - [x] M2.1.1 T Password verify service | test: tests/test_pw.py | red: r1 | green: g1\n"
                            + TASK2.rstrip("\n"))
        with self.assertRaisesRegex(GateError, "M2.1.2"):
            gate(Roadmap.parse(text), "M2", [RED, GREEN, FEAT, MOD], today=TODAY)
        done = Roadmap.parse(text.replace("### [ ] M2 Sessions | depends: M1",
                                          "### [x] M2 Sessions | depends: M1 | gate: m1"))
        with self.assertRaisesRegex(GateError, "M2.1.2"):
            gate(done, "M2", [], today=TODAY, signoff=True, approved=True)
        self.assertNotIn("signoff", done.items["M2"].fields)

    def test_baseline_only_on_signed_off_module(self):
        text = PROBE.format(fgate="baseline", tmark=" ", tfields="")
        rm = Roadmap.parse(text)
        msgs = verify(rm, [])
        self.assertEqual(len(msgs), 1)
        self.assertIn("M2.1", msgs[0])
        with self.assertRaises(GateError):
            gate(rm, "M2", [MOD], today=TODAY)
        # feature baseline with its task properly gated is still missing evidence
        rm = Roadmap.parse(PROBE.format(fgate="baseline", tmark="x", tfields=TICKED))
        self.assertEqual(len(verify(rm, [RED, GREEN])), 1)
        with self.assertRaises(GateError):
            gate(rm, "M2", [RED, GREEN, MOD], today=TODAY)
        # module baseline without signoff: baseline is not accepted
        msgs = verify(Roadmap.parse("### [x] M1 Old | gate: baseline\n"), [])
        self.assertEqual(len(msgs), 1)

    def test_verify_done_parent_needs_done_children(self):
        rm = Roadmap.parse(PROBE.format(fgate="f1", tmark=" ", tfields=""))
        msgs = verify(rm, [FEAT])
        self.assertEqual(len(msgs), 1)
        self.assertIn("M2.1", msgs[0])
        with self.assertRaises(GateError):
            gate(rm, "M2", [FEAT, MOD], today=TODAY)

    def test_verify_parent_gate_after_child_evidence(self):
        rm = Roadmap.parse(PROBE.format(fgate="f1", tmark="x", tfields=TICKED))
        self.assertEqual(verify(rm, [RED, GREEN, FEAT]), [])
        msgs = verify(rm, [FEAT, RED, GREEN])
        self.assertEqual(len(msgs), 1)
        self.assertIn("M2.1", msgs[0])
        with self.assertRaises(GateError):
            gate(rm, "M2", [FEAT, RED, GREEN, MOD], today=TODAY)
        self.assertIs(gate(rm, "M2", [RED, GREEN, FEAT, MOD], today=TODAY), MOD)

    def test_verify_signoff_needs_done(self):
        msgs = verify(Roadmap.parse("### [ ] M1 Old | signoff: x\n"), [])
        self.assertEqual(len(msgs), 1)
        self.assertIn("M1", msgs[0])

    def test_depends_needs_done_module(self):
        text = PROBE.format(fgate="f1", tmark="x", tfields=TICKED).replace(
            "### [x] M1 Old | gate: baseline | signoff: baseline", "### [ ] M1 Old | signoff: x")
        rm = Roadmap.parse(text)
        with self.assertRaisesRegex(GateError, "M1"):
            gate(rm, "M2", [RED, GREEN, FEAT, MOD], today=TODAY)
        self.assertFalse(rm.items["M2"].done)


EVAL = BASE.replace("T Password verify service | test: tests/test_pw.py",
                    "E Compare hashers | report: docs/decisions/hash.md")
RAN = {"id": "e1", "item": "M2.1.1", "passed": True, "exit_code": 0, "error": None,
       "files": {"docs/decisions/hash.md": "h", "bench.py": "h"}}


class EvaluationTests(unittest.TestCase):
    def test_parse_rejects_test_and_report_together(self):
        with self.assertRaisesRegex(RoadmapError, r"line 11.*report"):
            Roadmap.parse(BASE.replace("test: tests/test_pw.py", "test: tests/test_pw.py | report: d.md"))

    def test_gate_needs_passing_check_that_tracked_the_report(self):
        for checks in ([], [{**RAN, "passed": False, "exit_code": 1}], [{**RAN, "files": {"bench.py": "h"}}]):
            rm = Roadmap.parse(EVAL)
            with self.assertRaisesRegex(GateError, "docs/decisions/hash.md"):
                gate(rm, "M2.1.1", checks, today=TODAY, approved=True)
            self.assertEqual(rm.render(), EVAL)

    def test_gate_needs_approval(self):
        rm = Roadmap.parse(EVAL)
        with self.assertRaisesRegex(GateError, "approv"):
            gate(rm, "M2.1.1", [RAN], today=TODAY)
        self.assertEqual(rm.render(), EVAL)

    def test_gate_ticks_without_red(self):
        rm = Roadmap.parse(EVAL.replace("Version: 0.2.3.4", "Version: 0.1.1.1"))
        self.assertIs(gate(rm, "M2.1.1", [RAN], today=TODAY, approved=True), RAN)
        t = rm.items["M2.1.1"]
        self.assertEqual((t.done, t.fields["green"], t.fields["decided"]), (True, "e1", TODAY))
        self.assertNotIn("red", t.fields)
        self.assertEqual(rm.version, "0.1.1.1")
        self.assertEqual(verify(rm, [RAN], [t]), [])
        self.assertIn("| green: e1 | decided: 2026-12-13", rm.render())

    def test_verify_catches_hand_ticked_evaluation(self):
        rm = Roadmap.parse(EVAL.replace("- [ ] M2.1.1 E", "- [x] M2.1.1 E"))
        self.assertTrue(any(m.startswith("M2.1.1: decision evidence") for m in verify(rm, [RAN])))

    def test_feature_gate_does_not_ask_for_the_report(self):
        rm = Roadmap.parse(EVAL)
        gate(rm, "M2.1.1", [RAN], today=TODAY, approved=True)
        feat = {**FEAT, "files": {"bench.py": "h"}}
        self.assertIs(gate(rm, "M2.1", [RAN, feat], today=TODAY), feat)

    def test_position_runs_then_asks_for_approval(self):
        rm = Roadmap.parse(EVAL)
        step, item, action = position(rm, [])
        self.assertEqual((step, item), ("3.4", "M2.1.1"))
        self.assertIn("Run the comparison", action)
        self.assertIn("approve decision M2.1.1", position(rm, [RAN])[2])


PLAT = BASE.replace("M2 Sessions | depends: M1", "M2 Sessions | depends: M1 | platforms: win32, linux")
WIN, LINUX = {**MOD, "id": "mw", "platform": "win32"}, {**MOD, "id": "ml", "platform": "linux"}


class PlatformTests(unittest.TestCase):
    def test_module_gate_needs_every_platform(self):
        rm = gated_children(Roadmap.parse(PLAT))
        with self.assertRaisesRegex(GateError, "on linux"):
            gate(rm, "M2", [RED, GREEN, FEAT, WIN], today=TODAY)
        self.assertFalse(rm.items["M2"].done)
        rm.items["M2"].fields.update(hunted=TODAY, docs="none")
        self.assertIn("on linux", position(rm, [RED, GREEN, FEAT, WIN])[2])
        self.assertEqual(position(rm, [RED, GREEN, FEAT, WIN, LINUX])[2], "Gate module M2.")

    def test_module_gate_records_each_platform(self):
        rm = gated_children(Roadmap.parse(PLAT))
        checks = [RED, GREEN, FEAT, LINUX, WIN]
        self.assertIs(gate(rm, "M2", checks, today=TODAY), WIN)
        f = rm.items["M2"].fields
        self.assertEqual((f["gate"], f["gate-linux"]), ("mw", "ml"))
        self.assertEqual(verify(rm, checks, [rm.items["M2"]]), [])
        self.assertIn("| gate: mw | gate-linux: ml", rm.render())

    def test_platform_check_must_follow_feature_gate(self):
        rm = gated_children(Roadmap.parse(PLAT))
        with self.assertRaisesRegex(GateError, "on linux"):
            gate(rm, "M2", [RED, GREEN, LINUX, FEAT, WIN], today=TODAY)

    def test_verify_catches_missing_platform_evidence(self):
        rm = gated_children(Roadmap.parse(PLAT))
        gate(rm, "M2", [RED, GREEN, FEAT, LINUX, WIN], today=TODAY)
        del rm.items["M2"].fields["gate-linux"]
        self.assertEqual(verify(rm, [RED, GREEN, FEAT, LINUX, WIN], [rm.items["M2"]]),
                         ["M2: gate evidence for linux missing or does not match the check log"])

    def test_reopen_clears_every_platform_gate(self):
        text = PLAT.replace("## Backlog", "  - [ ] M2.1.2 T More | test: t2.py\n## Backlog")
        rm = Roadmap.parse(text)
        for item, fields in (("M2.1.1", {"red": "r1", "green": "g1"}), ("M2.1", {"gate": "f1"}),
                             ("M2", {"gate": "mw", "gate-linux": "ml"})):
            rm.items[item].done = True
            rm.items[item].fields.update(fields)
        gate(rm, "M2", [], today=TODAY, reopen=True)
        self.assertEqual(rm.items["M2"].fields, {"depends": "M1", "platforms": "win32, linux"})
        self.assertNotIn("gate", rm.items["M2.1"].fields)

    def test_module_without_platforms_accepts_any_platform(self):
        rm = gated_children(Roadmap.parse(BASE))
        self.assertIs(gate(rm, "M2", [RED, GREEN, FEAT, LINUX], today=TODAY), LINUX)


class SliceTests(unittest.TestCase):
    def test_slice_keeps_modules_and_only_the_current_items(self):
        text = rm_text = Roadmap.parse(BASE).slice("M2")
        self.assertIn("### [x] M1 Auth core", text)
        self.assertNotIn("M1.1 F Register user", text)
        self.assertIn("  - [ ] M2.1.1 T Password verify service", text)
        self.assertIn("## Milestone A: Accounts", text)
        self.assertIn("- [ ] F Password reset", text)
        self.assertTrue(rm_text.startswith("Version: 0.2.3.4"))

    def test_slice_of_a_large_roadmap_stays_small(self):
        lines = ["# Roadmap", "", "Version: 0.0.0.0", ""]
        for m in range(1, 41):
            lines.append(f"### [ ] 0.{m} M{m} Module | depends: none")
            for f in range(1, 6):
                lines.append(f"- [ ] 0.{m}.{f} F Feature")
                lines += [f"  - [ ] 0.{m}.{f}.{t} T Task | test: tests/t{m}_{f}.rs" for t in range(1, 6)]
        rm = Roadmap.parse("\n".join(lines + ["## Backlog", ""]))
        self.assertEqual(len([i for i in rm.items.values() if i.kind == "task"]), 1000)
        self.assertLess(len(rm.slice("M7").split("\n")), 100)

    def test_tasks_in_one_feature_may_share_a_test_file(self):
        text = BASE.replace("## Backlog", "  - [ ] M2.1.2 T Second | test: tests/test_pw.py\n## Backlog")
        rm = Roadmap.parse(text)
        second = [{**RED, "id": "r2", "item": "M2.1.2"}, {**GREEN, "id": "g2", "item": "M2.1.2"}]
        gate(rm, "M2.1.1", [RED, GREEN], today=TODAY)
        gate(rm, "M2.1.2", [RED, GREEN] + second, today=TODAY)
        self.assertIs(gate(rm, "M2.1", [RED, GREEN] + second + [FEAT], today=TODAY), FEAT)


if __name__ == "__main__":
    unittest.main()
