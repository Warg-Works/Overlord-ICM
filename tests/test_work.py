from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402

FAIL, PASS = "raise SystemExit(1)\n", "pass\n"
TASK = "  - [ ] M1.1.1 T Adds two numbers | test: check_x.py\n"
LOOP = "overlord/3_development_loop/{}/skills.md"


class WorkFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.info = workspace.make_workspace(Path(tmp.name))
        self.root = Path(tmp.name)
        self.docs = self.root / "overlord" / "docs"
        (self.docs / "scope-and-acceptance.md").write_text(
            "# Scope and Acceptance\n\n## In Scope\n- FR-1: Add numbers\n## Deferred\n", encoding="utf-8")
        for name, body in {"main.py": "print(1 + 1)\n", "check_ok.py": PASS,
                           "check_fail.py": FAIL, "check_x.py": FAIL}.items():
            (self.root / name).write_text(body, encoding="utf-8")
        self.write_roadmap()

    def write_roadmap(self, tasks=TASK, version="0.0.0.0"):
        (self.docs / "roadmap.md").write_text(
            f"# Roadmap\n\nVersion: {version}\n\n### [ ] M1 Core | depends: none\n"
            f"- [ ] M1.1 F Add numbers\n{tasks}## Backlog\n", encoding="utf-8")

    def roadmap(self):
        return (self.docs / "roadmap.md").read_text(encoding="utf-8")

    def cursor(self, step, step_file, action="Continue.", gate=False):
        workspace.set_cursor(self.info, step, step_file, action)
        if gate:
            self.info.write_text(self.info.read_text(encoding="utf-8") + "\n" + work.CHECK_GATE + "\n", encoding="utf-8")

    def check(self, item=None, script="check_x.py", kind="behavior"):
        return work.work("check", path=self.info, command=["python3", script], files=[script, "main.py"],
                         kind=kind, item=item)

    def red_green(self):
        self.cursor("3.4", LOOP.format("4_build_task"))
        self.assertFalse(self.check("M1.1.1")["passed"])
        (self.root / "check_x.py").write_text(PASS, encoding="utf-8")
        self.assertTrue(self.check("M1.1.1")["passed"])

    def test_approve_design_requires_roadmap_module(self):
        (self.docs / "roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n## Backlog\n", encoding="utf-8")
        (self.docs / "design-record.md").write_text("# Design Record\n\nOne screen.\n", encoding="utf-8")
        self.cursor("2.6", "overlord/2_architecture_and_planning/6_roadmap/skills.md", work.DESIGN_REVIEW)
        r = work.work("approve_design", path=self.info, approved=True)
        self.assertIn("no modules", r["error"])

    def test_setup_check_enters_loop(self):
        self.write_roadmap(tasks="", version="0.0.0.7")
        self.cursor("2.7", "overlord/2_architecture_and_planning/7_set_up_project/skills.md", gate=True)
        r = self.check(script="main.py", kind="startup")
        self.assertEqual((r["step"], r["item"]), ("3.1", "M1"), r)
        self.assertIn("Version: 0.0.0.7", self.roadmap())  # an established project keeps its version
        info = self.info.read_text(encoding="utf-8")
        self.assertIn("- [x] [Stage 2:", info)
        self.assertIn("  - [x] [2.7 ", info)

    def test_stage3_check_requires_item(self):
        self.cursor("3.4", LOOP.format("4_build_task"))
        self.assertIn("--id", self.check()["error"])

    def test_task_gate_red_green(self):
        self.red_green()
        r = work.work("gate", path=self.info, item="M1.1.1")
        self.assertNotIn("error", r, r)
        self.assertRegex(self.roadmap(), r"  - \[x\] M1\.1\.1 .*red: \w+.*green: \w+")
        self.assertEqual((r["version"], r["step"]), ("0.0.0.0", "3.5"))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])

    def test_gate_refuses_when_files_changed_after_green(self):
        self.red_green()
        before = self.roadmap()
        (self.root / "check_x.py").write_text("pass  # edited\n", encoding="utf-8")
        self.assertIn("changed", work.work("gate", path=self.info, item="M1.1.1")["error"])
        self.assertEqual(self.roadmap(), before)

    def test_last_signoff_moves_to_finalization(self):
        self.gate_module()
        workspace.inspect(self.info)
        self.assertIn("approv", work.work("gate", path=self.info, item="M1", signoff=True)["error"])
        r = work.work("gate", path=self.info, item="M1", signoff=True, approved=True)
        self.assertEqual(r["step"], "4.1", r)
        self.assertIn("- [x] [Stage 3:", self.info.read_text(encoding="utf-8"))

    def gate_module(self):
        self.red_green()
        for item in ("M1.1.1", "M1.1", "M1"):
            if item != "M1.1.1":
                self.assertTrue(self.check(item)["passed"])
            self.assertNotIn("error", work.work("gate", path=self.info, item=item))

    def test_check_id_refused_outside_stage3(self):
        self.cursor("2.7", "overlord/2_architecture_and_planning/7_set_up_project/skills.md", gate=True)
        self.assertIn("Stage 3", self.check("M1.1.1", script="main.py", kind="startup")["error"])

    def test_gate_refuses_item_of_another_module(self):
        later = "### [ ] M2 Later | depends: M1\n- [ ] M2.1 F More\n  - [ ] M2.1.1 T y | test: check_x.py\n"
        self.write_roadmap(tasks=TASK + later)
        # run M2.1.1 red/green while M1 reads as signed off, then restore the real roadmap
        (self.docs / "roadmap.md").write_text(self.roadmap().replace(
            "### [ ] M1 Core | depends: none", "### [x] M1 Core | gate: baseline | signoff: baseline"), encoding="utf-8")
        self.cursor("3.4", LOOP.format("4_build_task"))
        self.assertFalse(self.check("M2.1.1")["passed"])
        (self.root / "check_x.py").write_text(PASS, encoding="utf-8")
        self.assertTrue(self.check("M2.1.1")["passed"])
        self.write_roadmap(tasks=TASK + later)
        r = work.work("gate", path=self.info, item="M2.1.1")
        self.assertIn("module M1", r.get("error", ""), r)
        self.assertIn("Version: 0.0.0.0", self.roadmap())

    def test_reopen_through_work(self):
        self.gate_module()
        (self.docs / "roadmap.md").write_text(self.roadmap().replace(
            "## Backlog", "  - [ ] M1.1.2 T More | test: check_ok.py\n## Backlog"), encoding="utf-8")
        r = work.work("gate", path=self.info, item="M1", reopen=True)
        self.assertEqual((r.get("error"), r["step"], r["item"]), (None, "3.4", "M1.1.2"), r)
        self.assertIn("### [ ] M1 Core", self.roadmap())

    def test_stage3_check_moves_cursor(self):
        self.cursor("3.1", LOOP.format("1_finalize_module_plan"))
        self.assertFalse(self.check("M1.1.1")["passed"])
        r = intake.resume(self.info)
        self.assertEqual((r["step"], r["step_file"]), ("3.4", LOOP.format("4_build_task")))

    def test_assignment_follows_red(self):
        cfg = self.root / "overlord" / "_config" / "assignments.md"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace(
            "| `3.4-code` | 3.4 Write the code | any | |", "| `3.4-code` | 3.4 Write the code | codex | gpt-5 |"), encoding="utf-8")
        self.cursor("3.1", LOOP.format("1_finalize_module_plan"))
        self.assertEqual(intake.resume(self.info)["assigned"]["key"], "3-plan")
        self.assertFalse(self.check("M1.1.1")["passed"])
        want = {"key": "3.4-code", "harness": "codex", "model": "gpt-5", "effort": "", "approval": "auto", "role": "builder", "session": "one for each module"}
        self.assertEqual(intake.resume(self.info)["assigned"], want)
        self.assertEqual(work.work("resume", path=self.info)["assigned"], want)

    def test_signoff_recovers_after_changed_files(self):
        self.gate_module()
        (self.root / "main.py").write_text("print(3)\n", encoding="utf-8")
        r = work.work("gate", path=self.info, item="M1", reopen=True)
        self.assertEqual((r.get("error"), r["step"]), (None, "3.6"), r)
        self.assertTrue(self.check("M1")["passed"])
        self.assertNotIn("error", work.work("gate", path=self.info, item="M1"))
        workspace.inspect(self.info)
        r = work.work("gate", path=self.info, item="M1", signoff=True, approved=True)
        self.assertEqual((r.get("error"), r["step"]), (None, "4.1"), r)

    def test_signoff_refuses_changed_module_check_files(self):
        self.gate_module()
        (self.root / "main.py").write_text("print(3)\n", encoding="utf-8")
        r = work.work("gate", path=self.info, item="M1", signoff=True, approved=True)
        self.assertIn("Checked files changed: main.py. Run check --id=M1, ", r.get("error", ""), r)
        self.assertNotIn("signoff", self.roadmap())

    def test_validation_and_handoff_phases(self):
        self.write_roadmap(version="0.0.1.0")
        self.cursor("4.1", "overlord/4_finalization/1_full_test_suite/skills.md", gate=True)
        for phase, markdown, step in (("testing", "All passed.", "4.3"),
                                      ("validation", "FR-1: adds numbers.", "5.1"),
                                      ("handoff", "Run python3 main.py.", None)):
            c = self.check(script="check_ok.py")
            self.assertTrue(c["passed"], c)
            r = work.work("checkpoint", path=self.info, phase=phase, outcome="passed", markdown=markdown,
                          check_id=c["check_id"], files=["check_ok.py"], approved=phase == "handoff")
            self.assertNotIn("error", r, r)
            self.assertEqual(r["step"] if step else r["status"], step or "Complete")
        self.assertIn("Version: 0.1.0\n", self.roadmap())
        # A retry after a lost info.md write must not bump the milestone again.
        self.cursor("5.1", "overlord/5_handoff_and_deployment/1_prepare_deliverable/skills.md")
        r = work.work("checkpoint", path=self.info, phase="handoff", outcome="passed", markdown="Run python3 main.py.",
                      check_id=c["check_id"], files=["check_ok.py"], approved=True)
        self.assertNotIn("error", r, r)
        self.assertIn("Version: 0.1.0\n", self.roadmap())


if __name__ == "__main__":
    unittest.main()
