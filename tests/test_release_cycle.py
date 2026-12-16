"""A second release after handoff: archive the first scope, plan new modules, finalize again."""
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
LOOP = "overlord/3_development_loop/4_build_task/skills.md"
MARK = "<!-- overlord-release 1 -->"


class ReleaseCycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.info = workspace.make_workspace(self.root)
        self.docs = self.root / "overlord" / "docs"
        self.write("scope-and-acceptance.md", "# Scope and Acceptance\n\n## In Scope\n- FR-1: Add numbers\n## Deferred\n")
        self.write("functional-requirements.md", "# Functional Requirements\n\n- FR-1: Add numbers\n")
        for name, body in {"main.py": "print(1 + 1)\n", "check_ok.py": PASS, "check_x.py": FAIL, "check_y.py": FAIL}.items():
            (self.root / name).write_text(body, encoding="utf-8")
        self.write("roadmap.md", "# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] 0.1 M1 Core | depends: none\n"
                   "- [ ] 0.1.1 F Add numbers\n  - [ ] 0.1.1.1 T Adds | test: check_x.py\n## Backlog\n")
        self.write("design-record.md", "# Design Record\n\nThe first design.\n")
        workspace.set_cursor(self.info, "3.4", LOOP, "Continue.")
        self.info.write_text(self.info.read_text(encoding="utf-8") + "\n" + work.CHECK_GATE + "\n", encoding="utf-8")

    def write(self, name, text):
        (self.docs / name).write_text(text, encoding="utf-8")

    def read(self, name):
        return (self.docs / name).read_text(encoding="utf-8")

    def do(self, action, **more):
        return work.work(action, path=self.info, **more)

    def check(self, item=None, script="check_ok.py", kind="behavior"):
        return self.do("check", command=["python3", script], files=[script, "main.py"], kind=kind, item=item)

    def build(self, module, script):
        """Red, green, then gate task, feature and module, and sign the module off."""
        task = f"{module}.1.1"
        self.assertFalse(self.check(task, script)["passed"])
        (self.root / script).write_text(PASS, encoding="utf-8")
        for item in (task, f"{module}.1", module):
            self.assertTrue(self.check(item, script)["passed"])
            self.assertNotIn("error", self.do("gate", item=item))
        workspace.inspect(self.info, module)
        return self.do("gate", item=module, signoff=True, approved=True)

    def finalize(self, criterion):
        """Testing, validation and handoff checkpoints; returns the testing check id."""
        first = None
        for phase, markdown in (("testing", "All passed."), ("validation", f"{criterion}: observed."),
                                ("handoff", "Run python3 main.py.")):
            c = self.check()
            self.assertTrue(c["passed"], c)
            first = first or c["check_id"]
            r = self.do("checkpoint", phase=phase, outcome="passed", markdown=markdown,
                        check_id=c["check_id"], files=["check_ok.py"])
            self.assertNotIn("error", r, r)
        self.assertEqual(r["status"], "Complete")
        return first

    def first_release(self):
        self.assertEqual(self.build("0.1", "check_x.py")["step"], "4.1")
        old = self.finalize("FR-1")
        self.assertIn("Version: 1.0.0.0", self.read("roadmap.md"))
        return old

    def test_v02_stops_after_handoff_and_next_release_reopens_intake(self):
        self.first_release()
        self.assertIn("active workflow", self.check()["error"])
        self.assertIn("not awaiting", intake.advance("More", self.info, requirements=("Subtract",))["error"])
        r = self.do("next_release")
        self.assertEqual((r.get("error"), r["step"], r["status"]), (None, "1.3", "Active"), r)
        self.assertIn("FR-1: Add numbers", self.read("releases/v1/scope-and-acceptance.md"))
        self.assertIn("Run python3 main.py.", self.read("releases/v1/handoff.md"))
        # Each release has its own design record; the finished one is kept with its release.
        self.assertIn("The first design.", self.read("releases/v1/design-record.md"))
        self.assertEqual(self.read("design-record.md"), "# Design Record\n")
        self.assertEqual(self.read("scope-and-acceptance.md"), "# Scope and Acceptance\n")
        self.assertEqual(self.read("validation-results.md"), "# Validation Results\n")
        info = self.info.read_text(encoding="utf-8")
        self.assertIn("- Session type: Next Release", info)
        self.assertIn("- [ ] [Stage 3:", info)
        self.assertIn("  - [x] [1.2 ", info)
        self.assertIn("  - [ ] [1.3 ", info)
        self.assertIn("not complete", self.do("next_release")["error"])  # one release at a time

    def test_next_release_needs_a_finished_release(self):
        self.assertIn("not complete", self.do("next_release")["error"])
        self.assertFalse((self.docs / "releases").exists())

    def test_retry_keeps_the_first_archive_and_one_mark(self):
        self.first_release()
        complete = self.info.read_text(encoding="utf-8")
        self.assertNotIn("error", self.do("next_release"))
        self.info.write_text(complete, encoding="utf-8")  # the cursor write was lost
        r = self.do("next_release")
        self.assertEqual((r.get("error"), r["step"]), (None, "1.3"), r)
        self.assertIn("FR-1: Add numbers", self.read("releases/v1/scope-and-acceptance.md"))
        self.assertEqual(self.read("test-results.md").count(MARK), 1)

    def test_two_full_cycles(self):
        old = self.first_release()
        self.do("next_release")

        # Intake: IDs continue after the first release.
        r = intake.advance("Subtract numbers", self.info, "1.3", requirements=("Subtract numbers",), skip_constraints=True)
        self.assertEqual(r["step"], "1.5", r)
        self.assertIn("- FR-2: Subtract numbers", self.read("requirements-and-scope.md"))
        self.assertEqual(intake.advance("approve", self.info, "1.5", approve=True)["step"], "2.1")
        scope = self.read("scope-and-acceptance.md")
        self.assertIn("- FR-2: Subtract numbers", scope)
        self.assertNotIn("FR-1", scope)
        self.assertIn("- FR-1: Add numbers", self.read("functional-requirements.md"))
        self.assertIn("- FR-2: Subtract numbers", self.read("functional-requirements.md"))

        # Design: the release needs its own modules, numbered with the current MASTER.
        design = dict(markdown="Interface: nonvisual\n\nAdd a subtract module.", stack_needs=["script"])
        self.assertEqual(self.do("save_design", **design)["step"], "2.6")
        self.assertIn("this milestone's modules", self.do("approve_design", approved=True)["error"])
        roadmap = self.read("roadmap.md")
        self.write("roadmap.md", roadmap.replace("## Backlog", "### [ ] 0.2 M2 Subtract | depends: 0.1\n## Backlog"))
        self.assertIn("0.2 as 1.N", self.do("approve_design", approved=True)["error"])
        self.write("roadmap.md", roadmap.replace(
            "## Backlog", "### [ ] 1.2 M2 Subtract | depends: 0.1\n- [ ] 1.2.1 F Subtract\n"
            "  - [ ] 1.2.1.1 T Subtracts | test: check_y.py\n## Backlog"))
        r = self.do("approve_design", approved=True)
        self.assertEqual((r.get("error"), r["step"]), (None, "2.7"), r)

        # Setup: the startup check is rerun and the version is kept.
        r = self.check(script="main.py", kind="startup")
        self.assertEqual((r["step"], r["item"]), ("3.4", "1.2.1.1"), r)
        self.assertIn("Version: 1.0.0.0", self.read("roadmap.md"))

        # Build, then finalize: a check from the first release cannot back the new one.
        self.assertEqual(self.build("1.2", "check_y.py")["step"], "4.1")
        self.assertIn("Version: 1.2.1.1", self.read("roadmap.md"))
        r = self.do("checkpoint", phase="testing", outcome="passed", markdown="All passed.",
                    check_id=old, files=["check_ok.py"])
        self.assertIn("latest passing check_id", r["error"])
        r = self.do("checkpoint", phase="validation", outcome="passed", markdown="x", check_id=old)
        self.assertIn("error", r)
        self.finalize("FR-2")
        self.assertIn("Version: 2.0.0.0", self.read("roadmap.md"))
        self.assertEqual(self.do("gate", verify=True)["problems"], [])

        # A third release archives separately and leaves the first archive alone.
        self.assertEqual(self.do("next_release")["step"], "1.3")
        self.assertIn("FR-2: Subtract numbers", self.read("releases/v2/scope-and-acceptance.md"))
        self.assertIn("FR-1: Add numbers", self.read("releases/v1/scope-and-acceptance.md"))


if __name__ == "__main__":
    unittest.main()
