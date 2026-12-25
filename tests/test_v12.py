"""What v0.12 adds: hunts and reviews stop at serious problems, and the user decides after two failed hunts."""
import json
import os
import shutil
import tempfile
import subprocess
import re
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
import choices  # noqa: E402
import roadmap  # noqa: E402
import work  # noqa: E402
import test_release_cycle  # noqa: E402
import test_v04  # noqa: E402
import test_v10  # noqa: E402
import workspace  # noqa: E402
from workspace import set_cursor  # noqa: E402
import intake  # noqa: E402
import pipeline  # noqa: E402
import test_v09  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
STEP = REPO / "overlord/3_development_loop/6_validate_module"


class Serious(unittest.TestCase):
    def test_only_serious_problems_fail_a_hunt_or_a_review(self):
        for name in ("skills.md", "quality/skills.md", "review/skills.md"):
            text = " ".join((STEP / name).read_text(encoding="utf-8").split())
            for words in ("lost data", "a skipped or wrong approval", "a crash", "however rare", "an ordinary user meets", "accessibility", "test code", "rare combination", "- Backlog: "):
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
            self.assertIn("Ask the user", said["next_action"])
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
        self.assertIn("Ask the user", self.hunt("failed", "main.py:2 is wrong")["next_action"])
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

    def test_what_stops_the_merge_does_not_stop_the_rest(self):
        gh = lambda root, *args: "[]" if args[:2] == ("pr", "list") else ""  # noqa: E731
        self.assertIn("m1-core is not merged into dev on GitHub", self.sign(gh)[1]["next_action"])
        with mock.patch.object(work, "_gh", gh):
            after = work.work("wait", path=self.info, item="M1", until="outside", markdown="A review on GitHub")
        self.assertIn("Plan module M2 ahead", after["next_action"])

    def test_without_gh_it_says_so_once_and_waits_for_nothing(self):
        signed, after = self.sign(lambda root, *args: None)
        self.assertIn("cannot check that merge here (gh is missing or not logged in)", signed["merge"])
        self.assertIn("`work.py wait --id M1 --outcome merged` records", signed["merge"])
        self.assertIn("Plan module M2", after["next_action"])

    def test_when_the_user_merges_nothing_is_checked(self):
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "user"}')
        signed, after = self.sign(lambda root, *args: self.fail("gh was asked"))
        self.assertIn("Plan module M2 ahead", after["next_action"])
        self.assertEqual([(one["item"], one["for"], one["why"]) for one in after["waiting"]], [("M1", "user", "Merge m1-core into dev")])

    def test_a_module_that_an_older_overlord_began_counts_as_merged(self):
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "user"}')
        for log in (self.root / "overlord/docs/checks").glob("*.md"):
            log.write_text(re.sub(r'"overlord":"[\d.]+"', '"overlord":"0.20.0"', log.read_text(encoding="utf-8")), encoding="utf-8")
        after = self.sign(lambda root, *args: self.fail("gh was asked"))[1]
        self.assertNotIn("waiting", after)
        self.assertIn("Plan module M2: add", after["next_action"])


TESTS = """import os, unittest


class T(unittest.TestCase):
    def test_a(self):
        pass

    def test_b(self):
        self.assertTrue(os.path.exists("fixed"))

    def test_f(self):  # fails when it runs first, passes when it runs again
        if os.path.exists("seen"):
            os.remove("seen")
        else:
            open("seen", "w").close()
            self.fail("first run")
"""


class Reruns(test_v04.V04):
    tasks = "  - [ ] M1.1.1 T Adds | test: test_t.py\n"

    def setUp(self):
        super().setUp()
        self.write("test_t.py", TESTS.replace("def test_f", "def skip_f"))

    def check(self, **more):
        return work.work("check", path=self.info, item="M1.1.1", kind="behavior", **({"command": ["python3", "-m", "unittest", "test_t.py"], "files": ["test_t.py", "main.py"]} | more))

    def test_after_a_fix_only_the_failed_tests_run_and_the_gate_needs_the_whole_command(self):
        failed = self.check()
        self.assertEqual(failed["failed_tests"], ["test_t.T.test_b"])
        self.assertIn("--rerun", failed["next_action"])
        self.write("fixed")
        again = self.check(command=[], files=[], rerun=True)
        self.assertTrue(again["passed"], again)
        self.assertEqual(again["command"][-1], "test_t.T.test_b")
        self.assertIn("no passing check", work.work("gate", path=self.info, item="M1.1.1")["error"])
        self.assertTrue(self.check()["passed"])
        self.assertNotIn("error", work.work("gate", path=self.info, item="M1.1.1"))

    def test_a_test_that_passes_alone_is_flaky_until_the_third_time(self):
        self.write("test_t.py", TESTS.replace("def test_b", "def skip_b").replace("def test_f", "def skip_f"))
        self.assertTrue(self.check()["passed"])  # it passed once, so a failure from now on is not the expected red run
        shutil.rmtree(self.root / "__pycache__", ignore_errors=True)  # the same size within a second: Python would run the old copy
        self.write("test_t.py", TESTS.replace("def test_b", "def skip_b"))
        for time in (1, 2):
            flaky = self.check()
            self.assertEqual((flaky["passed"], flaky["flaky_tests"]), (True, ["test_t.T.test_f"]), time)
        self.assertEqual((self.docs / "flaky.md").read_text(encoding="utf-8").count("`test_t.T.test_f`"), 2)
        self.assertEqual(self.roadmap().count("- (flaky) `test_t.T.test_f`"), 1)
        self.assertEqual(work.work("status", path=self.info)["flaky_tests"], ["test_t.T.test_f"])
        self.assertFalse(self.check()["passed"])

    def test_the_steps_run_what_the_table_says(self):
        build = " ".join((REPO / "overlord/3_development_loop/4_build_task/skills.md").read_text(encoding="utf-8").split())
        self.assertIn("Run only the task's test ([Test runs](../../agent.md#test-runs)).", build)
        feature = (REPO / "overlord/3_development_loop/5_validate_feature/skills.md").read_text(encoding="utf-8")
        self.assertIn("and nothing else: `overlord_check` with `id:\"<feature>\"` alone, or `python3 overlord/tooling/work.py check --id=<feature>`", feature)
        self.assertIn("`check --rerun`", build)
        module = (STEP / "skills.md").read_text(encoding="utf-8")
        self.assertIn("work.py check --id=<module>`, runs the test files that the module added or changed", module)
        rules = (REPO / "overlord/agent.md").read_text(encoding="utf-8")
        for when in ("Task", "End of a feature", "End of a module", "Repair after", "Merge into `dev`", "End of a milestone"):
            self.assertEqual(rules.count(f"\n| {when}"), 1, when)
        for words in ("closest", "affected --since", "shared base code"):  # an agent can stretch these until they mean everything
            self.assertNotIn(words, build + feature + module)


class LightPath(test_v09.Fixing):
    def weigh(self, **more):
        return work.work("weigh", path=self.info, item="M1", **more)

    def test_a_small_plan_takes_the_light_path_with_one_test_run_and_no_review(self):
        r = self.weigh()
        self.assertEqual((r.get("error"), r["path"]), (None, "light"), r)
        self.assertIn("| path: light", self.roadmap())
        self.green()
        self.assertNotIn("error", self.gate("M1.1.1"))
        self.assertNotIn("error", self.gate("M1.1"))  # the check of its last task ran all its tests
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])
        self.hunt("passed")
        self.document()
        self.check("M1")
        self.assertEqual(self.gate("M1")["step"], "3.7")  # no review of its own
        self.assertNotIn("error", self.gate("M1", signoff=True, approved=True))
        self.assertIn("already signed off", work.work("weigh", path=self.info, item="M1", chosen="full")["error"])

    def test_accounts_stored_things_and_payments_are_risky_and_pages_are_not(self):
        for words in ("Sign-in", "Sign up", "Log-out", "Accounts and roles", "Access rights", "Save notes", "Stored lists", "Checkout", "Refunds", "Subscriptions", "Payments", "Pay by card", "Billing", "Send money"):
            self.assertTrue(roadmap.RISKY.search(words), words)
        for words in ("Project cards", "Accessibility statement", "Restored colors", "Signs and symbols", "Seven project pages", "A guided tour", "Tickets and prices", "The price list"):
            self.assertFalse(roadmap.RISKY.search(words), words)

    def test_a_server_that_only_hands_files_out_is_no_risk(self):
        def found(title):
            rm = roadmap.Roadmap.parse(f"# Roadmap\n\n### [ ] M1 One | depends: none\n- [ ] M1.1 F Two\n  - [ ] M1.1.1 T {title}\n")
            self.assertEqual(roadmap.weigh(rm, rm.items["M1"])[0], "full" if roadmap.risky(rm, rm.items["M1"]) else "light")
            return roadmap.risky(rm, rm.items["M1"])

        for title in ("The folder works on any plain server, alone and light", "Plain files on any server, nobody else asked", "The pages run on any static web server",
                      "Starts the file server of the tests", "Every page is asked from the file server for its tests"):
            self.assertEqual(found(title), "", title)
        for title in ("Server", "A file server", "The site runs on any server", "Runs commands on any plain server", "Reads plain files on any server", "Plain files on any server that takes answers",
                      "Plain files on any server and a second server", "The server of the tests", "A file server for the tests of a school", "Test server", "The pages work on any plain server, the server answers",
                      "The page works on any plain server, and stores the answers", "The site works on any plain server, and takes orders", "Servers"):
            self.assertRegex(found(title), "(?i)server|stores", title)

    def test_risky_words_take_the_full_path_unless_the_user_says(self):
        (self.docs / "roadmap.md").write_text(self.roadmap().replace("Adds two numbers", "Deletes the saved numbers"), encoding="utf-8")
        r = self.weigh()
        self.assertEqual(r["path"], "full")
        self.assertIn("Deletes", r["why"])
        for words in ("", "It only shows the numbers."):
            self.assertIn("Only the user", self.weigh(chosen="light", markdown=words)["error"])
        self.assertEqual(self.weigh(chosen="light", approved=True)["path"], "light")

    def test_a_large_module_that_only_shows_things_takes_the_light_path_for_a_reason(self):
        self.add("".join(f"- [ ] M1.{n} F Page {n}\n  - [ ] M1.{n}.1 T Shows page {n} | test: test_t.py\n" for n in range(2, 9)))
        self.assertEqual(self.weigh()["path"], "full")
        self.assertIn("--markdown", self.weigh(chosen="light")["error"])
        self.assertIn("| path: full", self.roadmap())
        said = self.weigh(chosen="light", markdown="Eight pages,\nand nothing is saved.")
        self.assertEqual((said["path"], said["why"]), ("light", "Eight pages, and nothing is saved."))
        self.assertIn("| path: light", self.roadmap())
        chosen = choices.new(self.root)[-1]
        self.assertEqual((chosen["section"], chosen["item"], chosen["what"]), ("3-plan", "M1", "light path, as it only shows things: Eight pages, and nothing is saved."))

    def test_a_light_module_gets_one_hunt(self):
        self.weigh()
        self.green()
        for item in ("M1.1.1", "M1.1"):
            self.gate(item)
        self.assertIn("Ask the user", self.hunt("failed", "main.py:1 is wrong")["next_action"])


class TwoHunts(unittest.TestCase):
    def test_after_two_hunts_a_change_needs_no_third(self):
        for fields, again in ((" | hunts: 1 | hunted: 2026-01-01 abc", True), (" | hunts: 2 | hunted: 2026-01-01 abc", False),
                              (" | failed hunts: 1 | hunted: 2026-01-01 abc", False), (" | path: light | hunts: 1 | hunted: 2026-01-01 abc", False)):
            rm = roadmap.Roadmap.parse(f"# Roadmap\n\nVersion: 0.0.0.0\n\n### [x] M1 Core | depends: none{fields}\n- [x] M1.1 F Sum\n")
            rm.unhunted = lambda module: True
            self.assertEqual(roadmap._rehunt(rm, rm.items["M1"]), again, fields)


class TimeAndStop(test_v04.V04):
    def setUp(self):
        super().setUp()
        self.addCleanup(work._stop_path(self.info).unlink, missing_ok=True)

    def test_each_step_is_timed_and_the_status_adds_it_up_by_module(self):
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        work.work("status", path=self.info)
        lines = (self.docs / "time.md").read_text(encoding="utf-8").splitlines()
        self.assertEqual([line.split()[-2:] for line in lines if line.startswith("- ")], [["3.4", "M1.1.1"]])
        shown = work.work("status", path=self.info)["dashboard"]["time"]["M1"]
        self.assertEqual(sorted(shown), ["tests", "work"])

    def test_a_stop_ends_at_the_next_handoff_and_the_next_resume_goes_on(self):
        self.assertEqual(work.work("stop", path=self.info)["stop"], "Stopping")
        self.assertEqual(work.work("status", path=self.info)["dashboard"]["doing"], "Stopping")
        self.assertIn("Finish only the task you are on", self.run_check("M1.1.1", ["check_x.py", "main.py"])["stop"])
        done = work.work("handoff", path=self.info, sender="claude-code", notes=("Wrote the test.", "", ""))
        self.assertEqual((done.get("error"), done["handed_to"]), (None, "claude-code"), done)
        self.assertTrue(done["user_reply"].startswith("Stopped at a safe point."))
        self.assertEqual(work.work("status", path=self.info)["stop"], "Stopped at a safe point")
        self.assertNotIn("stop", work.work("resume", path=self.info))
        self.assertNotIn("stop", work.work("status", path=self.info))

    def test_resume_gives_the_step_brief_and_a_handoff_writes_it_for_the_next_model(self):
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        r = work.work("resume", path=self.info)
        self.assertEqual(next(iter(r)), "step_brief")
        brief = r["step_brief"]
        for part in ("**3.4 M1.1.1**", "- M1.1.1 T Adds two numbers", "Failed: `python3 check_x.py`", "- check_x.py", "## Read", r["step_file"]):
            self.assertIn(part, brief)
        self.assertNotIn("style-guide", brief)
        self.assertLess(len(brief.splitlines()), 50)
        done = work.work("handoff", path=self.info, sender="claude-code", receiver="codex", notes=("Wrote the test.", "Make it pass.", "main.py prints"))
        self.assertEqual(done["step_brief"], work.BRIEF)
        saved = (self.root / work.BRIEF).read_text(encoding="utf-8")
        self.assertIn("- Done: Wrote the test.\n- Next: Make it pass.\n- Watch: main.py prints", saved)
        self.assertEqual(work.work("resume", path=self.info)["step_brief"], saved)

    def test_who_writes_a_test_gets_a_brief_without_the_code_and_the_notes(self):
        (self.docs / "session-notes.md").write_text("# Session Notes\n\n- M1.1.1: main.py adds with a trick.\n", encoding="utf-8")
        work.work("handoff", path=self.info, sender="claude-code", receiver="codex", notes=("Planned M1.", "Write the test.", "The trick in main.py"))
        brief = work.work("resume", path=self.info)["step_brief"]  # 3.4: a failing test for M1.1.1 is next
        self.assertIn("- M1.1.1 T Adds two numbers | test: check_x.py", brief)
        for hidden in ("main.py", "trick", "## Last check", "## Changed since"):
            self.assertNotIn(hidden, brief)

    def test_a_stop_can_be_taken_back(self):
        work.work("stop", path=self.info)
        work.work("stop", path=self.info, cancel=True)
        self.assertNotIn("stop", self.run_check("M1.1.1", ["check_x.py", "main.py"]))


class Wording(unittest.TestCase):
    def test_overlord_words_its_work_as_tests_of_the_projects_own_code(self):
        banned = re.compile(r"\b(?:attack|exploit|payload|malicious|weaponi|hack|bypass|adversar|vulnerab)\w*", re.I)
        found = [f"{one.relative_to(REPO).as_posix()}: {m[0]}" for place in ("overlord", ".opencode", ".claude", ".agents") for one in (REPO / place).rglob("*")
                 if one.suffix in (".md", ".py", ".ts", ".html", ".jsonc") and "docs" not in one.relative_to(REPO).parts and one.is_file()
                 for m in banned.finditer(one.read_text(encoding="utf-8"))]
        self.assertEqual(found, [])
        for name, words in (("quality", "as an ordinary defect report"), ("review", "as regression tests do")):
            self.assertIn(words, (STEP / name / "skills.md").read_text(encoding="utf-8"))
        self.assertIn("filter refuses a request: never reword it", (REPO / "overlord/agent.md").read_text(encoding="utf-8"))

    def test_a_running_check_has_a_status_line_of_its_own(self):
        rules = (REPO / "overlord/agent.md").read_text(encoding="utf-8")
        self.assertIn("<passed|failed|running|blocked>", rules)
        self.assertIn("In Stage 3 `blocked` is only for a result that says `blocked`", rules)
        self.assertIn("— running: feature check since 14:05", rules)


class FixerAndDisputes(test_v04.V04):
    def red(self):
        return self.run_check("M1.1.1", ["check_x.py", "main.py"])

    def step(self):
        r = work.work("resume", path=self.info)
        return r["next_action"], r["assigned"]["key"], r["assigned"]["role"]

    def test_after_two_failed_tries_the_fixer_takes_over(self):
        self.red()
        self.red()
        self.assertEqual(self.step()[1:], ("3.4-code", "builder"))
        self.red()
        action, key, role = self.step()
        self.assertTrue(action.startswith("Fix M1.1.1: 2 tries"), action)
        self.assertEqual((key, role), ("3.4-fix", "fixer"))

    def test_the_planner_writes_the_tests_of_a_module_before_any_code_also_as_the_same_harness(self):
        self.write("check_y.py", "raise SystemExit(1)\n")
        board = self.docs / "roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("## Backlog", "- [ ] M1.2 F Subtract\n  - [ ] M1.2.1 T Subtracts | test: check_y.py\n## Backlog"), encoding="utf-8")
        self.assertEqual(self.step()[1:], ("3.4-test", "planner"))  # every role on any
        self.red()
        action, key, _ = self.step()
        self.assertTrue(action.startswith("Write a failing test for M1.2.1"), action)  # also the next feature's, before any code
        self.assertEqual(key, "3.4-test")
        work.work("check", path=self.info, command=["python3", "check_y.py"], files=["check_y.py", "main.py"], kind="behavior", item="M1.2.1")
        self.assertEqual(self.step()[1:], ("3.4-code", "builder"))

    def test_a_disputed_test_is_decided_by_a_reviewer_and_an_unclear_one_by_the_user(self):
        self.red()
        dispute = lambda **more: work.work("dispute", path=self.info, item="M1.1.1", **more)  # noqa: E731
        self.assertIn("--markdown", dispute()["error"])
        self.assertNotIn("error", dispute(markdown="FR-1 asks for 3, the test wants 4."))
        self.assertEqual(self.step()[1:], ("3.4-dispute", "reviewer"))
        self.assertIn("already", dispute(markdown="again")["error"])
        dispute(outcome="failed", markdown="The test is wrong: FR-1 says 3.")
        action, key, _ = self.step()
        self.assertTrue(action.startswith("Change the test of M1.1.1"), action)
        self.assertEqual(key, "3.4-test")
        dispute(outcome="passed", markdown="Changed as decided.")
        self.assertEqual(self.step()[1], "3.4-code")
        dispute(markdown="Unclear: FR-1 names no number.")
        dispute(outcome="skipped", markdown="The specification is unclear.")
        self.assertTrue(self.step()[0].startswith("Ask the user about the test of M1.1.1"))
        self.assertIn("--approved", dispute(outcome="passed")["error"])
        dispute(outcome="passed", approved=True, markdown="The user: the test stands.")
        self.assertEqual(self.step()[1], "3.4-code")
        self.assertIn("test of M1.1.1, skipped", self.log("reviews/M1.md"))


class TamperProof(test_v04.V04):
    tasks = "  - [ ] M1.1.1 T Adds | test: check_x.py\n  - [ ] M1.1.2 T Adds more | test: check_x.py\n"

    def setUp(self):
        super().setUp()
        roadmap.LOCK_TESTS = True
        self.addCleanup(setattr, roadmap, "LOCK_TESTS", False)

    def code(self, ok):
        self.write("main.py", f"OK = {ok}\n")
        self.write("check_x.py", "import main\nassert main.OK\n")

    def test_a_test_that_changed_after_it_failed_counts_only_after_a_decided_dispute(self):
        self.code(False)
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        self.write("check_x.py", "import main\n")  # weakened instead of fixing the code
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        self.assertIn("check_x.py changed since it last failed", work.work("gate", path=self.info, item="M1.1.1")["error"])
        for outcome, words in ((None, "FR-1 asks nothing here."), ("failed", "The test is wrong."), ("passed", "Changed as decided.")):
            work.work("dispute", path=self.info, item="M1.1.1", outcome=outcome, markdown=words)
        self.assertNotIn("error", work.work("gate", path=self.info, item="M1.1.1"))

    def test_a_task_that_passed_before_the_update_is_not_judged_again_by_the_lock(self):
        roadmap.LOCK_TESTS = False  # as before v0.12.9
        self.code(False)
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        self.write("check_x.py", "import main\n")
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        self.assertNotIn("error", work.work("gate", path=self.info, item="M1.1.1"))
        roadmap.LOCK_TESTS = True
        verify = lambda: " ".join(work.work("gate", path=self.info, item="M1", verify=True).get("problems", []))  # noqa: E731
        self.assertIn("changed since it last failed", verify())  # it passed on this version
        log = self.docs / "checks/M1.md"
        log.write_text(re.sub(r'"overlord":"[\d.]+",', "", log.read_text(encoding="utf-8")), encoding="utf-8")  # as v0.12.11 wrote it
        self.assertNotIn("changed since it last failed", verify())

    def test_a_test_removed_or_skipped_after_its_task_passed_fails_the_gate(self):
        self.code(False)
        self.write("check_x.py", "import main\ndef test_one(): assert main.OK\ndef test_two(): assert main.OK\ntest_one(); test_two()\n")
        for item in ("M1.1.1", "M1.1.2"):
            self.run_check(item, ["check_x.py", "main.py"])
        self.write("main.py", "OK = True\n")
        for item in ("M1.1.1", "M1.1.2"):
            self.run_check(item, ["check_x.py", "main.py"])
            self.assertNotIn("error", work.work("gate", path=self.info, item=item))
        self.write("check_x.py", "import main\ndef test_one(): assert main.OK\ntest_one()\n")
        self.assertIn("check_x.py has 1 fewer tests than when M1.1.1 passed", self.run_check("M1.1", ["check_x.py", "main.py"])["error"])
        self.write("check_x.py", "import main, unittest\ndef test_one(): assert main.OK\n@unittest.skip('later')\ndef test_two(): assert main.OK\ntest_one()\n")
        self.assertIn("check_x.py skips more tests", self.run_check("M1.1", ["check_x.py", "main.py"])["error"])


class Guard(test_v04.V04):
    """The rules for file changes, held by the harness: OpenCode's plugin and Claude Code's hook ask work.guard."""

    def refused(self, *files, harness="opencode"):
        return work.guard(self.info, harness, [str(self.root / f) for f in files])

    def test_evidence_a_task_test_while_its_code_is_built_another_harness_step_and_a_stop_are_refused(self):
        self.assertEqual(self.refused("main.py", "check_x.py"), "")  # 3.4: its test is written now
        self.assertIn("only work.py writes", self.refused("overlord/docs/checks/M1.md"))
        self.assertEqual(self.refused("../elsewhere.txt"), "")
        self.run_check("M1.1.1", ["check_x.py", "main.py"])  # red: the code is next
        self.assertIn("check_x.py is the test of M1.1.1", self.refused("check_x.py"))
        self.assertEqual(self.refused("main.py"), "")
        work.work("assign", path=self.info, owners=["builder=codex"])
        self.assertIn("belongs to codex", self.refused("main.py"))
        self.assertEqual(self.refused("main.py", harness="codex"), "")
        work.work("stop", path=self.info)
        work.work("handoff", path=self.info, sender="opencode", receiver="codex", notes=("", "", ""))
        self.assertIn("stopped", self.refused("main.py", harness="codex"))

    def test_claude_codes_hook_exits_2_with_the_reason(self):
        board = self.docs / "roadmap.md"  # the hook is a process of its own, where every module has to answer this
        board.write_text(board.read_text(encoding="utf-8").replace("| depends: none", "| depends: none | deviates: none"), encoding="utf-8")
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        guard = self.info.with_name("guard.py")  # the project's own copy, beside its info.md
        event = {"tool_name": "Edit", "tool_input": {"file_path": str(self.root / "check_x.py")}}
        done = subprocess.run([sys.executable, str(guard), "claude-code", "--hook"], input=json.dumps(event), capture_output=True, text=True, cwd=self.root)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("check_x.py is the test of M1.1.1", done.stderr)
        event["tool_name"] = "Read"
        self.assertEqual(subprocess.run([sys.executable, str(guard), "claude-code", "--hook"], input=json.dumps(event), capture_output=True, text=True,
                                        cwd=self.root).returncode, 0)

    def test_the_overlord_agent_of_claude_code_and_the_opencode_plugin_ask_the_guard(self):
        root = Path(work.__file__).resolve().parents[2]
        agent = (root / ".claude" / "agents" / "overlord.md").read_text(encoding="utf-8")
        self.assertIn("PreToolUse", agent)
        self.assertIn("overlord/tooling/guard.py", agent)
        plugin = (root / ".opencode" / "plugins" / "overlord-guard" / "index.ts").read_text(encoding="utf-8")
        self.assertIn('ctx.permission.hook("evaluate"', plugin)


@unittest.skipUnless(test_v10.NODE and subprocess.run([test_v10.NODE, "-e", "process.exit(process.features.typescript ? 0 : 1)"]).returncode == 0,
                     "needs a Node.js that runs TypeScript")
class GuardPlugin(test_v04.V04):
    def setUp(self):
        super().setUp()
        shutil.copytree(Path(__file__).resolve().parents[1] / ".opencode", self.root / ".opencode", ignore=shutil.ignore_patterns("node_modules"))
        stand_in = self.root / "node_modules/@opencode/plugin"
        stand_in.mkdir(parents=True)
        (stand_in / "package.json").write_text('{"type": "module", "exports": "./index.js"}', encoding="utf-8")
        (stand_in / "index.js").write_text("export const Plugin = { define: (plugin) => plugin }", encoding="utf-8")
        (self.root / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    EVALUATE = """
        const [, , file] = process.argv
        const hooks = {}
        await (await import("./.opencode/plugins/overlord-guard/index.ts")).default.setup({ permission: { hook: async (name, run) => { hooks[name] = run } } })
        const event = { action: "edit", effect: "allow", resources: [file] }
        await hooks.evaluate(event)
        console.log(JSON.stringify(event))"""

    def test_opencode_denies_an_edit_that_the_guard_refuses(self):
        (self.root / "evaluate.mjs").write_text(self.EVALUATE, encoding="utf-8")
        ask = lambda name: json.loads(subprocess.run([test_v10.NODE, "evaluate.mjs", name], cwd=self.root, capture_output=True,  # noqa: E731
                                                     encoding="utf-8", check=True).stdout)
        self.assertEqual(ask("main.py")["effect"], "allow")
        denied = ask("overlord/docs/test-results.md")
        self.assertEqual(denied["effect"], "deny")
        self.assertIn("only work.py writes", denied["message"])

    # What the plugins say to each other: the tool asks as in OpenCode, which hands the question to the hook.
    CHECK = """
        const hooks = {}, tools = {}, asked = []
        await (await import("./.opencode/plugins/overlord-guard/index.ts")).default.setup({ permission: { hook: async (name, run) => { hooks[name] = run } } })
        const assert = async (question) => {
          const event = { ...question, effect: "allow" }
          await hooks.evaluate(event)
          asked.push([event.action, String(event.resources[0]).replaceAll("\\\\", "/"), event.effect])
          if (event.effect === "deny") throw new Error(event.message)
        }
        const add = (tool) => { tools[tool.name] = tool }
        await (await import("./.opencode/plugins/overlord-work/index.ts")).default.setup({
          permission: { assert }, session: { context: async () => [], hook: async () => {} }, tool: { transform: async (run) => run({ add }) } })
        const context = { sessionID: "s", messageID: "m", id: "i", agent: "overlord", signal: new AbortController().signal }
        const said = await tools.overlord_check.execute(process.argv[2] ? { id: "M1.1.1", command: [process.argv[2], "check_x.py"], files: ["check_x.py", "main.py"] } : { id: "M1.1.1" }, context)
          .catch((error) => ({ content: String(error.message) }))
        console.log(JSON.stringify({ said: said.content, asked }))"""

    def test_the_check_tool_with_an_id_alone_runs_the_tests_of_the_item(self):
        self.green()
        (self.root / "check.mjs").write_text(self.CHECK, encoding="utf-8")
        done = subprocess.run([test_v10.NODE, "check.mjs"], cwd=self.root, capture_output=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        told = json.loads(done.stdout)
        said = json.loads(told["said"])
        self.assertEqual((said["passed"], said["list"], said["command"]), (True, {"own": 1}, ["python3", "check_x.py"]))
        self.assertIn(["shell", "python3 overlord/tooling/work.py check --id=M1.1.1", "allow"], told["asked"])

    def test_the_check_tool_of_overlord_may_write_its_evidence(self):
        """@fault: the guard refused the evidence file to overlord_check itself, so each check needed work.py in the shell."""
        self.green()
        (self.root / "check.mjs").write_text(self.CHECK, encoding="utf-8")
        done = subprocess.run([test_v10.NODE, "check.mjs", sys.executable], cwd=self.root, capture_output=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        told = json.loads(done.stdout)
        self.assertNotIn("only work.py writes", told["said"])
        self.assertIn("check_id", told["said"])
        self.assertTrue(any(action == "edit" and name.endswith("overlord/docs/checks/M1.md") for action, name, _ in told["asked"]), told["asked"])


class EndToEnd(test_v04.V04):
    """A feature that users go through (`flow:`) passes only with a task that tests the flow end to end."""

    def board(self, task_fields):
        board = self.docs / "roadmap.md"
        text = board.read_text(encoding="utf-8").replace("- [ ] M1.1 F Add numbers", "- [ ] M1.1 F Add numbers | flow: add two numbers")
        board.write_text(text.replace("| test: check_x.py", "| test: check_x.py" + task_fields), encoding="utf-8")

    def gate_feature(self):
        self.green()
        self.assertNotIn("error", work.work("gate", path=self.info, item="M1.1.1"))
        self.run_check("M1.1", ["check_x.py", "main.py"])
        return work.work("gate", path=self.info, item="M1.1")

    def test_a_flow_without_an_end_to_end_task_is_refused(self):
        self.board("")
        self.assertIn("M1.1 carries the flow “add two numbers”", self.gate_feature()["error"])

    def test_a_flow_with_an_end_to_end_task_passes(self):
        self.board(" | flow: add two numbers")
        self.assertNotIn("error", self.gate_feature())


class SpecifiedModule(test_v10.Documents):
    """A project with a specification and module M1 at 3.4, which covers FR-1 and NFR-1."""

    def setUp(self):
        super().setUp()
        self.fill(level="standard")
        intake._atomic_write(*intake._accept(self.info))
        (self.root / "overlord/docs/roadmap.md").write_text(
            "# Roadmap\n\nVersion: 0.0.0.0\n\n## Milestone A First\n\n### [ ] M1 Seats | depends: none | covers: FR-1, NFR-1\n"
            "- [ ] M1.1 F Book\n  - [ ] M1.1.1 T Books a seat | test: check_x.py\n\n## Backlog\n", encoding="utf-8")
        (self.root / "overlord/docs/modules").mkdir(exist_ok=True)
        (self.root / "overlord/docs/modules/M1.md").write_text("# M1 Seats\n\nBuilds FR-1 within NFR-1.\n", encoding="utf-8")
        (self.root / "main.py").write_text("print(1)\n", encoding="utf-8")
        set_cursor(self.info, "3.4", "overlord/3_development_loop/4_build_task/skills.md", "Continue.")

    def write_test(self, text):
        (self.root / "check_x.py").write_text(text + "raise SystemExit(1)\n", encoding="utf-8")

    def step(self):
        return work.work("resume", path=self.info)["next_action"]


class Citations(SpecifiedModule):
    """Tests and code name the requirements they check and build (`@spec FR-1`); before any code the specification,
    the module's plan and its tests agree."""

    def test_before_any_code_the_tests_cite_what_the_module_covers_and_nothing_unknown(self):
        self.write_test("")
        work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        self.assertIn("Make module M1 agree before any code: no test of M1 cites FR-1, NFR-1", self.step())
        self.assertIn("Make module M1 agree", work.work("gate", path=self.info, item="M1.1.1")["error"])  # nor can its first task pass
        self.write_test("# @spec FR-1, NFR-1, FR-77\n")
        self.assertIn("check_x.py cites FR-77, which the specification does not have", self.step())
        self.write_test("# @spec FR-1, NFR-1\n")
        self.assertTrue(self.step().startswith("Write least code to make M1.1.1 pass"))

    def test_a_part_that_waits_does_not_stop_the_code_of_the_rest(self):
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("\n## Backlog", "- [ ] M1.2 F Cancel\n  - [ ] M1.2.1 T Cancels a seat | test: check_y.py\n\n## Backlog"), encoding="utf-8")
        self.write_test("# @spec FR-1\n")
        work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        self.assertIn("M1.2.1", self.step())
        said = work.work("wait", path=self.info, item="M1.2", markdown="Until when?")
        self.assertTrue(said["next_action"].startswith("Write least code to make M1.1.1 pass"), said)
        self.assertIn("No code cites FR-1", work._uncited(self.info, work._roadmap(self.info)[1], "M1"))

    def test_the_module_gate_needs_code_that_cites_its_functional_requirements(self):
        rm = work._roadmap(self.info)[1]
        self.assertIn("No code cites FR-1", work._uncited(self.info, rm, "M1"))
        (self.root / "main.py").write_text("# @spec FR-1\nprint(1)\n", encoding="utf-8")
        self.assertIn("No test of M1 cites FR-1, NFR-1", work._uncited(self.info, rm, "M1"))
        self.write_test("# @spec FR-1, NFR-1\n")
        self.assertEqual(work._uncited(self.info, rm, "M1"), "")  # NFR-1 is checked by tests, not cited in code
        (self.root / "main.py").write_text("# @spec FR-1, FR-9\nprint(1)\n", encoding="utf-8")
        self.assertIn("main.py cites FR-9", work._uncited(self.info, rm, "M1"))

    def test_a_check_that_could_not_pass_the_gate_whatever_it_says_does_not_run(self):
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("M1 Seats", "M1 Payments"), encoding="utf-8")
        counts = "# @spec FR-1, NFR-1\nopen('ran', 'a').write('x')\n"
        ran = lambda: len((self.root / "ran").read_text(encoding="utf-8")) if (self.root / "ran").is_file() else 0  # noqa: E731
        check = lambda item, *command, **more: work.work("check", path=self.info, command=["python3", *(command or ["check_x.py"])],  # noqa: E731
                                                         files=["check_x.py", "main.py", *command], kind="behavior", item=item, **more)
        self.write_test(counts)
        self.assertFalse(check("M1.1.1")["passed"])
        (self.root / "check_x.py").write_text(counts, encoding="utf-8")
        with mock.patch.object(work.roadmap, "LOCK_TESTS", False):
            for item in ("M1.1.1", "M1.1"):
                if item == "M1.1":
                    work.work("wait", path=self.info, item=item, markdown="In which currency?")
                    self.assertIn("M1.1 waits for the user: “In which currency?”", check(item)["error"])
                    work.work("wait", path=self.info, item=item, outcome="passed", markdown="In euros")
                self.assertTrue(check(item)["passed"], item)
                self.assertNotIn("error", work.work("gate", path=self.info, item=item))
        (self.root / "all.py").write_text("import runpy\nrunpy.run_path('check_x.py')\n", encoding="utf-8")
        (self.root / "overlord/_config/pipeline.json").write_text(json.dumps({"steps": [{"name": "lint", "command": ["python3", "-c", "raise SystemExit(1)"], "when": "module"}]}), encoding="utf-8")
        self.assertTrue(check("M1", "all.py")["passed"])  # the hunt has not ended: it runs what it wants
        (self.root / "bad.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        self.assertFalse(check("M1", "bad.py", "check_x.py")["passed"])  # also with every test of the module, before the security pass
        for action, outcome in (("hunt", "passed"), ("document", "skipped")):
            work.work(action, path=self.info, item="M1", outcome=outcome, markdown="Nothing.")
        before, checks = ran(), work._checks(self.info)
        said = check("M1", "all.py")["error"]
        self.assertTrue(said.startswith("Nothing ran: whatever the tests say, M1 could not pass its gate."), said)
        for part in ("The command does not name every test file of M1, also when its script runs them", "--command=check_x.py", "No code cites FR-1.", "do its access and data review first"):
            self.assertIn(part, said)
        self.assertNotIn("pipeline", said)  # its steps take time too: they come when nothing else is missing
        self.assertEqual((ran(), work._checks(self.info)), (before, checks))
        (self.root / "main.py").write_text("# @spec FR-1\nprint(1)\n", encoding="utf-8")
        (self.root / "overlord/docs/security").mkdir(exist_ok=True)
        (self.root / "overlord/docs/security/M1.md").write_text("# Security\n\nNothing.\n", encoding="utf-8")
        self.assertIn("The pipeline failed at lint", check("M1", "all.py", "check_x.py")["error"])
        (self.root / "overlord/_config/pipeline.json").unlink()
        self.assertEqual(ran(), before)
        with mock.patch.object(work, "_open", return_value=["check_x.py"]), mock.patch.object(work, "_secrets", return_value=["check_x.py:2"]):  # a made-up key, maybe
            self.assertTrue(check("M1", "all.py", "check_x.py", commit="M1")["passed"])  # the commit names both ways out
        self.assertEqual(ran(), before + 1)
        (self.root / "main.py").write_text("print(2)\n", encoding="utf-8")
        self.assertTrue(check("M1", "all.py")["passed"])  # the test of a repair, and the gate says what is missing
        self.assertIn("No code cites FR-1.", work.work("gate", path=self.info, item="M1")["error"])

    def test_a_module_under_way_when_the_project_updated_goes_on_as_it_began(self):
        self.write_test("")
        work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        log = self.root / "overlord/docs/checks/M1.md"
        log.write_text(re.sub(r'"overlord":"[\d.]+",', "", log.read_text(encoding="utf-8")), encoding="utf-8")  # as v0.12.11 wrote it
        self.assertTrue(self.step().startswith("Write least code to make M1.1.1 pass"))
        self.assertEqual(work._uncited(self.info, work._roadmap(self.info)[1], "M1"), "")


@unittest.skipUnless(test_v10.NODE, "needs Node.js")
class RerunsNeverWider(test_v04.V04):
    """A failed check runs its failed tests once more alone, never more than the check ran, and never a task's expected red run."""
    tasks = "  - [ ] M1.1.1 T Edges | test: test/b.test.js\n"

    def setUp(self):
        super().setUp()
        self.write("test/a.test.js", "const test = require('node:test')\ntest('a works', () => {})\n")
        self.write("test/b.test.js", "const test = require('node:test')\nconst assert = require('node:assert')\n"
                   "test('b edge (x)', () => { assert.strictEqual(require('../main.js'), 2) })\ntest('b other', () => {})\n")
        self.write("main.js", "module.exports = 1\n")
        self.runs = []
        real = work._run
        self.addCleanup(setattr, work, "_run", real)
        work._run = lambda command, *rest, **more: (self.runs.append(list(command)), real(command, *rest, **more))[1]

    def check(self):
        return work.work("check", path=self.info, command=["node", "--test", "test/b.test.js"],
                         files=["test/b.test.js", "main.js"], kind="behavior", item="M1.1.1")

    def test_a_tasks_first_red_run_is_not_run_again(self):
        self.assertFalse(self.check()["passed"])
        self.assertEqual(len(self.runs), 1)

    def test_the_rerun_names_the_failed_test_and_keeps_the_files(self):
        self.write("main.js", "module.exports = 2\n")
        self.assertTrue(self.check()["passed"])  # it passed once: a failure now is not expected
        self.write("main.js", "module.exports = 1\n")
        self.runs.clear()
        self.assertFalse(self.check()["passed"])
        self.assertEqual(len(self.runs), 2, self.runs)
        rerun = self.runs[1]
        self.assertEqual(rerun[-1], "test/b.test.js")
        self.assertIn("--test-name-pattern=^(?:b edge \\(x\\))$", rerun)
        self.assertNotIn("test/a.test.js", " ".join(rerun))

    def test_without_known_failures_nothing_wider_runs(self):
        for command in (["node", "--test", "test/b.test.js"], ["python", "-m", "unittest", "tests.test_a"], ["python", "-m", "pytest", "tests/a.py"],
                        ["pytest"], ["cargo", "test"], ["go", "test", "./..."], ["npx", "vitest", "run", "a.test.ts"], ["dotnet", "test"]):
            self.assertIsNone(work._only(command, []), command)
        for command in (["cargo", "test"], ["go", "test", "./a"], ["npx", "jest", "a.test.js"], ["dotnet", "test"]):
            self.assertIsNone(work._only(command, ["x"]), command)  # their failed names are not rerun here
        self.assertEqual(work._only(["python", "-m", "unittest", "tests.test_a"], ["tests.test_a.A.test_b"]), ["python", "-m", "unittest", "tests.test_a.A.test_b"])
        self.assertEqual(work._failed_tests("✖ b edge (x) (1.2ms)\n✖ failing tests:\n\ntest at test/b.test.js:3:1\n✖ b edge (x) (1.2ms)\nnot ok 2 - b other\n",
                                            ["node", "--test", "test/b.test.js"]), ["b edge (x)", "b other"])


class TenetsAndModelNotes(SpecifiedModule):
    def brief(self, step, action):
        return work._brief(self.info, {"step": step, "status": "Active", "next_action": action})

    def test_the_brief_gives_the_tenets_and_a_reviewer_what_the_builder_is_known_to_miss_without_its_name(self):
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(
            "## 3. Requirements", "### Tenets\n\n1. Safety over speed\n2. Plain words over short ones\n\n## 3. Requirements", 1), encoding="utf-8")
        (self.root / "overlord/docs/model-notes.md").write_text(
            "# Model notes\n\n## gpt-5\n\n- Leaves files open after an error.\n\n## other\n\n- Something else.\n", encoding="utf-8")
        work.work("assign", path=self.info, owners=["builder=codex gpt-5 high"])
        building = self.brief("3.4", "Write least code to make M1.1.1 pass")
        self.assertIn("## Tenets, the first wins\n\n1. Safety over speed\n2. Plain words over short ones", building)
        self.assertNotIn("Leaves files open", building)
        review = self.brief("3.6", "Review module M1")
        self.assertIn("## What the author of this code is known to miss\n\n- Leaves files open after an error.", review)
        self.assertNotIn("Something else", review)
        self.assertNotIn("gpt-5", review)
        # Notes from before the short names count for them, and the other way round.
        for heading, model in (("claude-opus-5-6", "opus"), ("opus", "claude-opus-5-6")):
            (self.root / "overlord/docs/model-notes.md").write_text(f"# Model notes\n\n## {heading}\n\n- Forgets the time zone.\n", encoding="utf-8")
            work.work("assign", path=self.info, owners=[f"builder=opencode {model} high"])
            self.assertIn("- Forgets the time zone.", self.brief("3.6", "Review module M1"))


class ReviewersAndFixers(SpecifiedModule):
    def brief(self, action):
        return work.work(action, path=self.info, item="M1")["reviewer"]

    def test_a_blind_review_gets_the_requirements_and_the_evidence_and_mutation_tests_are_for_the_full_path(self):
        (self.root / "check_x.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        review = self.brief("review")
        self.assertTrue(review["requirements"] and review["requirements"][0].startswith("FR-1: "), review)
        self.assertIn("checks/M1.md", review["evidence"])
        self.assertIn("Make small temporary changes", self.brief("hunt")["mutation"])
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("covers: FR-1, NFR-1", "covers: FR-1, NFR-1 | path: light"), encoding="utf-8")
        self.assertIn("No mutation testing", self.brief("hunt")["mutation"])

    def test_the_fixer_tries_the_set_number_of_patches(self):
        (self.root / "check_x.py").write_text("# @spec FR-1, NFR-1\nraise SystemExit(1)\n", encoding="utf-8")
        for _ in range(3):
            work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        action = self.step()
        self.assertTrue(action.startswith("Fix M1.1.1"), action)
        self.assertIn("up to 3 candidate patches", action)


class SecurityAndRisk(unittest.TestCase):
    """A module that names something risky gets a security pass before its gate, and the user approves only risky modules where they chose `risky`."""
    BOARD = ("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 {title} | depends: none | hunted: 2026-12-19 | docs: 2026-12-19{more}\n"
             "- [x] M1.1 F Shows the list | gate: g1\n  - [x] M1.1.1 T Checks it | test: t.py | red: r1 | green: g1\n## Backlog\n")

    def position(self, title, more="", unsecured=True, approval="user"):
        board = self.BOARD.format(title=title, more=more)
        rm = roadmap.Roadmap.parse(board.replace("### [ ] M1", "### [x] M1") if "gate:" in more else board)
        rm.unsecured, rm.approvals = (lambda module: unsecured), {"3.7": approval}
        return roadmap.position(rm, [])

    def test_a_risky_module_gets_a_security_pass_before_its_gate(self):
        step, item, action = self.position("Passwords")
        self.assertEqual((step, item), ("3.6", "M1"))
        self.assertTrue(action.startswith("Do the access and data review of module M1, which names “Passwords”"), action)
        self.assertEqual(assignments.key_for(step, action), "3.6-hunt")
        self.assertTrue(self.position("Passwords", unsecured=False)[2].startswith("Run `work.py check --id M1`"))
        self.assertTrue(self.position("Colors")[2].startswith("Run `work.py check --id M1`"))  # nothing risky

    def test_risky_approval_asks_the_user_only_for_a_risky_module(self):
        done = " | gate: g1 | inspected: 2026-12-19"
        self.assertTrue(self.position("Passwords", done, approval="risky")[2].startswith("Summarize module M1 for the user and wait"))
        self.assertTrue(self.position("Colors", done, approval="risky")[2].startswith("Sign module M1 off, as the user lets you"))
        self.assertEqual(assignments._approval("3.7", "risky"), "risky")
        with self.assertRaises(ValueError):
            assignments._approval("3.5", "risky")  # its tests decide it

    def test_the_security_pass_is_written_and_older_modules_go_on_as_they_began(self):
        with tempfile.TemporaryDirectory() as folder:
            info = workspace.make_workspace(Path(folder))
            board = info.parent.parent / "docs" / "roadmap.md"
            board.write_text(self.BOARD.format(title="Passwords", more=""), encoding="utf-8")
            rm = work._roadmap(info)[1]
            self.assertTrue(rm.unsecured("M1"))
            report = info.parent.parent / "docs" / "security" / "M1.md"
            report.parent.mkdir()
            report.write_text("# Security pass of M1\n\nIt trusts the password form; a test shows that a wrong one is refused.\n", encoding="utf-8")
            self.assertFalse(rm.unsecured("M1"))


class MetricsAndBudget(test_v04.V04):
    def spend(self, minutes):
        (self.docs / "time.md").write_text(f"# Time\n\n- 2026-12-19T10:00:00 2026-12-19T{10 + minutes // 60:02d}:{minutes % 60:02d}:00 3.4 M1.1.1\n", encoding="utf-8")

    def test_metrics_come_from_the_records(self):
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        self.spend(30)
        found = work.work("metrics", path=self.info)
        self.assertEqual({k: found["modules"]["M1"][k] for k in ("work", "checks", "failed_checks", "hunts", "failed_hunts")},
                         {"work": 30, "checks": 1, "failed_checks": 1, "hunts": 0, "failed_hunts": 0})
        self.assertIn("tokens", found["cost"])

    def test_a_module_past_its_budget_waits_for_the_user(self):
        board = self.docs / "roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("### [ ] M1 Core | depends: none", "### [ ] M1 Core | depends: none | budget: 20"), encoding="utf-8")
        self.spend(10)
        self.assertFalse(work.work("resume", path=self.info)["next_action"].startswith("Module M1 used"))
        self.spend(30)
        action = work.work("resume", path=self.info)["next_action"]
        self.assertTrue(action.startswith("Module M1 used 30 of its 20 minutes"), action)


class Pipeline(test_v04.V04):
    """The project's pipeline: its check steps in order, fast first, the same on this computer, and at every module gate."""

    def steps(self, *steps):
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [
            {"name": name, "command": ["python3", "-c", code], "inputs": inputs, **({"when": when[0]} if when else {})}
            for name, code, inputs, *when in steps]}))

    def test_steps_run_in_order_stop_at_the_first_failure_and_rerun_only_what_changed(self):
        self.write("src/a.py", "x = 1\n")
        self.steps(("lint", "pass", ["src"]), ("unit", "raise SystemExit(1)", ["src", "check_x.py"]), ("build", "pass", ["src"]))
        first = pipeline.run(self.root)
        self.assertEqual([(s["name"], s["result"]) for s in first["steps"]], [("lint", "passed"), ("unit", "failed")])
        self.assertFalse(first["passed"])
        again = pipeline.run(self.root)
        self.assertEqual([s["result"] for s in again["steps"]], ["unchanged", "failed"])  # a failed step always runs again
        self.write("src/a.py", "x = 2\n")
        self.assertEqual(pipeline.run(self.root)["steps"][0]["result"], "passed")
        self.assertEqual([s["result"] for s in pipeline.run(self.root, ci=True)["steps"]], ["passed", "failed"])  # with ci everything runs

    def test_a_module_gate_runs_only_the_quick_module_steps_and_the_milestone_runs_them_all(self):
        self.write("ran.txt")
        self.steps(("lint", "pass", ["src"], "module"), ("unit", "open('ran.txt', 'a').write('unit'); raise SystemExit(1)", ["src"]))
        self.assertEqual(work._pipeline_problem(self.info, "module"), "")
        self.assertEqual((self.root / "ran.txt").read_text(encoding="utf-8"), "")  # the test suite waits for the milestone
        self.assertIn("The pipeline failed at unit", work._pipeline_problem(self.info))
        self.assertEqual([s["result"] for s in pipeline.run(self.root, ci=True)["steps"]], ["passed", "failed"])
        self.steps(("lint", "raise SystemExit(1)", ["src"], "module"))
        self.assertIn("The pipeline failed at lint", work._pipeline_problem(self.info, "module"))
        self.steps(("unit", "pass", ["src"]))
        self.assertEqual(work._pipeline_problem(self.info, "module"), "")  # no module steps: nothing more at a module gate
        self.steps(("unit", "pass", ["src"], "always"))
        self.assertIn("module or milestone", work._pipeline_problem(self.info))
        (self.root / "overlord/_config/pipeline.json").unlink()
        self.assertEqual(work._pipeline_problem(self.info), "")  # no pipeline: nothing to run

    def test_each_check_records_its_commit_and_the_version_of_its_runner(self):
        self.run_check("M1.1.1", ["check_x.py", "main.py"])
        record = work._checks(self.info)[-1]
        self.assertIn("commit", record)
        self.assertTrue(record["tools"]["python3"].startswith("Python 3"), record["tools"])


class PipelineAgain(test_v04.V04):
    def test_at_the_end_of_a_milestone_only_the_failed_files_run_again(self):
        test = "import pathlib, unittest\nclass T(unittest.TestCase):\n    def test_it(self):\n        with open('log', 'a') as f: f.write('{0} ')\n        self.assertTrue(pathlib.Path('{0}.ok').exists())\n"
        for name in "abc":
            self.write(f"tests/test_{name}.py", test.format(name))
        for name in "ac":
            self.write(f"{name}.ok")
        self.write("src/x.py", "A = 1\n")
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "unit", "command": ["python3", "-m", "unittest", *(f"tests/test_{n}.py" for n in "abc")], "inputs": ["src", "tests"]}]}))

        def ran(again):
            (self.root / "log").unlink(missing_ok=True)
            passed = pipeline.run(self.root, again=again)["steps"][0]["result"] == "passed"
            return passed, sorted(set((self.root / "log").read_text().split()))
        self.assertEqual(ran("M1"), (False, ["a", "b", "c"]))
        self.write("src/x.py", "A = 2\n")
        self.assertEqual(ran("M1"), (False, ["b"]))
        self.assertEqual(ran("M2"), (False, ["a", "b", "c"]))  # the next milestone begins anew
        self.write("b.ok")
        self.assertEqual(ran("M2"), (True, ["b"]))


class MilestonePipeline(test_release_cycle.ReleaseCycle):
    """Stage 4 runs the whole pipeline before the test results count."""
    for name in dir(test_release_cycle.ReleaseCycle):
        if name.startswith("test"):
            locals()[name] = None  # only the test below, not the release cycle again
    del name

    def test_stage_4_runs_the_whole_pipeline(self):
        self.build("M1", "check_x.py")
        (self.root / "overlord/_config/pipeline.json").write_text(json.dumps({"steps": [
            {"name": "unit", "command": ["python3", "-c", "raise SystemExit(1)"], "inputs": ["main.py"]}]}), encoding="utf-8")
        refused = self.do("checkpoint", phase="testing", outcome="passed", markdown="ok", check_id=self.check()["check_id"], files=["check_ok.py"])
        self.assertIn("The pipeline failed at unit", refused["error"])


class Invariants(SpecifiedModule):
    def brief(self, step, action):
        return work._brief(self.info, {"step": step, "status": "Active", "next_action": action})

    def test_tests_hunts_and_reviews_get_the_invariants_and_protocols(self):
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(
            "## 6. System overview", "### Invariants and protocols\n\n- A seat is sold at most once.\n- Sync: send, wait for the answer, retry twice.\n\n## 6. System overview", 1),
            encoding="utf-8")
        rules = "## Invariants and protocols\n\n- A seat is sold at most once.\n- Sync: send, wait for the answer, retry twice."
        self.assertIn(rules, self.brief("3.4", "Write a failing test for M1.1.1 at check_x.py and run check."))
        self.assertIn(rules, self.brief("3.6", "Review module M1"))
        self.assertIn(rules, self.brief("3.6", "Hunt for bugs in module M1"))
        self.assertNotIn("sold at most once", self.brief("3.4", "Write least code to make M1.1.1 pass"))


class TidyPipeline(test_v09.Tidy):
    """The whole suite of the tidying up (3.8) is the pipeline."""
    for name in dir(test_v09.Tidy):
        if name.startswith("test"):
            locals()[name] = None  # only the test below, not the tidy tests again
    del name

    def test_the_tidying_up_runs_the_whole_pipeline(self):
        self.complete(last=False)
        self.tidy()
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [
            {"name": "unit", "command": ["python3", "-c", "raise SystemExit(1)"], "inputs": ["main.py"]}]}))
        self.assertIn("Run it once on this code: check --id M1", self.tidy("passed", "Nothing.")["error"])
        self.assertIn("The pipeline failed at unit", work.work("tidy", path=self.info, item="M1", outcome="skipped", approved=True)["error"])
        self.assertIn("unit: failed", work.work("check", path=self.info, item="M1")["output"])
        self.assertIn("Run it once on this code: check --id M1", self.tidy("passed", "Nothing.")["error"])
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [
            {"name": "unit", "command": ["python3", "-c", "pass"], "inputs": ["main.py"]}]}))
        self.assertTrue(work.work("check", path=self.info, item="M1")["passed"])
        self.assertEqual(self.tidy("passed", "Nothing.")["step"], "3.1")

    def test_after_the_last_module_stage_4_runs_it(self):
        self.complete()
        self.tidy()
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "unit", "command": ["python3", "-c", "raise SystemExit(1)"], "inputs": ["main.py"]}]}))
        self.assertEqual(self.tidy("passed", "Nothing.")["step"], "4.1")


class Lessons(test_v04.V04):
    """The user's lessons, kept outside every project: agents read them in each brief and add what they learn, in general words."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lessons = Path(folder.name) / "lessons.md"
        self.addCleanup(os.environ.__setitem__, "OVERLORD_LESSONS", os.environ.get("OVERLORD_LESSONS", ""))
        os.environ["OVERLORD_LESSONS"] = str(self.lessons)

    def learn(self, words, step=""):
        return work.work("lesson", path=self.info, markdown=words, to_step=step)

    def test_a_lesson_is_kept_once_in_general_words_and_the_brief_gives_those_of_its_step_first(self):
        self.assertNotIn("error", self.learn("Close files in a finally block, also on errors."))
        self.assertNotIn("error", self.learn("Name the tests after the behavior, not the function.", "3.4"))
        self.learn("Close files in a finally block, also on errors.")
        self.assertEqual(self.lessons.read_text(encoding="utf-8").count("Close files"), 1)
        self.assertIn("without the project's name", self.learn(f"In {self.root.name} the parser is slow.")["error"])
        self.assertIn("one line", self.learn("First.\nSecond.")["error"])
        brief = work._brief(self.info, {"step": "3.4", "status": "Active", "next_action": "Write least code to make M1.1.1 pass"})
        self.assertIn("## Lessons from earlier work\n\n- [3.4] Name the tests after the behavior, not the function.\n- Close files", brief)


class ParallelModules(test_v04.V04):
    """Modules that wait for nothing unfinished and own different files are built at once, each on its own branch."""
    BOARD = ("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 Core | depends: none | owns: src/core\n- [ ] M1.1 F Add\n  - [ ] M1.1.1 T Adds | test: check_x.py\n\n"
             "### [ ] M2 Print | depends: none | owns: {two}\n- [ ] M2.1 F Print\n  - [ ] M2.1.1 T Prints | test: check_y.py\n\n"
             "### [ ] M3 Save | depends: M1\n## Backlog\n")

    def board(self, two="src/print", on=True):
        (self.docs / "roadmap.md").write_text(self.BOARD.format(two=two), encoding="utf-8")
        self.write("overlord/_config/branches.json", json.dumps({"merge_into_dev": "user", "copilot_review": False, "parallel_modules": on}))

    def parse(self, two="src/print", on=True):
        rm = roadmap.Roadmap.parse(self.BOARD.format(two=two))
        rm.parallel_on = on
        return rm

    def test_the_branch_of_a_parallel_module_works_on_that_module(self):
        self.board()
        rm = self.parse()
        self.assertEqual(roadmap.position(rm, [])[1], "M1.1.1")
        rm.focus = "M2"
        self.assertEqual(roadmap.position(rm, [])[1], "M2.1.1")
        clash = self.parse("src/core/print")
        clash.focus = "M2"
        self.assertEqual(roadmap.position(clash, [])[1], "M2.1.1")  # also when it owns files of M1: `parallel` does not offer it, but this is its branch
        off = self.parse(on=False)
        off.focus = "M2"
        self.assertEqual(roadmap.position(off, [])[1], "M2.1.1")  # and whatever the setting says there
        self.assertEqual([g["module"] for g in work.work("parallel", path=self.info)["parallel"]], ["M1", "M2"])  # M3 waits for M1
        self.board(on=False)
        self.assertEqual(work.work("parallel", path=self.info)["parallel"], [])

    def test_a_file_that_a_parallel_module_owns_is_not_changed_from_another(self):
        self.board()
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        self.git("switch", "-q", "-c", "m2-print")
        self.write("src/core/add.py", "x = 1\n")
        self.assertIn("M1 owns src/core", work.guard(self.info, "opencode", [str(self.root / "src/core/add.py")]))
        self.assertEqual(work.guard(self.info, "opencode", [str(self.root / "src/print/out.py")]), "")


class BriefOrder(SpecifiedModule):
    def test_what_stays_comes_first_and_what_the_records_claim_is_marked_for_checking(self):
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(
            "## 3. Requirements", "### Tenets\n\n1. Safety over speed\n\n## 3. Requirements", 1), encoding="utf-8")
        (self.root / "check_x.py").write_text("# @spec FR-1, NFR-1\nraise SystemExit(1)\n", encoding="utf-8")
        work.work("check", path=self.info, command=["python3", "check_x.py"], files=["check_x.py", "main.py"], kind="behavior", item="M1.1.1")
        brief = work._brief(self.info, {"step": "3.4", "status": "Active", "next_action": "Write least code to make M1.1.1 pass"})
        order = [brief.index(part) for part in ("## Tenets", "## Claims to verify against", "## Last check")]
        self.assertEqual(order, sorted(order), brief)
        self.assertIn("- M1.1.1: open", brief)


if __name__ == "__main__":
    unittest.main()
