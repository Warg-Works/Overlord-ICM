"""A later decision can make the test of a finished task wrong. Then the test is disputed like any other, and nobody unticks a line by hand."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
import roadmap  # noqa: E402
import test_v12  # noqa: E402
import work  # noqa: E402

FILE, OTHER = "check_x.py", "check_y.py"
RECORD = "# Design Record\n\n## Decisions\n\n### D-1 Two is gone\n\nModule: M1. Ask the user: no.\nChoice: only one.\n\n### D-2 Money\n\nModule: M1. Ask the user: yes.\nChoice: more.\n"


class Finished(test_v12.TamperProof):
    """M1.1.1 is done and M1.1.2 has the same test file. M1.2.1 is still to be built."""
    tasks = (f"  - [ ] M1.1.1 T Adds | test: {FILE}\n  - [ ] M1.1.2 T Adds more | test: {FILE}\n"
             f"- [ ] M1.2 F Later\n  - [ ] M1.2.1 T Later | test: {OTHER}\n")
    test_a_test_that_changed_after_it_failed_counts_only_after_a_decided_dispute = None
    test_a_task_that_passed_before_the_update_is_not_judged_again_by_the_lock = None
    test_a_test_removed_or_skipped_after_its_task_passed_fails_the_gate = None

    def setUp(self):
        super().setUp()
        self.tests("one", "two")
        self.write(OTHER, "raise SystemExit(1)\n")
        self.write("main.py", "ONE = TWO = THREE = False\n")
        for item in ("M1.1.1", "M1.1.2"):
            self.assertFalse(self.run_check(item, [FILE, "main.py"])["passed"])
        self.write("main.py", "ONE = TWO = True\nTHREE = False\n")
        for item in ("M1.1.1", "M1.1.2"):
            self.assertTrue(self.run_check(item, [FILE, "main.py"])["passed"])
            self.ok("gate", item=item)
        (self.docs / "design-record.md").write_text(RECORD, encoding="utf-8")

    def ok(self, action, **more):
        result = work.work(action, path=self.info, **more)
        self.assertNotIn("error", result, result)
        return result

    def refused(self, action, **more):
        return work.work(action, path=self.info, **more)["error"]

    def tests(self, *names):
        self.write(FILE, "import main\n" + "".join(f"def test_{name}(): assert main.{name.upper()}\n" for name in names) + "".join(f"test_{name}()\n" for name in names))

    def dispute(self, outcome=None, words="D-1: there is no two any more.", item="M1.1.1", **more):
        return self.ok("dispute", item=item, outcome=outcome, markdown=words, **more)

    def done(self):
        return [i.id for i in roadmap.Roadmap.parse(self.log("roadmap.md")).items.values() if i.done]

    def key(self):
        saved = self.ok("resume")
        return assignments.key_for(saved["step"], saved["next_action"])

    def test_a_removed_test_is_refused_at_once_with_the_way_to_go(self):
        self.tests("one")
        said = f'{FILE} has 1 fewer tests than when M1.1.1 passed. Put back what is gone, or dispute it when a later decision makes it wrong: work.py dispute --id M1.1.1 --markdown "D-<n>: <why>".'
        self.assertEqual(self.refused("check", command=["python3", OTHER], files=[OTHER, "main.py"], kind="behavior", item="M1.2.1"), said)
        saved = self.ok("resume")
        self.assertEqual((saved["step"], saved["next_action"]), ("3.4", said))
        (self.root / FILE).unlink()  # nor may the whole file go
        self.assertIn(f"{FILE} is gone, the test with which M1.1.1 passed. Put it back, or dispute it", self.ok("resume")["next_action"])
        self.tests("one", "two")
        self.assertIn("M1.1 tests", self.ok("resume")["next_action"])

    def test_only_a_later_decision_makes_it_wrong(self):
        self.ok("assign", approvals=["3-plan=user"])
        (self.docs / "design-record.md").write_text(RECORD, encoding="utf-8")  # the agent agreed to both before
        for words, why in (("It is ugly.", "Only a later decision makes it wrong"), ("D-9: unknown", "Only a later decision makes it wrong"), ("D-2: more", "D-2 waits for the user's yes")):
            with self.subTest(words):
                self.assertIn(why, str(work.work("dispute", path=self.info, item="M1.1.1", markdown=words)))
        self.assertNotIn("dispute:", self.log("roadmap.md"))

    def test_a_fresh_reviewer_decides_and_nothing_is_unticked_when_the_changed_test_passes(self):
        before = self.done()
        said = self.dispute()["next_action"]
        self.assertIn("Decide the dispute about the test of M1.1.1 (overlord/docs/reviews/M1.md) from the specification and the later decision that it names", said)
        self.assertEqual(self.key(), "3.4-dispute")
        self.assertIn("D-1: there is no two any more.", self.log("reviews/M1.md"))
        self.assertIn("Change the test of M1.1.1 as the reviewer decided", self.dispute("failed", "The test is wrong by D-1.")["next_action"])
        self.assertIn("change the test of M1.1.1 as decided, and run work.py check --id M1.1.1 with it first", self.refused("dispute", item="M1.1.1", outcome="passed", markdown="Changed."))
        self.tests("one")
        self.assertTrue(self.run_check("M1.1.1", [FILE, "main.py"])["passed"])
        self.assertEqual(self.dispute("passed", "Changed as decided.")["test_count"], f"{FILE} had 2 tests and has 1 now.")
        self.assertIn(f"{FILE} had 2 tests and has 1 now.", self.log("reviews/M1.md"))
        self.assertEqual(self.done(), before)
        for item in ("M1.1", None):  # also of M1.1.2, which has the same tests
            if item:
                self.assertTrue(self.run_check(item, [FILE, "main.py"])["passed"])
                self.ok("gate", item=item)
            self.assertEqual(self.ok("gate", item="M1", verify=True)["problems"], [])
        self.tests("one", "three")  # the file goes on with what comes later
        self.write(FILE, (self.root / FILE).read_text(encoding="utf-8").replace("test_three()\n", ""))
        self.assertIn("M1.2.1", self.ok("resume")["next_action"])
        self.write(FILE, "import main\n")
        self.assertIn("has 1 fewer tests than when M1.1.1 passed", self.ok("resume")["next_action"])

    def test_when_the_test_stands_it_has_to_come_back(self):
        self.tests("one")
        self.dispute()
        self.assertEqual(self.key(), "3.4-dispute")
        self.dispute("passed", "D-1 does not say that.")
        self.assertIn("has 1 fewer tests", self.ok("resume")["next_action"])
        self.assertIn("M1.1.1", self.done())

    def test_when_the_code_has_to_follow_the_task_is_open_again(self):
        self.assertTrue(self.run_check("M1.1", [FILE, "main.py"])["passed"])
        self.ok("gate", item="M1.1")
        self.dispute()
        self.dispute("failed", "Three instead of two.")
        self.tests("one", "three")
        self.assertFalse(self.run_check("M1.1.1", [FILE, "main.py"])["passed"])
        self.assertIn("Write least code to make M1.1.1 pass", self.dispute("passed", "Changed as decided.")["next_action"])
        self.assertEqual(self.done(), ["M1.1.2"])
        self.assertIn("error", work.work("gate", path=self.info, item="M1.1.1"))  # it passed only with the old test
        self.write("main.py", "ONE = THREE = True\n")
        self.assertTrue(self.run_check("M1.1.1", [FILE, "main.py"])["passed"])
        self.ok("gate", item="M1.1.1")
        self.assertTrue(self.run_check("M1.1", [FILE, "main.py"])["passed"])
        self.ok("gate", item="M1.1")
        self.assertEqual(self.ok("gate", item="M1", verify=True)["problems"], [])

    def test_what_is_unclear_is_the_users_unless_they_leave_it_to_the_agent(self):
        self.dispute()
        self.assertIn("Ask the user about the test of M1.1.1", self.dispute("skipped", "D-1 does not say it.")["next_action"])
        self.assertIn("--approved", self.refused("dispute", item="M1.1.1", outcome="failed", markdown="Yes"))
        self.ok("assign", approvals=["3.4-dispute=auto"])
        self.assertIn("go on without the user", self.ok("resume")["next_action"])
        self.dispute("passed", "It stands.")
        self.assertNotIn("dispute:", self.log("roadmap.md"))

    def test_a_test_file_that_is_gone_is_said_in_plain_words(self):
        self.dispute()
        self.dispute("failed", "Wrong by D-1.")
        (self.root / FILE).unlink()
        said = self.refused("dispute", item="M1.1.1", outcome="passed", markdown="Gone.")
        self.assertEqual(said, f"{FILE}, the test of M1.1.1, is gone. Put the file back, with what the decision leaves to be tested.")

    def test_nothing_is_finished_or_signed_off_with_an_open_dispute(self):
        self.assertTrue(self.run_check("M1.1", [FILE, "main.py"])["passed"])
        self.dispute()
        why = "The dispute about the test of M1.1.1 is not decided"
        self.assertIn(why, self.refused("gate", item="M1.1"))
        rm = roadmap.Roadmap.parse(self.log("roadmap.md"))
        for one in rm.items.values():
            one.done = True
        rm.items["M1"].fields.update(hunted="2026-12-01", inspected="2026-12-01")
        with self.assertRaisesRegex(roadmap.GateError, why):
            roadmap.gate(rm, "M1", [], today="2026-12-01", signoff=True, approved=True)
        self.assertNotIn("signoff", rm.items["M1"].fields)

    def test_the_tests_of_a_signed_module_are_nobodys_dispute(self):
        board = self.docs / "roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("[ ] M1 ", "[x] M1 ").replace("[ ] M1.1 ", "[x] M1.1 ").replace("| depends: none", "| depends: none | gate: baseline | signoff: baseline", 1), encoding="utf-8")
        self.tests("one")
        self.assertIn("M1 is signed off", self.refused("dispute", item="M1.1.1", markdown="D-1: gone"))
        self.assertNotIn("fewer tests", str(self.ok("resume")))


if __name__ == "__main__":
    unittest.main()
