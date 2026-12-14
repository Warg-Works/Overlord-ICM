import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import roadmap  # noqa: E402
from roadmap import Roadmap, RoadmapError, is_red, position  # noqa: E402

SAMPLE = """# Roadmap

Version: 0.2.3.4

## Milestone A: Accounts
### [x] 0.1 M1 Auth core | depends: none | gate: 4f2a9c1e0b7d
- [x] 0.1.1 F Register user | gate: 9a8b
  - [x] 0.1.1.1 T User entity + repository | test: tests/test_user.py | red: 1c2d green: 3e4f
### [ ] 0.2 M2 Sessions | depends: 0.1
- [ ] 0.2.1 F Sign in
  - [ ] 0.2.1.1 T Password verify service | test: tests/test_pw.py
## Backlog
- [ ] F Password reset (target: M2) | added 2026-12-20 from feedback
"""


# SAMPLE with module 0.1 signed off, so position() lands in 0.2
BASE = SAMPLE.replace("gate: 4f2a9c1e0b7d\n", "gate: 4f2a9c1e0b7d | signoff: ab\n")


def signed(text):
    return text.replace("### [ ] 0.2 M2 Sessions | depends: 0.1",
                        "### [x] 0.2 M2 Sessions | depends: 0.1 | signoff: ab")


class RoadmapTests(unittest.TestCase):
    def test_parse_items_and_version(self):
        rm = Roadmap.parse(SAMPLE)
        self.assertEqual(rm.version, "0.2.3.4")
        t = rm.items["0.1.1.1"]
        self.assertEqual(t.kind, "task")
        self.assertEqual(t.parent, "0.1.1")
        self.assertEqual(t.fields["test"], "tests/test_user.py")
        self.assertTrue(t.done)
        self.assertEqual(rm.items["0.2"].fields["depends"], "0.1")
        self.assertEqual([m.id for m in rm.modules()], ["0.1", "0.2"])
        self.assertEqual([i.id for i in rm.descendants("0.2")], ["0.2.1", "0.2.1.1"])
        self.assertEqual([i.id for i in rm.children("0.2")], ["0.2.1"])

    def test_parse_rejects_duplicate_id(self):
        with self.assertRaisesRegex(RoadmapError, r"line \d+"):
            Roadmap.parse(SAMPLE + "### [ ] 0.2 again\n")

    def test_parse_rejects_wrong_indent(self):
        with self.assertRaisesRegex(RoadmapError, r"line \d+"):
            Roadmap.parse(SAMPLE.replace("- [ ] 0.2.1 F", "### [ ] 0.2.1 F"))

    def test_parse_rejects_orphan_task(self):
        bad = SAMPLE.replace("- [ ] 0.2.1 F Sign in\n", "")
        with self.assertRaisesRegex(RoadmapError, r"line \d+"):
            Roadmap.parse(bad)

    def test_render_round_trip_preserves_unknown_lines(self):
        rm = Roadmap.parse(SAMPLE)
        self.assertEqual(rm.render(), SAMPLE)
        rm.items["0.2.1.1"].fields["test"] = "t.py"
        a, b = SAMPLE.split("\n"), rm.render().split("\n")
        diff = [(x, y) for x, y in zip(a, b) if x != y]
        self.assertEqual(len(a), len(b))
        self.assertEqual(diff, [("  - [ ] 0.2.1.1 T Password verify service | test: tests/test_pw.py",
                                 "  - [ ] 0.2.1.1 T Password verify service | test: t.py")])

    def test_render_new_key_and_tick(self):
        rm = Roadmap.parse(SAMPLE)
        rm.items["0.2.1.1"].fields["red"] = "abc"
        rm.items["0.2.1.1"].done = True
        self.assertIn("  - [x] 0.2.1.1 T Password verify service | test: tests/test_pw.py | red: abc",
                      rm.render())

    def test_position_plans_module_without_tasks(self):
        text = BASE.replace("  - [ ] 0.2.1.1 T Password verify service | test: tests/test_pw.py\n", "")
        step, item, action = position(Roadmap.parse(text), [])
        self.assertEqual((step, item), ("3.1", "0.2"))
        self.assertIn("0.2", action)

    def test_position_feature_without_tasks(self):
        text = BASE.replace("  - [ ] 0.2.1.1 T Password verify service | test: tests/test_pw.py\n", "")
        text = text.replace("## Backlog", "- [ ] 0.2.2 F Other\n  - [ ] 0.2.2.1 T x | test: a.py\n## Backlog")
        rm = Roadmap.parse(text)
        # 0.2.1 has no tasks but 0.2.2 does
        step, item, _ = position(rm, [])
        self.assertEqual((step, item), ("3.3", "0.2.1"))

    def test_position_red_then_green(self):
        rm = Roadmap.parse(BASE)
        step, item, action = position(rm, [])
        self.assertEqual((step, item), ("3.4", "0.2.1.1"))
        self.assertIn("failing test", action)
        red = {"id": "c1", "item": "0.2.1.1", "passed": False, "exit_code": 1,
               "error": None, "files": {"tests/test_pw.py": "h"}}
        step, item, action = position(rm, [red])
        self.assertEqual(step, "3.4")
        self.assertIn("pass", action)

    def test_position_feature_then_module_then_user_check(self):
        rm = Roadmap.parse(BASE)
        rm.items["0.2.1.1"].done = True
        self.assertEqual(position(rm, [])[:2], ("3.5", "0.2.1"))
        rm.items["0.2.1"].done = True
        self.assertEqual(position(rm, [])[:2], ("3.6", "0.2"))
        rm.items["0.2"].done = True
        rm.items["0.2"].fields["gate"] = "ff"
        self.assertEqual(position(rm, [])[:2], ("3.7", "0.2"))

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


if __name__ == "__main__":
    unittest.main()
