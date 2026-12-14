from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake  # noqa: E402
import workspace  # noqa: E402


class IntakeSteps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.info = workspace.make_workspace(Path(tmp.name))

    def to_scope_review(self):
        r = intake.advance("new", self.info, "1.1", requirements=("Create notes",), name="Notes",
                           audience="Me", purpose="Keep notes", skip_constraints=True)
        for _ in range(5):
            if "draft_file" in r:
                return r
            r = intake.advance("none", self.info, r["step"], requirements=("Create notes",), skip_constraints=True)
        self.fail(f"no draft: {r}")

    def test_fresh_cursor_starts_at_1_1(self):
        r = intake.resume(self.info)
        self.assertEqual(r["step"], "1.1")
        self.assertEqual(r["step_file"], "overlord/1_intake/1_determine_project_status/skills.md")

    def test_new_brief_reaches_scope_review(self):
        self.assertEqual(self.to_scope_review()["step"], "1.5")

    def test_approval_enters_design_2_1(self):
        self.to_scope_review()
        r = intake.advance("approve", self.info, "1.5", approve=True)
        self.assertEqual(r["step"], "2.1")
        self.assertEqual(r["step_file"], "overlord/2_architecture_and_planning/1_user_flows/skills.md")


if __name__ == "__main__":
    unittest.main()
