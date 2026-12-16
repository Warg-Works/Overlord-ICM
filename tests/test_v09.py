"""Finer steps of v0.9: the design in parts, the bug hunt, and tests and code by different models."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roadmap  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
from project_files import source_tree  # noqa: E402
from test_v03 import FAIL, PASS  # noqa: E402
from test_v06 import Loop  # noqa: E402

PLAN = """# Roadmap

Version: 0.0.0.0

### [ ] M1 Core | depends: none
- [ ] M1.1 F Sum
  - [ ] M1.1.1 T Adds | test: a.py
  - [ ] M1.1.2 T Subtracts | test: b.py
"""


def red(item, path):
    return {"item": item, "id": item, "passed": False, "exit_code": 1, "error": None, "files": {path: "h"}, "kind": "behavior"}


class Hunt(Loop):
    def features(self):
        self.green()
        for item in ("M1.1.1", "M1.1"):
            self.check(item)
            result = self.gate(item)
            self.assertNotIn("error", result)
        return result

    def add(self, lines):
        board = self.docs / "roadmap.md"
        text = board.read_text(encoding="utf-8")
        head, mark, tail = text.partition("\n## Backlog")
        board.write_text(head.rstrip("\n") + "\n" + lines + mark + tail, encoding="utf-8")

    def build(self, task, feature):
        self.write("check_x.py", FAIL)
        self.check(task)
        self.write("check_x.py", PASS)
        for item in (task, feature):
            self.check(item)
            self.assertNotIn("error", self.gate(item))

    def test_it_comes_before_the_module_is_tested(self):
        self.assertIn("Open: M1.1", self.hunt("passed")["error"])
        r = self.features()
        self.assertEqual((r["step"], r["assigned"]["key"]), ("3.6", "3.6-hunt"))
        given = self.hunt()["reviewer"]
        self.assertTrue((self.root / given["read"]).is_file())
        self.assertIn("/hunt/", given["read"])
        r = self.hunt("passed", "No bugs found.")
        self.assertEqual(r["assigned"]["key"], "3.6-docs")
        self.assertEqual(self.document()["assigned"]["key"], "3.6-test")
        self.assertIn("bug hunt, passed", self.log("reviews/M1.md"))
        self.check("M1")
        r = self.gate("M1")
        self.assertEqual((r.get("error"), r["assigned"]["key"]), (None, "3.6-review"))

    def test_found_bugs_become_tasks_and_another_hunt(self):
        self.features()
        r = self.hunt("failed", "main.py:1 is wrong")
        self.assertEqual((r["step"], r["assigned"]["key"]), ("3.3", "3-plan"))
        self.assertIn("reviews/M1.md", r["next_action"])
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.4-test")
        self.build("M1.2.1", "M1.2")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.6-hunt")
        self.assertEqual(self.hunt("passed")["assigned"]["key"], "3.6-docs")

    def test_wrong_findings_need_no_task(self):
        self.features()
        self.hunt("failed", "x")
        self.assertEqual(self.hunt("passed", "It was the test.")["assigned"]["key"], "3.6-docs")

    def test_a_task_in_a_finished_feature_reopens_it(self):
        self.features()
        self.hunt("failed", "x")
        self.add("  - [ ] M1.1.2 T Zero | test: check_x.py\n")
        self.assertIn("gate --id M1 --reopen", work.work("resume", path=self.info)["next_action"])
        self.assertIn("finished", self.gate("M1.1.2")["error"])
        self.assertNotIn("error", self.gate("M1", reopen=True))
        self.build("M1.1.2", "M1.1")
        self.assertEqual(work.work("resume", path=self.info)["assigned"]["key"], "3.6-hunt")

    def test_a_fix_after_signoff_can_be_hunted(self):
        self.gated()
        self.review("passed")
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))
        self.add("- [ ] M1.2 F Fix: zero\n  - [ ] M1.2.1 T Zero | test: check_x.py\n")
        self.build("M1.2.1", "M1.2")
        self.assertIn("M1.2", self.hunt()["reviewer"]["only"])
        r = self.hunt("passed")
        self.assertEqual((r.get("error"), r["step"]), (None, "4.1"))

    def test_only_in_the_development_loop(self):
        workspace.set_cursor(self.info, "2.6", "overlord/2_architecture_and_planning/6_roadmap/skills.md", "Go.")
        for action in ("module_ui", "document", "hunt", "review"):
            with self.subTest(action):
                r = work.work(action, path=self.info, item="M1", outcome="skipped", markdown="x", approved=True)
                self.assertIn("Stage 3", r["error"])
                self.assertEqual(r["step"], "2.6")

    def test_only_the_user_skips_it(self):
        self.features()
        self.assertIn("only the user", self.hunt("skipped", "")["error"])
        self.assertEqual(self.hunt("skipped", "", approved=True)["assigned"]["key"], "3.6-docs")
        self.assertIn("hunted: skipped", self.roadmap())

    def test_a_module_reviewed_before_is_not_hunted_again(self):
        rm = roadmap.Roadmap.parse(PLAN.replace("depends: none", "depends: none | gate: x | inspected: 2026-12-01").replace("[ ]", "[x]"))
        self.assertEqual(roadmap.position(rm, [])[0], "3.7")


class BeforePushing(Loop):
    def test_code_changed_after_the_hunt_is_hunted_too(self):
        self.repository()
        self.gated()
        self.assertEqual(self.review("passed")["step"], "3.7")
        self.write("extra.py", "print('new')\n")  # nobody added it to git yet
        r = work.work("resume", path=self.info)
        self.assertIn("after the bug hunt", self.gate("M1", signoff=True, approved=True)["error"])
        given = self.hunt()["reviewer"]
        self.assertIn("only", given)
        shown = self.asked(*given["changes"].split()[1:])
        self.assertIn("extra.py", shown)
        self.assertNotIn("check_x.py", shown)
        self.assertEqual(self.hunt("passed")["step"], "3.7", r)
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))

    def test_a_failed_second_hunt_stops_the_signoff(self):
        self.repository()
        self.gated()
        self.review("passed")
        self.write("extra.py", "1/0\n")
        self.assertEqual(self.hunt("failed", "extra.py:1")["step"], "3.3")
        self.assertIn("bug hunt", self.gate("M1", signoff=True, approved=True)["error"])

    def test_the_hunter_gets_files_that_are_not_in_git_yet(self):
        self.repository()
        self.green()
        self.assertIn("committed", self.gate("M1.1.1", commit=True))
        self.write("late.py", "print(1)\n")
        shown = subprocess.run(self.hunt()["reviewer"]["changes"].replace('"', ""), cwd=self.root, capture_output=True, text=True, shell=os.name == "nt") \
            if os.name == "nt" else subprocess.run(self.hunt()["reviewer"]["changes"], cwd=self.root, capture_output=True, text=True, shell=True)
        self.assertIn("late.py", shown.stdout)
        self.assertNotIn("roadmap.md", shown.stdout)
        self.assertIn("late.py", self.review()["reviewer"]["not_in_git_yet"])

    def test_what_is_not_the_code_of_this_project_does_not_count(self):
        self.repository()
        before = source_tree(self.root)
        self.write(".claude/settings.local.json", "{}")
        self.write("README.md", "# x\n")
        self.assertEqual(source_tree(self.root), before)
        inner = self.root / "part"
        self.write("part/a.py", "a\n")
        part = source_tree(inner)
        self.write("other.py", "b\n")
        self.assertEqual(source_tree(inner), part)
        self.assertNotEqual(source_tree(self.root), before)

    def test_a_file_that_git_cannot_take_hides_no_other(self):
        self.repository()
        subprocess.run(["git", "init", "-q", "nested"], cwd=self.root, check=True)  # without a commit git add fails
        before = source_tree(self.root)
        self.assertTrue(before)
        self.write("n.py", "1\n")
        self.assertNotIn(source_tree(self.root), (before, None, ""))

    def test_without_git_nothing_is_compared(self):
        self.assertEqual(source_tree(self.root), "")

    def test_records_and_pages_are_no_code(self):
        self.repository()
        self.gated()
        self.review("passed")
        staged = self.asked("status", "--porcelain")
        self.write("README.md", "# New words\n")
        self.write("overlord/docs/session-notes.md", "x\n")
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))
        self.assertNotIn("A  ", staged + self.asked("status", "--porcelain"))  # the index is as it was


class Documentation(Loop):
    def test_it_names_pages_of_the_project(self):
        self.green()
        for item in ("M1.1.1", "M1.1"):
            self.check(item)
            self.gate(item)
        self.hunt("passed")
        do = lambda **more: work.work("document", path=self.info, item="M1", **more)
        self.assertIn("--file", do()["error"])
        self.assertIn("reason", do(outcome="skipped")["error"])
        for wrong in ("no.md", "overlord/agent.md", "../x.md"):
            with self.subTest(wrong):
                self.assertIn("not a page", do(files=[wrong])["error"])
        self.write("README.md", "# Sum\n")
        self.assertEqual(do(files=["README.md"])["assigned"]["key"], "3.6-test")
        self.assertIn("- README.md", self.log("reviews/M1.md"))


class ModuleInterface(Loop):
    def setUp(self):
        super().setUp()
        self.write("overlord/docs/design-record.md", "# Design Record\n\nInterface: visual\n")
        self.write("overlord/docs/roadmap.md", "# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 Core | depends: none\n- [ ] M1.1 F Sum\n")

    def do(self, action, **more):
        return work.work(action, path=self.info, item="M1", **more)

    def test_between_features_and_tasks(self):
        rm = work._roadmap(self.info)[1]
        self.assertEqual(roadmap.position(rm, [])[0], "3.2")
        self.assertIn("User experience and User interface", self.do("module_ui")["error"])
        self.write("overlord/docs/modules/M1.md", "# M1\n\n## User experience\n\n## User interface\n\nA field.\n")
        self.assertIn("sections User experience (##)", self.do("module_ui")["error"])
        self.write("overlord/docs/modules/M1.md", "# M1\n\n## User experience\n\nType, see.\n\n## User interface\n\nA field.\n")
        r = self.do("module_ui")
        self.assertEqual((r.get("error"), r["assigned"]["key"]), (None, "3-plan"))
        self.assertIn("ui: planned", self.roadmap())

    def test_a_module_without_one(self):
        self.assertIn("reason", self.do("module_ui", outcome="skipped")["error"])
        self.do("module_ui", outcome="skipped", markdown="Only storage.")
        self.assertIn("ui: none", self.roadmap())

    def test_not_in_a_project_without_screens_nor_for_a_module_with_tasks(self):
        rm = work._roadmap(self.info)[1]
        rm.visual = False
        self.assertEqual(roadmap.position(rm, [])[0], "3.1")
        rm = roadmap.Roadmap.parse(PLAN)
        rm.visual = True
        self.assertEqual(roadmap.position(rm, [])[0], "3.4")


class Apart(unittest.TestCase):
    def test_all_tests_of_a_feature_come_first(self):
        rm = roadmap.Roadmap.parse(PLAN)
        first, both = [red("M1.1.1", "a.py")], [red("M1.1.1", "a.py"), red("M1.1.2", "b.py")]
        self.assertIn("least code to make M1.1.1", roadmap.position(rm, first)[2])
        rm.apart = True
        self.assertIn("failing test for M1.1.2", roadmap.position(rm, first)[2])
        self.assertIn("least code to make M1.1.1", roadmap.position(rm, both)[2])
        rm.items["M1.1.1"].done = True
        self.assertIn("least code to make M1.1.2", roadmap.position(rm, both)[2])

    def test_a_decision_comes_before_the_tests_after_it(self):
        rm = roadmap.Roadmap.parse(PLAN.replace("T Adds | test: a.py", "E Pick a library | report: docs/pick.md"))
        rm.apart = True
        self.assertEqual(roadmap.position(rm, [])[1], "M1.1.1")


class DesignInParts(Loop):
    def setUp(self):
        super().setUp()
        self.write("overlord/docs/scope-and-acceptance.md", "# Scope and Acceptance\n\n## In Scope\n\n- FR-1: Add numbers\n")
        workspace.set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Go.")

    def do(self, action, **options):
        return work.work(action, path=self.info, **options)

    def test_each_part_goes_to_its_model(self):
        self.do("assign", owners=["2-arch=claude-code opus high", "2.5=codex gpt-6.3-astra high", "2.6=claude-code opus high"])
        r = self.do("resume")
        self.assertEqual(r["assigned"]["key"], "2-arch")
        self.assertNotIn("save_design", r["next_action"])
        self.assertIn("Step 2.5 belongs to another model", self.do("save_design", markdown="Flows.", stack_needs=["script"])["error"])
        r = self.do("design_step", to_step="2.5", markdown="## User flows\n\nAdd.\n", stack_needs=["script"])
        self.assertEqual((r.get("error"), r["step"], r["assigned"]["key"]), (None, "2.5", "2.5"))
        self.assertIn("5_ui_and_ux", r["step_file"])
        self.assertIn("Add.", self.log("design-record.md"))
        self.assertIn("--step 2.6", self.do("resume")["next_action"])
        r = self.do("design_step", to_step="2.6")  # nothing new to save: what is there stays
        self.assertEqual((r["step"], r["assigned"]["harness"]), ("2.6", "claude-code"))
        self.assertIn("Add.", self.log("design-record.md"))
        self.assertIn("save_design", self.do("resume")["next_action"])

    def test_one_model_does_it_in_one_go(self):
        self.do("propose_stack", stack_needs=["script"])
        self.assertIn("save_design", self.do("resume")["next_action"])

    def test_any_fits_whoever_does_the_design(self):
        self.do("assign", owners=["2-arch=claude-code opus high"])
        self.do("propose_stack", stack_needs=["script"])
        self.assertIn("save_design", self.do("resume")["next_action"])

    def test_without_an_interface_nobody_waits_for_its_design(self):
        self.do("assign", owners=["2.5=codex"])
        error = self.do("save_design", markdown="Interface: nonvisual\n\nAdd.\n", stack_needs=["script"]).get("error") or ""
        self.assertNotIn("belongs to another model", error)

    def test_refuses_steps_outside_the_design(self):
        for step in ("", "2.7", "3.1"):
            with self.subTest(step):
                self.assertIn("2.1 to 2.6", self.do("design_step", to_step=step, markdown="x")["error"])


if __name__ == "__main__":
    unittest.main()
