"""What v0.12 adds: hunts and reviews stop at serious problems, and the user decides after two failed hunts."""
import json
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roadmap  # noqa: E402
import work  # noqa: E402
import test_v09  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
STEP = REPO / "overlord/3_development_loop/6_validate_module"


class Serious(unittest.TestCase):
    def test_only_serious_problems_fail_a_hunt_or_a_review(self):
        for name in ("skills.md", "hunt/skills.md", "review/skills.md"):
            text = " ".join((STEP / name).read_text(encoding="utf-8").split())
            for words in ("lost data", "a skipped or wrong approval", "a crash", "breaks in normal use", "test code", "rare input", "- Backlog: "):
                with self.subTest(name, words=words):
                    self.assertIn(words, text)


class Finish(test_v09.Fixing):
    features = test_v09.Hunt.features

    def backlog(self):
        return self.roadmap().partition("\n## Backlog")[2]

    def test_backlog_findings_go_into_the_roadmap_and_the_module_goes_on(self):
        self.features()
        r = self.hunt("passed", "Nothing serious.\n\n- Backlog: guide.rs:117 trims the output.\n- Backlog: two spaces in `cargo  run` pass.\n")
        self.assertEqual((r.get("error"), r["assigned"]["key"]), (None, "3.6-docs"))
        self.document()
        self.check("M1")
        self.assertNotIn("error", self.gate("M1"))
        self.assertEqual(self.review("passed", "- Backlog: the help shows no example.")["step"], "3.7")
        self.review("passed", "- Backlog: the help shows no example.")
        for line in ("guide.rs:117 trims the output.", "two spaces in `cargo  run` pass.", "the help shows no example."):
            self.assertEqual(self.backlog().count(f"\n- (M1) {line}\n"), 1, line)
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))

    def fail_twice(self):
        work.work("assign", path=self.info, approvals=["3.7=auto"])
        self.features()
        self.assertEqual(self.hunt("failed", "main.py:1 is wrong")["assigned"]["key"], "3-plan")
        self.add("- [ ] M1.2 F Fix: one\n  - [ ] M1.2.1 T One | test: check_x.py\n")
        self.build("M1.2.1", "M1.2")
        return self.hunt("failed", "main.py:2 is wrong")

    def test_after_two_failed_hunts_the_user_is_asked(self):
        r = self.fail_twice()
        for said in (r, work.work("resume", path=self.info)):
            self.assertIn("ask the user", said["next_action"])
            self.assertIn("Backlog", said["next_action"])

    def test_a_failed_hunt_from_before_the_update_counts(self):
        work.work("assign", path=self.info, approvals=["3.7=auto"])
        self.features()
        self.hunt("failed", "main.py:1 is wrong")
        board = self.docs / "roadmap.md"
        self.assertIn(" | failed hunts: 1", self.roadmap())
        board.write_text(self.roadmap().replace(" | failed hunts: 1", ""), encoding="utf-8")  # as v0.11 wrote it
        self.add("- [ ] M1.2 F Fix: one\n  - [ ] M1.2.1 T One | test: check_x.py\n")
        self.build("M1.2.1", "M1.2")
        self.assertIn("ask the user", self.hunt("failed", "main.py:2 is wrong")["next_action"])
        self.assertIn("--approved", self.hunt("passed", "Nothing serious.")["error"])

    def test_the_next_hunt_waits_for_the_user(self):
        self.fail_twice()
        self.assertIn("--approved", self.hunt("passed", "- Backlog: main.py:2 needs rare input.")["error"])
        self.assertIn("--approved", self.hunt("failed", "main.py:2 is wrong")["error"])
        self.assertEqual(self.hunt("passed", "- Backlog: main.py:2 needs rare input.", approved=True)["assigned"]["key"], "3.6-docs")
        self.assertIn("(M1) main.py:2 needs rare input.", self.backlog())


class Comments(unittest.TestCase):
    def test_a_milestone_heading_in_a_comment_is_not_a_milestone(self):
        rm = roadmap.Roadmap.parse("""# Roadmap

Version: 0.1.0.0

## Milestone A First

### [x] M1 Core | depends: none | signoff: 2026-12-01

<!--
## Milestone B Old plan
-->

## Milestone B Second

What one can do then.
""")
        rm.check_milestones()
        self.assertEqual([heading for heading, _ in rm.planned()], ["Milestone B Second"])


class Greeting(unittest.TestCase):
    def test_only_the_first_session_of_a_project_greets(self):
        rules = " ".join((REPO / "overlord/agent.md").read_text(encoding="utf-8").split())
        self.assertEqual(rules.count("Hello, I am Overlord"), 1)
        self.assertIn("Only in the very first session of a project, when nothing was begun yet (saved step 1.1 and no project brief), "
                      "begin your first visible reply with “Hello, I am Overlord v", rules)
        self.assertIn("Every other session, also after resume or a handoff, begins without a greeting.", rules)
        self.assertNotIn("Greet once per chat", rules)


class MergedOnGitHub(test_v09.Fixing):
    features = test_v09.Hunt.features

    def setUp(self):
        super().setUp()
        work._unmerged.cache_clear()
        self.addCleanup(work._unmerged.cache_clear)
        self.repository()
        self.git("branch", "-M", "main")
        self.git("branch", "dev")
        self.git("switch", "-q", "-c", "m1-core")
        self.git("remote", "add", "origin", "https://github.com/someone/project.git")
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "auto"}')
        self.add("### [ ] M2 Next | depends: M1\n")
        self.gated()
        self.review("passed")

    def sign(self, gh):
        with mock.patch.object(work, "_gh", gh):
            signed = self.gate("M1", signoff=True, approved=True)
            self.git("add", "-A")
            self.git("commit", "-qm", "M1 signed off")
            work._unmerged.cache_clear()
            return signed, work.work("resume", path=self.info)

    def test_the_next_module_waits_for_the_pull_request_on_github(self):
        tip = []
        def gh(root, *args):
            if args[:2] == ("pr", "list"):
                self.assertEqual(args[args.index("--head") + 1], "m1-core")
                return json.dumps([{"headRefOid": sha} for sha in tip])
            return ""  # logged in
        signed, after = self.sign(gh)
        self.assertNotIn("cannot check", signed["merge"])
        self.assertEqual(after["step"], "3.1")
        self.assertIn("m1-core is not merged into dev on GitHub", after["next_action"])
        self.git("switch", "-q", "dev")
        self.git("merge", "-q", "--no-ff", "m1-core", "-m", "merged here only")
        work._unmerged.cache_clear()
        with mock.patch.object(work, "_gh", gh):
            self.assertIn("alone does not count", work.work("resume", path=self.info)["next_action"])
            tip.append(self.asked("rev-parse", "m1-core").strip())
            work._unmerged.cache_clear()
            self.assertIn("Plan module M2", work.work("resume", path=self.info)["next_action"])

    def test_without_gh_it_says_so_once_and_waits_for_nothing(self):
        signed, after = self.sign(lambda root, *args: None)
        self.assertIn("cannot check that merge here (gh is missing or not logged in)", signed["merge"])
        self.assertIn("Plan module M2", after["next_action"])

    def test_when_the_user_merges_nothing_is_checked(self):
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "user"}')
        signed, after = self.sign(lambda root, *args: self.fail("gh was asked"))
        self.assertIn("Plan module M2", after["next_action"])


if __name__ == "__main__":
    unittest.main()
