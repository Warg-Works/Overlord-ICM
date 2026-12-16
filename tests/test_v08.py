"""v0.8: each section has its own approval, and wrong dependencies are found while planning."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roadmap  # noqa: E402
import status  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
import test_release_cycle  # noqa: E402
import test_v07  # noqa: E402


class Depends(unittest.TestCase):
    def step(self, first, second="M1", **fields):
        more = "".join(f" | {k}: {v}" for k, v in fields.items())
        return roadmap.position(roadmap.Roadmap.parse(
            f"Version: 0.0.0.0\n\n### [{'x' if fields else ' '}] M1 A | depends: {first}{more}\n### [ ] M2 B | depends: {second}\n"), [])

    def test_a_wrong_one_is_named_before_the_module_is_planned(self):
        for first, words in (("M9", "no module"), ("M1", "itself"), ("M2", "comes later"), ("the renderer", "no module")):
            with self.subTest(first):
                step, item, action = self.step(first)
                self.assertEqual((step, item), ("3.1", "M1"))
                self.assertIn(words, action)
        self.assertIn("Plan module M1", self.step("none")[2])

    def test_finished_modules_are_left_alone(self):
        self.assertEqual(self.step("something old", gate="baseline", signoff="baseline")[1:], ("M2", "Plan module M2: add features and tasks."))


class Approvals(test_v07.Loop):
    def assign(self, *approvals):
        self.assertNotIn("error", work.work("assign", path=self.info, approvals=approvals))

    def ready(self):
        self.green()
        self.gate("M1.1.1")
        for item in ("M1.1", "M1"):
            self.check(item)
            done = self.gate(item)
        workspace.inspect(self.info)
        return done

    def test_an_automatic_module_can_still_be_looked_at_later(self):
        self.assign("3.7=auto")
        self.ready()
        now = work.work("resume", path=self.info)
        self.assertEqual((now["step"], now["assigned"]["approval"]), ("3.7", "auto"))
        self.assertIn("Sign module M1 off", now["next_action"])
        self.assertEqual(status.collect(self.info, now, work._roadmap(self.info)[1], "x")["waiting"], [])
        done = self.gate("M1", signoff=True)
        self.assertEqual((done.get("error"), done["step"], done["review_pending"], done["tag"]), (None, "4.1", ["M1"], "v0.0.1.0"))
        done = self.gate("M1", signoff=True, approved=True)
        self.assertNotIn("review_pending", done)

    def test_without_the_setting_the_user_is_needed(self):
        self.ready()
        self.assertIn("approval", self.gate("M1", signoff=True)["error"])
        self.assertIn("wait for signoff", work.work("resume", path=self.info)["next_action"])

    def test_the_user_can_ask_to_see_the_plan(self):
        self.assign("3-plan=user")
        now = work.work("resume", path=self.info)
        self.assertEqual((now["step"], now["item"]), ("3.3", "M1"))
        waiting = status.collect(self.info, now, work._roadmap(self.info)[1], "x")["waiting"]
        self.assertEqual([w["say"] for w in waiting], ["approve plan M1"])
        self.assertIn("approval", work.work("approve_plan", path=self.info, item="M1")["error"])
        now = work.work("approve_plan", path=self.info, item="M1", approved=True)
        self.assertEqual((now.get("error"), now["step"], now["item"]), (None, "3.4", "M1.1.1"))
        self.assertIn("| planned: 20", self.board().read_text(encoding="utf-8"))

    def test_a_module_in_progress_does_not_go_back_to_its_plan(self):
        self.green()
        self.assign("3-plan=user")
        self.assertEqual(work.work("resume", path=self.info)["step"], "3.4")


class Release(test_release_cycle.ReleaseCycle):
    test_v02_stops_after_handoff_and_next_release_reopens_intake = None
    test_next_release_needs_a_finished_release = test_retry_keeps_the_first_archive_and_one_mark = None
    test_two_full_cycles = None

    def test_the_user_approves_the_release_unless_it_is_automatic(self):
        self.build("M1", "check_x.py")
        for phase, markdown in (("testing", "All passed."), ("validation", "FR-1: observed.")):
            made = self.check()
            self.assertNotIn("error", self.do("checkpoint", phase=phase, outcome="passed", markdown=markdown, check_id=made["check_id"], files=["check_ok.py"]))
        made = self.check()
        hand_over = dict(phase="handoff", outcome="passed", markdown="Run python3 main.py.", check_id=made["check_id"], files=["check_ok.py"])
        self.assertIn("approve release", self.do("checkpoint", **hand_over)["error"])
        self.do("assign", approvals=["5=auto"])
        self.assertEqual(self.do("checkpoint", **hand_over)["status"], "Complete")


if __name__ == "__main__":
    unittest.main()
