"""Overlord computes which tests a task, a feature, a module, a repair, a merge and the end of a milestone run: a check without a command runs exactly these."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected  # noqa: E402
import batch  # noqa: E402
import pipeline  # noqa: E402
import project_files  # noqa: E402
import test_v04  # noqa: E402
import work  # noqa: E402
from test_merging import BOARD, Worktrees  # noqa: E402

USE = 'import sys\nsys.path.insert(0, ".")\nfrom src.{} import A\nassert A\n'


class Built(Worktrees):
    users = 3

    def prepare(self):
        self.write(self.dev, "src/far.py", "from src.shared import A\n")
        self.write(self.dev, "tests/far/test_far.py", USE.format("far"))
        for n in range(self.users):
            self.write(self.dev, f"tests/uses/test_{n}.py", USE.format("shared"))

    def built(self, module="M1"):
        """The module with its code, and a change of a file that others use."""
        self.root = self.branch(module)
        self.build(module)
        self.write(self.root, "src/shared.py", "A = 5\nB = 2\nC = 3\n")
        self.commit(self.root, "Another A")
        self.ok("hunt", self.root, item=module, outcome="passed", markdown="No bugs.")
        self.ok("document", self.root, item=module, outcome="skipped", markdown="Nothing to say.")

    def run_own(self, item="M1", root=None, **more):
        said = self.ok("check", root or self.root, item=item, **more)
        last = work._checks((root or self.root) / "overlord/tooling/info.md")[-1]
        ran = {word for part in last.get("parts") or [last] for word in part["command"] if word.startswith("tests/")}
        return said, ran

    def signed(self):
        self.built()
        self.run_own()
        self.ok("gate", self.root, item="M1")
        self.ok("review", self.root, item="M1", outcome="passed", markdown="No defects.")
        self.sign("M1")


class Table(Built):
    def test_a_task_runs_its_own_test_and_a_feature_those_of_its_tasks(self):
        self.built()
        for item in ("M1.1.1", "M1.1"):
            said, ran = self.run_own(item)
            self.assertEqual((said["passed"], said["list"], ran), (True, {"own": 1}, {"tests/one/test_it.py"}))
        self.assertIn("src/one/it.py", work._checks(self.root / "overlord/tooling/info.md")[-1]["files"])

    def test_a_module_runs_its_own_tests_and_those_that_use_the_changed_code_themselves(self):
        self.built()
        self.assertIn("`work.py check --id M1`", self.ok("resume", self.root)["next_action"])
        said, ran = self.run_own()
        self.assertEqual((said["passed"], said["list"]), (True, {"own": 1, "direct": 3}))
        self.assertEqual(ran, {"tests/one/test_it.py", *(f"tests/uses/test_{n}.py" for n in range(3))})  # not tests/far, which uses it through another file
        self.ok("gate", self.root, item="M1")

    def test_a_test_that_the_module_wrote_beside_its_tasks_is_its_own(self):
        self.built()
        self.write(self.root, "tests/uses/test_0.py", USE.format("shared") + "assert A == 5\n")
        self.write(self.root, "tests/one/test_more.py", "pass\n")
        said, ran = self.run_own()
        self.assertEqual(said["list"], {"own": 3, "direct": 2})
        self.assertIn("tests/one/test_more.py", ran)

    def test_a_folder_of_tests_among_the_files_runs_none_of_them(self):
        self.built()
        said, ran = self.run_own(files=["src", "tests"])
        self.assertEqual((said["list"], len(ran)), ({"own": 1, "direct": 3}, 4))
        self.assertNotIn("tests/far/test_far.py", work._checks(self.root / "overlord/tooling/info.md")[-1]["files"])  # it did not run

    def test_a_test_that_is_named_runs_too(self):
        self.built()
        said, ran = self.run_own(files=["tests/far/test_far.py"])
        self.assertEqual((said["list"], "tests/far/test_far.py" in ran), ({"own": 2, "direct": 3}, True))

    def test_after_a_repair_only_its_test_runs(self):
        self.built()
        self.run_own()
        self.assertIn("Nothing changed since", self.do("check", self.root, item="M1")["error"])
        self.write(self.root, "src/one/it.py", '"""Says one."""\nsaid = "one, repaired"\n')
        self.assertIn("src/one/it.py changed. Run check --id=M1, with --file for the test of the repair.", self.do("check", self.root, item="M1")["error"])
        said, ran = self.run_own(files=["tests/one/test_it.py"])
        self.assertEqual((said["passed"], said["list"]["again"], ran), (True, 1, {"tests/one/test_it.py"}))
        self.ok("gate", self.root, item="M1")

    def test_after_a_change_of_comments_alone_the_check_still_counts(self):
        self.built()
        code = "import os\n\n\ndef one():\n    return 'one'  # said\n"
        self.write(self.root, "src/one/it.py", code)
        self.commit(self.root, "One")
        self.ok("hunt", self.root, item="M1", outcome="passed", markdown="No bugs.")
        self.run_own()
        self.write(self.root, "src/one/it.py", code.replace("def", "# Says one, @spec FR-1.\ndef").replace("  # said", ""))
        self.ok("gate", self.root, item="M1")
        self.write(self.root, "src/one/it.py", code.replace("def", "# type: ignore\ndef"))
        self.assertIn("src/one/it.py", self.do("gate", self.root, item="M1", signoff=True, approved=True)["error"])
        self.write(self.root, "src/one/it.py", code)
        self.commit(self.root, "Gated")
        self.ok("review", self.root, item="M1", outcome="passed", markdown="No defects.")
        self.sign("M1")
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "passed")
        self.write(self.root, "src/one/it.py", code + "# The end.\n")
        self.commit(self.root, "A comment")
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "passed")
        self.write(self.root, "src/one/it.py", code + "del os\n")
        self.commit(self.root, "Code")
        self.assertNotEqual(self.ok("status", self.root)["merge_check"]["state"], "passed")

    def test_after_a_failure_only_what_failed_runs_again(self):
        self.built()
        self.write(self.root, "src/shared.py", "A = 0\n")
        self.write(self.root, "tests/uses/test_1.py", "pass\n")
        said, ran = self.run_own()
        self.assertEqual((said["passed"], len(ran)), (False, 4))
        self.assertIn("it runs only what failed", said["next_action"])
        self.write(self.root, "src/shared.py", "A = 700\n")  # another size, or Python may take its old bytecode
        said, ran = self.run_own()
        self.assertEqual((said["passed"], ran), (True, {"tests/uses/test_0.py", "tests/uses/test_2.py"}))
        self.ok("gate", self.root, item="M1")

    def test_a_command_of_ones_own_may_always_run_more(self):
        self.built()
        said = self.ok("check", self.root, item="M1", command=["python3", "tests/one/test_it.py"], files=["src", "tests"], kind="behavior")
        self.assertEqual((said["passed"], said.get("list")), (True, None))
        self.ok("gate", self.root, item="M1")

    def test_a_merge_runs_nothing_without_new_code_and_the_modules_own_tests_with_it(self):
        self.signed()
        self.write(self.dev, "README.md", "# Parts\n")
        self.commit(self.dev, "Say what it is")
        self.ok("merge", self.root)
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "passed", self.ok("status", self.root)["merge_check"])
        self.write(self.dev, "src/shared.py", "A = 1\nB = 2\nC = 4\n")
        self.commit(self.dev, "Another C")
        self.ok("merge", self.root)
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "missing")
        said, ran = self.run_own()
        self.assertEqual((said["list"], ran, said["merge_check"]["state"]), ({"own": 1}, {"tests/one/test_it.py"}, "passed"))

    def end(self):
        """The milestone is complete: its tidying up."""
        for module in ("M1", "M2", "M3"):
            if module != "M1":
                self.branch(module)
                self.build(module)
                self.finish(module)
            self.merge(module)
        self.git(self.dev, "switch", "-q", "-c", "m3-tidy")
        self.ok("tidy", self.dev, item="M3")

    def test_the_end_of_a_milestone_runs_everything_once_and_then_only_what_failed(self):
        self.signed()
        self.end()
        self.write(self.dev, "tests/far/test_far.py", USE.format("far") + "assert A == 9\n")
        self.commit(self.dev, "Far away")
        said, ran = self.run_own("M3", self.dev)
        self.assertEqual((said["passed"], said["list"], len(ran)), (False, {"all": 7}, 7))
        self.write(self.dev, "tests/far/test_far.py", USE.format("far"))
        self.write(self.dev, "tests/uses/test_1.py", USE.format("shared") + "assert A\n")
        said, ran = self.run_own("M3", self.dev)
        self.assertEqual((said["passed"], ran), (True, {"tests/far/test_far.py", "tests/uses/test_1.py"}))  # what failed, and a test that changed
        self.ok("hunt", self.dev, item="M3", outcome="passed", markdown="No bugs.")
        self.ok("tidy", self.dev, item="M3", outcome="passed", markdown="Nothing is worth it.")

    def test_the_end_of_a_milestone_waits_for_its_whole_suite(self):
        self.signed()
        self.end()
        done = self.do("tidy", self.dev, item="M3", outcome="passed", markdown="Nothing is worth it.")
        self.assertIn("The milestone is complete, and no module ran the whole suite", done["error"])


class Repaired(Built):
    """After the run of the module's tests a repair runs its own test, and nothing more until the end of the milestone. A page that a test reads is the usual case."""
    readers = ["tests/pages/test_links.py", "tests/pages/test_readme.py"]

    def prepare(self):
        super().prepare()
        self.write(self.dev, "README.md", "# Parts\n\n[Gone](gone.md)\n")
        self.write(self.dev, "docs/more.md", "More.\n")
        self.write(self.dev, "run.py", "import runpy, sys\nfor one in sys.argv[1:]:\n    runpy.run_path(one)\n")
        for name in self.readers:
            self.write(self.dev, name, "assert open('README.md').read().startswith('# Parts')\n")

    def by_hand(self, *tests, files=("src", "tests/one", "README.md", "docs"), passed=True):
        r = self.ok("check", self.root, item="M1", command=["python3", "run.py", *tests], files=["run.py", *files, *tests], kind="behavior")
        self.assertEqual((r["passed"], r.get("list")), (passed, None), r)

    def stale(self, action="signoff", **more):
        return self.do("gate", self.root, item="M1", **({"signoff": True, "approved": True} if action == "signoff" else {}), **more).get("error", "")

    def ready(self):
        """Gated by a command of the agent's own, and reviewed."""
        self.built()
        self.by_hand("tests/one/test_it.py")
        self.ok("gate", self.root, item="M1")
        self.ok("review", self.root, item="M1", outcome="passed", markdown="No defects.")

    def test_a_page_that_changed_after_the_gate_needs_only_the_tests_that_read_it(self):
        for by_hand in (True, False):
            with self.subTest(by_hand=by_hand):
                self.tearDown(), self.doCleanups(), self.setUp()
                self.ready()
                self.write(self.root, "README.md", "# Parts\n")
                self.assertEqual(self.stale(), "Checked files changed: README.md. Run check --id=M1 --file=tests/pages/test_links.py --file=tests/pages/test_readme.py, then gate --id=M1 --signoff again.")
                if by_hand:
                    self.by_hand(self.readers[0], files=["README.md"])
                else:
                    self.assertIn("--file=tests/pages/test_links.py --file=tests/pages/test_readme.py", self.do("check", self.root, item="M1")["error"])
                    said, ran = self.run_own(files=self.readers)
                    self.assertEqual((said["passed"], said["list"]["again"], ran), (True, 2, {*self.readers}))
                self.sign("M1")
                self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "passed", self.ok("status", self.root)["merge_check"])

    def test_what_changed_after_its_own_test_counts_no_more(self):
        self.ready()
        self.write(self.root, "README.md", "# Parts\n")
        self.by_hand(*self.readers, files=["README.md"])
        self.write(self.root, "README.md", "# Parts of it\n")
        self.assertIn("Checked files changed: README.md.", self.stale())
        self.write(self.root, "README.md", "Parts\n")
        self.assertIn("Checked files changed: README.md.", self.stale())
        with self.assertRaises(AssertionError):
            self.by_hand(*self.readers, files=["README.md"])  # a failed one says nothing for it
        self.assertIn("Checked files changed: README.md.", self.stale())

    def test_changed_code_needs_its_own_test_and_the_review_again(self):
        self.ready()
        self.write(self.root, "src/one/it.py", '"""Says one."""\nsaid = "one, repaired"\n')
        self.assertRegex(self.stale(), r"^Code that the review of M1 read changed: src/one/it\.py\. Run check --id=M1.*, then gate --id=M1, .*review --id=M1")
        self.by_hand("tests/one/test_it.py", files=["src/one"])
        said = self.stale()
        self.assertIn("read changed: src/one/it.py", said)
        self.assertNotIn("check --id", said)
        self.assertIn("src/one/it.py", self.ok("gate", self.root, item="M1")["review_again"])
        self.ok("review", self.root, item="M1", outcome="passed", markdown="No defects.")
        self.assertIn("quality check", self.stale())
        self.ok("hunt", self.root, item="M1", outcome="passed", markdown="No bugs.")
        self.sign("M1")
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "passed", self.ok("status", self.root)["merge_check"])

    def test_a_repair_before_the_gate_of_the_module(self):
        self.built()
        self.by_hand("tests/one/test_it.py")
        self.write(self.root, "README.md", "# Parts\n")
        self.assertEqual(self.stale("gate"), "Checked files changed: README.md. Run check --id=M1 --file=tests/pages/test_links.py --file=tests/pages/test_readme.py, then gate --id=M1 again.")
        self.by_hand(*self.readers, files=["README.md"])
        self.ok("gate", self.root, item="M1")

    def test_a_file_that_is_gone(self):
        self.ready()
        (self.root / "src/one/more.py").unlink(missing_ok=True)
        (self.root / "tests/pages/test_links.py").unlink()
        self.write(self.root, "README.md", "# Parts\n")
        self.by_hand(self.readers[1], files=["README.md"])
        self.sign("M1")

    def test_a_repair_after_the_signoff_before_the_merge(self):
        self.ready()
        self.sign("M1")
        self.write(self.root, "README.md", "# Parts\n")
        self.commit(self.root, "No dead link")
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "missing")
        self.assertIn("Run `work.py check --id=M1 --file=tests/pages/test_links.py --file=tests/pages/test_readme.py`", self.ok("resume", self.root)["next_action"])
        said, ran = self.run_own(files=self.readers)
        self.assertEqual((ran, said["merge_check"]["state"]), ({*self.readers}, "passed"))
        self.write(self.dev, "src/shared.py", "A = 1\nB = 2\nC = 4\n")
        self.commit(self.dev, "Another C")
        self.ok("merge", self.root)
        self.by_hand(self.readers[0], files=["src"])  # what came from dev needs the tests of the module
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "missing")

    def test_a_change_after_the_check_of_a_module_that_holds_a_repair(self):
        """`changed` was the tests of the module as a set, and in the next round of the loop a list: no command read the project any more."""
        self.root = self.branch("M1")
        self.build("M1")
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("### [ ] M2 ", "- [ ] M1.2 F Fix: says it twice\n  - [ ] M1.2.1 T Once | test: tests/one/test_once.py\n\n### [ ] M2 "), encoding="utf-8", newline="\n")
        self.write(self.root, "tests/one/test_once.py", "raise SystemExit(1)\n")
        self.ok("check", self.root, item="M1.2.1", command=["python3", "tests/one/test_once.py"], files=["src/one", "tests/one/test_once.py"], kind="behavior")
        self.write(self.root, "src/one/it.py", '"""Says one."""\nsaid = "one, once"\n')
        self.write(self.root, "tests/one/test_once.py", "assert 'once' in open('src/one/it.py').read()\n")
        for one in ("M1.2.1", "M1.2"):
            self.ok("check", self.root, item=one, command=["python3", "tests/one/test_once.py"], files=["src/one", "tests/one/test_once.py"], kind="behavior")
            self.ok("gate", self.root, item=one)
        self.commit(self.root, "M1.2: built")
        self.ok("hunt", self.root, item="M1", outcome="passed", markdown="No bugs.")
        self.ok("document", self.root, item="M1", outcome="skipped", markdown="Nothing to say.")
        self.by_hand("tests/one/test_it.py", "tests/one/test_once.py")
        self.ok("gate", self.root, item="M1")
        self.ok("review", self.root, item="M1", outcome="passed", markdown="No defects.")
        self.sign("M1")
        self.write(self.root, "src/one/it.py", '"""Says one."""\nsaid = "one, only once"\n')
        self.commit(self.root, "Only once")
        due = self.ok("status", self.root)["merge_check"]
        self.assertEqual((due["state"], due["changed"]), ("missing", ["src/one/it.py"]))
        self.by_hand("tests/one/test_it.py", "tests/one/test_once.py")
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "passed")


class Pipeline(Built):
    """The project has a pipeline with its tests. It is the whole suite, and runs once."""
    def prepare(self):
        super().prepare()
        self.write(self.dev, "suite.py", "import pathlib\nwith open(pathlib.Path(__file__).parent.parent / 'log', 'a') as log:\n    log.write('x')\nraise SystemExit('A = 0' in open('src/shared.py').read())\n")
        self.write(self.dev, "overlord/_config/pipeline.json", json.dumps({"steps": [
            {"name": "lint", "command": ["python3", "-c", "pass"], "when": "module"}, {"name": "unit", "command": ["python3", "suite.py"]}]}))

    def ran(self):
        log = self.base / "log"
        n = len(log.read_text()) if log.exists() else 0
        log.unlink(missing_ok=True)
        return n

    def test_at_the_end_of_a_milestone(self):
        self.signed()
        Table.end(self)
        self.assertEqual(self.ran(), 0)
        self.assertIn("Run it once on this code: check --id M3", self.do("tidy", self.dev, item="M3", outcome="passed", markdown="Nothing.")["error"])
        self.write(self.dev, "src/shared.py", "A = 0\n")
        said = self.ok("check", self.dev, item="M3")
        self.assertEqual((said["passed"], said["list"], said["command"], self.ran()), (False, {"pipeline": 2}, ["python3", "overlord/tooling/pipeline.py"], 1))
        self.assertIn("unit: failed", said["output"])
        self.assertIn("run `work.py check --id M3` again", said["next_action"])
        self.write(self.dev, "src/shared.py", "A = 100\n")
        self.assertTrue(self.ok("check", self.dev, item="M3")["passed"])
        self.assertEqual(self.ran(), 1)
        self.ok("hunt", self.dev, item="M3", outcome="passed", markdown="No bugs.")
        self.ok("tidy", self.dev, item="M3", outcome="passed", markdown="Another A.")
        self.commit(self.dev, "Tidied up")
        self.assertEqual((self.ran(), self.ok("status", self.dev)["merge_check"]["state"]), (0, "passed"))
        self.write(self.dev, "src/new.py", "D = 4\n")
        self.commit(self.dev, "One more thing")
        self.assertEqual(self.ok("status", self.dev)["merge_check"]["state"], "missing")

    def test_after_a_repair_the_steps_that_passed_do_not_run_again(self):
        self.write(self.dev, "overlord/_config/pipeline.json", json.dumps({"steps": [
            {"name": "unit", "command": ["python3", "suite.py"]}, {"name": "e2e", "command": ["python3", "-c", "raise SystemExit('A = 1' in open('src/shared.py').read())"]}]}))
        run = lambda again="M3": [step["result"] for step in pipeline.run(self.dev, again=again)["steps"]]  # noqa: E731
        self.assertEqual((run(), self.ran()), (["passed", "failed"], 1))
        self.write(self.dev, "src/shared.py", "A = 200\n")
        self.assertEqual((run(), self.ran()), (["unchanged", "passed"], 0))
        self.write(self.dev, "src/shared.py", "A = 3000\n")  # the next time all of it
        self.assertEqual((run(), self.ran()), (["passed", "passed"], 1))


class PipelineAtTheEnd(Pipeline):
    board = re.sub(r"(?s)## Milestone B.*?(?=## Backlog)", "", BOARD)
    for name in dir(Pipeline):
        if name.startswith("test"):
            locals()[name] = None
    del name

    def test_stage_4_runs_the_check_or_the_pipeline_and_not_both(self):
        self.signed()
        Table.end(self)
        self.assertEqual(self.ok("tidy", self.dev, item="M3", outcome="skipped", approved=True)["step"], "4.1")
        said = self.ok("check", self.dev)
        self.assertEqual((said["passed"], said["list"], self.ran()), (True, {"pipeline": 2}, 1))
        self.assertEqual(self.ok("checkpoint", self.dev, phase="testing", outcome="passed", markdown="All of it.", check_id=said["check_id"])["step"], "4.3")
        self.assertEqual(self.ran(), 0)


class SuiteAtTheEnd(Built):
    board = PipelineAtTheEnd.board

    @mock.patch.object(work, "_requires_checks", return_value=True)
    def test_code_that_changed_after_the_suite_does_not_pass_stage_4(self, _):
        self.signed()
        Table.end(self)
        self.ok("tidy", self.dev, item="M3", outcome="skipped", approved=True)
        said = self.ok("check", self.dev)
        self.assertEqual((said["passed"], said["list"]), (True, {"all": 7}))
        done = lambda check: self.do("checkpoint", self.dev, phase="testing", outcome="passed", markdown="All of it.", check_id=check["check_id"])  # noqa: E731
        self.write(self.dev, "src/shared.py", "A = 100\n")
        self.assertIn("src/shared.py", done(said).get("error", ""))
        self.assertIn("Name the test of the repair", self.do("check", self.dev)["error"])
        self.assertEqual(done(self.ok("check", self.dev, files=["tests/uses/test_0.py"]))["step"], "4.3")


class Unnamed(Built):
    """Two tests that a script runs by a name of its own: no output says which file failed."""
    board = BOARD.replace("  - [ ] M1.1.1 T Says it | test: tests/one/test_it.py\n", "  - [ ] M1.1.1 T Aa | test: tests/one/aa.rb\n  - [ ] M1.1.2 T Bb | test: tests/one/bb.rb\n")
    tasks = {"M1.1.1": "aa", "M1.1.2": "bb"}

    def setUp(self):
        super().setUp()
        self.root = self.branch("M1")
        self.write(self.root, "run.py", "import sys\nprint('ran', *sys.argv[1:])\nraise SystemExit(any(name in open('src/one/it.py').read() for name in sys.argv[1:]))\n")
        for name in ("aa", "bb"):
            self.write(self.root, f"tests/one/{name}.rb", f"# {name}\n")
        for text, passed in (("aa bb", False), ("fine", True)):
            self.write(self.root, "src/one/it.py", f'"""Says one."""\nsaid = "{text}"\n')
            for item, name in self.tasks.items():
                said = self.ok("check", self.root, item=item, command=["python3", "run.py", name], files=["run.py", "src/one", f"tests/one/{name}.rb"], kind="behavior")
                self.assertEqual(said["passed"], passed)
                if passed:
                    self.ok("gate", self.root, item=item)
        self.assertTrue(self.ok("check", self.root, item="M1.1")["passed"])
        self.ok("gate", self.root, item="M1.1")
        self.commit(self.root, "M1.1: built")
        for action in ("hunt", "document"):
            self.ok(action, self.root, item="M1", outcome="passed" if action == "hunt" else "skipped", markdown="Nothing.")

    def says(self, text, **more):
        self.write(self.root, "src/one/it.py", f'"""Says one."""\nsaid = "{text}"\n')
        said = self.ok("check", self.root, item="M1", **more)
        return said["passed"], sorted(re.findall(r"(?m)^ran (\w+)", said["output"]))

    def test_all_files_of_a_part_that_failed_run_again(self):
        self.assertEqual(self.says("aa bb"), (False, ["aa", "bb"]))
        self.assertEqual(self.says("bb", files=["tests/one/aa.rb"]), (False, ["aa", "bb"]))
        self.assertEqual(self.says("fine"), (True, ["bb"]))
        self.ok("gate", self.root, item="M1")

    def test_a_failure_that_names_no_file_is_followed_by_the_whole_list(self):
        self.assertEqual(self.says("aa bb"), (False, ["aa", "bb"]))
        log = self.root / "overlord/docs/checks/M1.md"
        text = re.sub(r', ?"failed_files": ?\[[^]]*\]', "", log.read_text(encoding="utf-8"))
        self.assertNotIn("failed_files", text)
        log.write_text(text, encoding="utf-8")
        self.assertEqual(self.says("bb", files=["tests/one/aa.rb"]), (False, ["aa", "bb"]))


class NoNames(Built):
    """A build tool that runs every test and is told none, as `mvn test`, `ctest` and `make test` are."""
    board = BOARD.replace("test: tests/one/test_it.py", "test: tests/one/FooTest.java")

    def test_a_test_that_the_hunt_adds_runs_with_it_too(self):
        self.root = self.branch("M1")
        self.write(self.root, "build.py", "import pathlib\nfound = sorted(pathlib.Path('tests/one').iterdir())\nprint('ran', *(one.name for one in found))\n"
                                          "raise SystemExit(any('red' in one.read_text() for one in found))\n")
        self.write(self.root, "src/one/It.java", "class It {}\n")
        build = {"command": ["python3", "build.py"], "kind": "behavior"}
        for text, items in (("// red\n", ["M1.1.1"]), ("// fine now\n", ["M1.1.1", "M1.1"])):
            self.write(self.root, "tests/one/FooTest.java", text)
            for item in items:
                self.assertEqual(self.ok("check", self.root, item=item, files=["build.py", "src/one", "tests/one/FooTest.java"], **build)["passed"], "red" not in text)
                if "red" not in text:
                    self.ok("gate", self.root, item=item)
        self.write(self.root, "tests/one/BarTest.java", "// what the hunt found\n")
        self.commit(self.root, "M1.1: built")
        for action in ("hunt", "document"):
            self.ok(action, self.root, item="M1", outcome="passed" if action == "hunt" else "skipped", markdown="Nothing.")
        said = self.ok("check", self.root, item="M1")
        self.assertEqual((said["passed"], said["list"], said["command"]), (True, {"own": 2, "direct": 0}, build["command"]))
        self.assertIn("ran BarTest.java FooTest.java", said["output"])
        self.ok("gate", self.root, item="M1")
        self.write(self.root, "tests/one/more_test.c", "// in a language that is new here\n")
        self.assertIn("Nothing shows how to run tests/one/more_test.c. Run it once with --command and --file", self.do("check", self.root, item="M1", files=["tests/one/more_test.c"])["error"])
        self.assertTrue(self.ok("check", self.root, item="M1", files=["build.py", "tests/one/more_test.c"], **build)["passed"])
        self.assertTrue(self.ok("check", self.root, item="M1", files=["tests/one/more_test.c"])["passed"])
        self.ok("gate", self.root, item="M1")


class Crates(Built):
    board = BOARD.replace("### [ ] M4 Four | depends: M1\n", "### [ ] M4 Four | depends: M1\n- [ ] M4.1 F Sums\n  - [ ] M4.1.1 T Adds | test: tests/sums.rs\n")

    @unittest.skipIf(os.name == "nt", "the stand-in for cargo is a script")
    def test_a_workspace_that_failed_runs_again_as_a_whole(self):
        """The test that failed may lie in the code itself, where no test file names it."""
        for name in ("Cargo.toml", "tests/sums.rs"):
            self.write(self.dev, name, "")
        self.write(self.base, "bin/cargo", "#!/bin/sh\necho \"ran $*\"\n! grep -q 'A = 0' src/shared.py\n")
        (self.base / "bin/cargo").chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{self.base / 'bin'}{os.pathsep}{os.environ['PATH']}"}):
            self.signed()
            Table.end(self)
            self.write(self.dev, "src/shared.py", "A = 0\n")
            for text, passed in (("A = 0\n", False), ("A = 0\nB = 2\n", False), ("A = 100\n", True)):
                self.write(self.dev, "src/shared.py", text)
                said = self.ok("check", self.dev, item="M3")
                self.assertEqual((said["passed"], "ran test --workspace" in said["output"]), (passed, True), said["output"])
            self.assertIn("tests/sums.rs", work._checks(self.dev / "overlord/tooling/info.md")[-1]["files"])


class Included(Built):
    """A file among the tests that another one takes in as text is a helper, though nothing imports it."""

    def test_a_helper_is_not_run_by_itself_and_is_named(self):
        self.write(self.dev, "Cargo.toml", "[package]\nname = \"x\"\n")
        self.commit(self.dev, "Crate")
        self.built()
        self.write(self.root, "tests/common/guest.js", "throw new Error('only inside the guest')\n")
        self.write(self.root, "tests/common/guest.rs", 'pub const GUEST: &str = include_str!("guest.js");\n')
        self.write(self.root, "tests/common/other.js", "console.log('a real one')\n")
        self.write(self.root, "overlord/_config/affected.json", json.dumps({"runners": {".js": ["python3", "-c", "import sys; sys.exit('guest' in str(sys.argv))"]}}))
        self.commit(self.root, "Guest")
        said, ran = self.run_own()
        self.assertTrue(said["passed"], said["output"])
        self.assertEqual(said["list"]["left_out"], {"tests/common/guest.js": "tests/common/guest.rs includes it as text, so it is no test of its own"})
        self.assertIn("tests/common/other.js", ran)
        self.assertNotIn("tests/common/guest.js", ran)

    def test_what_counts_as_included(self):
        for name, text in (("Cargo.toml", ""), ("tests/a.js", ""), ("tests/b.js", ""), ("tests/c.js", ""), ("tests/d.js", ""), ("tests/test_e.js", ""), ("tests/data/f.js", ""), ("sub/tests/g.js", ""),
                           ("tests/one.rs", 'include_bytes!(\n    "a.js"\n);\nconst B: &str = include_str!(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/b.js"));\n// include_str!("c.js")\nlet d = "d.js";\ninclude_str!("test_e.js");\n'),
                           ("tests/two_test.go", "package x\n\n//go:embed data/f.js *.js data\nvar f embed.FS\n")):
            self.write(self.dev, name, text)
        helpers = {}
        every = affected.of_module(self.dev, "x", ["tests/a.js"], helpers=helpers)[2]
        self.assertEqual(helpers, {"tests/a.js": "tests/one.rs", "tests/b.js": "tests/one.rs", "tests/data/f.js": "tests/two_test.go"})
        self.assertTrue({"tests/test_e.js"} <= every and not every & {*helpers}, every)


    def test_a_file_with_tests_of_its_own_stays_a_test(self):
        real = {"api.rs": "#[test]\nfn fails() { panic!() }\n", "wait.rs": "#[tokio::test(flavor = \"current_thread\")]\nasync fn waits() {}\n", "api.py": "class A:\n    def test_it(self):\n        pass\n",
                "api.js": "test('it', () => {})\n", "more.js": "describe.each([1])('it', () => {})\n", "api.java": "  @Test\n  void it() {}\n"}
        self.write(self.dev, "Cargo.toml", "")
        for name, text in real.items():
            self.write(self.dev, f"tests/{name}", text)
        self.write(self.dev, "tests/plain.js", "1\n")
        self.write(self.dev, "tests/docs.rs", "".join(f'include_str!("{name}");\n' for name in [*real, "plain.js"]))
        helpers = {}
        every = affected.of_module(self.dev, "x", ["tests/api.rs"], {".rs"}, helpers)[2]
        self.assertEqual(helpers, {"tests/plain.js": "tests/docs.rs"})
        self.assertTrue({f"tests/{name}" for name in real if name.endswith((".js", ".java"))} <= every, every)

    def test_a_failing_test_that_another_one_includes_still_fails_the_module(self):
        self.built()
        self.write(self.root, "tests/one/docs.rs", 'include_str!("api.js");\n')
        self.write(self.root, "tests/one/api.js", "test('it', () => { throw 1 })\n")
        self.write(self.root, "overlord/_config/affected.json", json.dumps({"runners": {".js": ["python3", "-c", "raise SystemExit(1)"]}}))
        self.commit(self.root, "Docs")
        self.assertFalse(self.run_own()[0]["passed"])


class Clock(Built):
    """The time of a computer can be wrong, and results come from several computers."""
    def later(self, seconds):
        real = time.time
        return mock.patch.object(work.time, "time", lambda: real() + seconds)

    def test_a_result_from_the_future_stops_no_later_one(self):
        self.signed()
        log = self.root / "overlord/docs/checks/M1.md"
        begun, at, rest = log.read_text(encoding="utf-8").rpartition('"at":')
        log.write_text(begun + at + re.sub(r"^[\d.]+", str(time.time() + 90 * 86400), rest), encoding="utf-8")
        self.commit(self.root, "A result of a computer whose clock is wrong")
        Table.end(self)
        self.assertTrue(self.run_own("M3", self.dev)[0]["passed"])
        self.assertEqual(work._checks(self.dev / "overlord/tooling/info.md")[-1]["item"], "M3")
        self.assertIn("Nothing changed since", str(self.do("check", self.dev, item="M3")))  # it is known as the last one
        self.ok("hunt", self.dev, item="M3", outcome="passed", markdown="No bugs.")
        self.ok("tidy", self.dev, item="M3", outcome="passed", markdown="Nothing is worth it.")

    def test_after_the_clock_was_set_back_a_new_failure_counts_over_an_older_pass(self):
        self.built()
        with self.later(3600):
            self.run_own()
        log = self.root / "overlord/docs/checks/M1.md"
        log.rename(log.with_name("M2.md"))  # the older one belongs to another module
        self.write(self.root, "tests/one/test_it.py", "raise SystemExit(1)\n")
        self.assertFalse(self.ok("check", self.root, item="M1", command=["python3", "tests/one/test_it.py"], files=["src/one", "tests/one"], kind="behavior")["passed"])
        self.assertFalse(work._checks(self.root / "overlord/tooling/info.md")[-1]["passed"])


class PassedOver(Built):
    def test_a_test_whose_runner_does_not_take_it_is_asked_for_once(self):
        self.built()
        self.write(self.root, "runner.py", "import sys\nif sys.argv[1] != 'flows':\n    sys.exit('No test files found, exiting with code 1')\n")
        self.write(self.root, "overlord/_config/affected.json", json.dumps({"runners": {".ts": ["python3", "runner.py"]}}))
        self.write(self.root, "e2e/pay.spec.ts", "")
        said, _ = self.run_own()
        self.assertFalse(said["passed"])
        self.assertIn("No test ran in e2e/pay.spec.ts: its runner does not take it. Run it once with the right --command and --file", said["next_action"])
        self.assertTrue(self.ok("check", self.root, item="M1", command=["python3", "runner.py", "flows", "e2e/pay.spec.ts"], files=["runner.py", "e2e"], kind="behavior")["passed"])
        self.assertTrue(self.run_own()[0]["passed"])
        self.ok("gate", self.root, item="M1")


class Reports(Built):
    board = BOARD.replace("  - [ ] M1.1.1 T Says it | test: tests/one/test_it.py\n", "  - [ ] M1.1.1 T Which one | report: docs/one.md\n")

    def test_a_module_that_only_decides_has_no_test_files(self):
        root = self.branch("M1")
        self.write(root, "compare.py", "print('one')\n")
        self.write(root, "docs/one.md", "# Which one\n\nThe first.\n")
        for item in ("M1", "M1.1", "M1.1.1"):
            with self.subTest(item=item):
                self.assertEqual(self.do("check", root, item=item)["error"], f"{item} has no test files, only a decision. Run its comparison: check --id {item} --command python3 --command SCRIPT --file SCRIPT --file docs/one.md.")
        self.assertTrue(self.ok("check", root, item="M1", command=["python3", "compare.py"], files=["compare.py", "docs/one.md"], kind="behavior")["passed"])


class Many(Built):
    """More tests than twenty use the changed file: it is base code, and they wait for the end of the milestone."""
    users = 21

    def test_more_than_twenty_wait_for_the_end_of_the_milestone(self):
        self.built()
        said, ran = self.run_own()
        self.assertEqual((said["list"], ran), ({"own": 1, "direct": 0, "left": 21}, {"tests/one/test_it.py"}))
        self.git(self.root, "rm", "-q", "tests/uses/test_20.py")
        self.commit(self.root, "One less")
        self.assertEqual(len(affected.of_module(self.root, "x", ["src/shared.py"])[1]), 20)


class Comments(unittest.TestCase):
    """What a change of comments alone is, in each language. In doubt it is more."""

    def same(self, name, old, new):
        both = [project_files.same_code(name, *two) for two in ((old, new), (new, old))]
        self.assertEqual(both[0], both[1])
        return both[0]

    def test_python(self):
        old = 'def f(a):\n    """Says a."""\n    return "# a"\n'
        for new in (old.replace("def", "# Says a.\n\ndef"), old.replace('"# a"', '"# a"  # as it is'), old + "\n\n# @spec FR-1, NFR-2\n", "# @spec FR-1: says a\n" + old):
            self.assertTrue(self.same("a.py", old, new), new)
        for new in (old.replace("Says a", "Says b"), old.replace("# a", "# b"), old + "f(1)\n", old + "f(\n", old + "# type: ignore\n", old + "# fmt: off\n",
                    old.replace("(a):", "(a):  # noqa"), old.replace("def", "#!/bin/python\ndef"), old.replace("def", "# -*- coding: latin-1 -*-\ndef")):
            self.assertFalse(self.same("a.py", old, new), new)
        self.assertFalse(self.same("a.py", "a = 1  # noqa\nb = 2\n", "a = 1\nb = 2  # noqa\n"))
        for name in ("tests/fixtures/a.py", "app/templates/a.py", "tests/expected/a.py"):
            self.assertFalse(self.same(name, old, old + "# More.\n"), name)
        script = "# /// script\n# dependencies = [\n#   \"rich\",\n# ]\n# ///\n" + old
        self.assertFalse(self.same("a.py", script, script.replace("#   \"rich\",\n", "")))

    def test_languages_with_two_slashes(self):
        old = 'import x from "x"\n\nexport function f() {\n  return x("//")\n}\n'
        for name in ("a.ts", "a.js", "a.rs", "a.go", "a.swift"):
            self.assertTrue(self.same(name, old, old.replace("export", "// @spec FR-1\n// It calls x.\nexport")), name)
            for new in (old.replace('("//")', '("// a")'), old.replace("return", "// @ts-ignore\n  return"), old.replace("return", "// eslint-disable-next-line\n  return"),
                        old.replace("return", "//go:noinline\n  return"), old.replace("return", "/// A doc test\n  return"), old.replace('("//")', '("//") // so')):
                self.assertFalse(self.same(name, old, new), new)
        said = "\n// one more line\n"
        for name, opens in (("a.ts", "const a = `"), ("a.ts", 'const b = /"/; const a = `x " '), ("a.jsx", "const a = <p>"), ("a.rs", 'let a = "'), ("a.go", "a := `"),
                            ("a.kt", 'val a = """'), ("a.cs", 'var a = @"'), ("a.c", "#define A \\"), ("a.ts", "/* one `*/")):
            self.assertFalse(self.same(name, f"{opens}\n", f"{opens}{said}"), opens)
            self.assertTrue(self.same(name, f"f()\n{opens}\n", f"{said}f()\n{opens}\n"), opens)
        self.assertFalse(self.same("a_test.go", "func ExampleA() {\n// Output:\n// one\n}\n", "func ExampleA() {\n// Output:\n// two\n}\n"))
        self.assertFalse(self.same("a.go", '// int a = 1;\nimport "C"\n', '// int a = 2;\nimport "C"\n'))

    def test_every_other_file(self):
        for name, new in (("a.css", "/* b */\n"), ("a.html", "<!-- b -->\n"), ("a.sh", "# b\n"), ("a.sql", "-- b\n"), ("a.json", "\n"), ("Makefile", "# b\n")):
            self.assertFalse(self.same(name, "", new), name)


class Lists(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, name, text=""):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, encoding="utf-8")

    def test_a_language_whose_imports_nobody_reads_has_only_its_own(self):
        self.write("lib/cart.rb", "class Cart; end\n")
        for name in ("cart", "shop"):
            self.write(f"spec/{name}_spec.rb", "require_relative '../lib/cart'\n")
        own, direct, every = affected.of_module(self.root, "x", ["lib/cart.rb", "spec/cart_spec.rb"], {".rb"})
        self.assertEqual((own, direct, sorted(every)), (["spec/cart_spec.rb"], [], ["spec/cart_spec.rb", "spec/shop_spec.rb"]))

    def test_a_page_of_the_docs_and_a_data_file_count_only_where_the_project_says_so(self):
        self.write("src/shop.py", "A = 1\n")
        for name in ("docs/shop.md", "data/prices.json"):
            self.write(name, "1\n")
        self.write("tests/test_docs.py", 'from pathlib import Path\nPath("docs/shop.md").read_text()\nPath("data/prices.json").read_text()\n')
        self.write("tests/test_tool.py", 'import subprocess\nsubprocess.run(["python3", "src/shop.py"])\n')
        changed = ["src/shop.py", "docs/shop.md", "data/prices.json"]
        self.assertEqual(affected.of_module(self.root, "x", changed)[1], ["tests/test_tool.py"])
        self.write("overlord/_config/affected.json", '{"inputs": {"data/**": ["tests/test_docs.py"]}}')
        self.assertEqual(affected.of_module(self.root, "x", changed)[1], ["tests/test_docs.py", "tests/test_tool.py"])

    def ways(self, tests, runs=(), whole=None, every=()):
        for name in (*tests, *every):
            self.write(name)
        return [(cwd, " ".join(command)) for cwd, command, *_ in batch.ways(self.root, tests, {*tests, *every}, list(runs), whole or {})]

    def test_a_test_runs_as_it_ran_before_and_a_new_one_like_its_neighbours(self):
        self.write("web/run.sh")
        runs = [("web", ["bash", "run.sh", "a.spec.ts", "b.spec.ts"]), (".", ["python3", "-m", "unittest", "tests.test_x"]), (".", ["pytest", "-k", "one", "tests/test_x.py"])]
        self.assertEqual(self.ways(["web/a.spec.ts", "web/c.spec.ts", "tests/test_x.py", "tests/test_y.py"], runs, every=["web/b.spec.ts"]),
                         [("web", "bash run.sh a.spec.ts c.spec.ts"), (".", "python3 -m unittest tests/test_x.py tests/test_y.py")])

    def test_a_test_that_never_ran_runs_as_its_ending_says(self):
        self.write("package.json", '{"devDependencies": {"vitest": "1"}}')
        self.assertEqual(self.ways(["tests/test_a.py", "web/a.test.ts"]), [(".", "pytest tests/test_a.py"), (".", "npx vitest run web/a.test.ts")])

    def test_a_test_of_the_browser_runs_in_playwright(self):
        self.write("package.json", '{"devDependencies": {"vitest": "1", "@playwright/test": "1"}}')
        self.write("web/playwright.config.ts", "export default { testDir: './flows' }\n")
        tests = ["web/a.test.ts", "web/flows/buy.spec.ts", "e2e/pay.spec.ts"]
        found = [(".", "npx vitest run web/a.test.ts"), ("web", "npx playwright test flows/buy.spec.ts"), (".", "npx playwright test e2e/pay.spec.ts")]
        for runs in ([], [(".", ["npx", "vitest", "run", "web/a.test.ts", "web/b.test.ts"])], [("web", ["npx", "playwright", "test", "flows/other.spec.ts"])]):
            with self.subTest(runs=runs):
                for name in tests:
                    self.write(name)
                self.write("e2e/pay.spec.ts", "import { test } from '@playwright/test';\n")
                every = {*tests, "web/b.test.ts", "web/flows/other.spec.ts"}
                self.write("web/b.test.ts")
                self.write("web/flows/other.spec.ts")
                self.assertEqual(sorted((cwd, " ".join(command)) for cwd, command, *_ in batch.ways(self.root, tests, every, runs, {})), sorted(found))

    def test_a_way_that_worked_goes_before_one_that_failed(self):
        self.write("package.json", '{"devDependencies": {"vitest": "1"}}')
        worked, failed = (".", ["bash", "flows.sh", "e2e/x.cy.ts"]), (".", ["npx", "vitest", "run", "a.test.ts", "e2e/x.cy.ts"])
        self.write("flows.sh")
        self.write("a.test.ts")
        self.write("e2e/x.cy.ts")
        tests = ["a.test.ts", "e2e/x.cy.ts"]
        found = batch.ways(self.root, tests, {*tests}, [worked], {}, [failed])
        self.assertEqual(sorted(" ".join(command) for _, command, *_ in found), ["bash flows.sh e2e/x.cy.ts", "npx vitest run a.test.ts"])

    def test_go_and_rust_run_by_folder_and_crate(self):
        self.write("crates/a/Cargo.toml")
        self.assertEqual(self.ways(["pay/pay_test.go", "pay/tax_test.go", "crates/a/tests/sums.rs"]),
                         [(".", "go test ./pay"), (".", "cargo test --manifest-path crates/a/Cargo.toml --test sums")])

    def test_what_nobody_knows_is_asked_for_once(self):
        with self.assertRaisesRegex(ValueError, "Nothing shows how to run spec/a_spec.rb. Run it once with --command and --file"):
            self.ways(["spec/a_spec.rb"])
        self.assertEqual(self.ways(["spec/a_spec.rb"], whole={"spec/a_spec.rb": (".", ["rake", "a"])}), [(".", "rake a")])

    def test_a_command_that_names_no_file_runs_the_new_ones_of_its_kind(self):
        old, new = "src/FooTest.java", "src/BarTest.java"
        self.assertEqual(self.ways([old, new], whole={old: (".", ["mvn", "test"])}), [(".", "mvn test")])
        for command in (["mvn", "test", "-Dtest=FooTest"], ["java", old], ["build", "--grep", "one"]):  # these run that one alone
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, f"Nothing shows how to run {new}."):
                self.ways([new], whole={old: (".", command)}, every=[old])


class OnlyItsOwn(test_v04.V04):
    """While a module is planned and built only its own tests run. What it breaks elsewhere is found once, at its end."""
    tasks = "  - [ ] M1.1.1 T Adds | test: tests/test_new.py\n  - [ ] M1.1.2 T Counts | test: tests/test_grown.py\n"
    HEAD = [sys.executable, "-m", "unittest"]

    def setUp(self):
        super().setUp()
        for name in ("old", "older", "grown"):
            self.write(f"tests/test_{name}.py", "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_it(self):\n        pass\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "Before")
        self.write("tests/test_new.py", "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_it(self):\n        self.fail('no code')\n")

    def check_of(self, *names, item="M1.1.1"):
        return work.work("check", path=self.info, command=[*self.HEAD, *names], files=[n for n in names if n.endswith(".py")], kind="behavior", item=item)

    def aside(self, *command, where=None):
        tool = self.root / "overlord/tooling/batch.py"
        shutil.copytree(Path(work.__file__).parent, tool.parent, dirs_exist_ok=True, ignore=shutil.ignore_patterns("info.md", "graph.md", "__pycache__"))
        return subprocess.run([sys.executable, "-B", str(tool), "--aside", *command], cwd=where or self.root, capture_output=True, text=True)

    def test_the_check_of_a_task_runs_no_test_that_was_there_before_the_module(self):
        self.assertRegex(self.check_of("tests/test_new.py", "tests/test_old.py")["error"], r"^tests/test_old.py is no test of M1\. .* once, at the end of the module")
        self.assertFalse(self.check_of("tests/test_new.py")["passed"])
        self.assertTrue(self.check_of("tests/test_grown.py", item="M1.1.2")["passed"])  # there before, and the test of a task
        self.write("tests/test_older.py", (self.root / "tests/test_older.py").read_text(encoding="utf-8") + "\n# the module changes what this one expects\n")
        self.assertIn("passed", self.check_of("tests/test_new.py", "tests/test_older.py"))

    def test_a_trial_version_runs_against_the_new_tests_alone(self):
        trial = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, trial, ignore_errors=True)
        shutil.copytree(self.root / "tests", trial / "try" / "tests")
        for where in (self.root, trial / "try"):
            said = self.aside(*self.HEAD, "tests/test_new.py", where=where)
            self.assertIn("no code", said.stdout, said.stderr)
            for words in (["tests/test_new.py", "tests/test_old.py"], ["tests.test_old"], [str(Path(where) / "tests/test_old.py")], ["discover", "-s", "tests"], ["discover"]):
                said = self.aside(*self.HEAD, *words, where=where)
                self.assertEqual((said.returncode, said.stdout), (1, ""), words)
                self.assertIn("no test of M1" if words != ["discover"] else "names no test", said.stderr, words)
        self.assertEqual(self.aside(sys.executable, "-c", "print('any other program')").stdout.strip(), "any other program")

    def beside(self, *command):
        rm = work._roadmap(self.info)[1]
        return work._neighbours(self.root, rm, "M1", work._checks(self.info), list(command), self.root)

    def test_the_value_of_an_option_is_no_test(self):
        for name in ("e2e/old.spec.ts", "e2e/playwright.config.ts", "web/old.test.ts", "tests/test_far.py"):
            self.write(name, "")
        self.git("add", "-A")
        self.git("commit", "-qm", "More tests from before")
        self.write("e2e/new.spec.ts", "")
        npx, new, pytest = ("npx", "playwright", "test"), "e2e/new.spec.ts", ("python3", "-m", "pytest", "tests/test_new.py")
        for command in ((*npx, new, "--config", "e2e/playwright.config.ts"), (*npx, new, "-c", "e2e"), (*npx, new, "--project", "web"), (*npx, new, "--project", "e2e", "web"), (*npx, "--headed", new),
                        *((*pytest, option, "web") for option in ("-k", "-m", "--ignore", "-n", "--of-a-plugin")), ("python3", "-m", "pytest", "--of-a-plugin", "tests/test_new.py"),
                        ("npx", "vitest", "run", new, "--root", "web"), ("npx", "jest", new, "-t", "web"), ("npx", "jest", new, "--testPathIgnorePatterns", "web", "e2e"),
                        ("node", "--test", new, "--test-reporter", "tests"), (*self.HEAD, "discover", "-s", "fresh", "-p", "tests", "-t", "web")):
            self.assertEqual(self.beside(*command), [], command)
        for command, found in (((*npx, new, "e2e/old.spec.ts", "--config", "e2e/playwright.config.ts"), ["e2e/old.spec.ts"]), ((*pytest, "-k", "web", "tests/test_old.py"), ["tests/test_old.py"]),
                               ((*pytest, "-q", "tests/test_old.py"), ["tests/test_old.py"]), (("node", "--test", "web"), ["web"]), ((*self.HEAD, "discover", "-s", "tests"), ["tests"]),
                               ((*self.HEAD, "discover", "--start-directory=tests"), ["tests"]), ((*npx, "--project", "web"), None), (("python3", "-m", "pytest", "-k", "web"), None)):
            self.assertEqual(self.beside(*command), found, command)

    def test_a_refusal_names_the_way_out(self):
        said = self.check_of("tests/test_new.py", "tests/test_old.py")["error"]
        for way in ("Leave it out", "`test:` of a task", "--option=value"):
            self.assertIn(way, said)
        self.assertIn("tests/test_new.py, tests/test_grown.py", self.aside(*self.HEAD).stderr)

    def stays_its_own(self):
        self.assertFalse(self.check_of("tests/test_new.py")["passed"])
        self.write("tests/test_extra.py", "")
        self.write("tests/test_older.py", (self.root / "tests/test_older.py").read_text(encoding="utf-8") + "# changed\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "feat: add numbers (M1.1.1)")
        for name in ("extra", "older"):
            self.assertEqual(self.beside(*self.HEAD, f"tests/test_{name}.py"), [], name)
        self.assertEqual(self.beside(*self.HEAD, "tests/test_old.py"), ["tests/test_old.py"])

    def test_what_a_module_wrote_stays_its_own_whatever_its_commits_are_called(self):
        self.git("branch", "dev")
        self.git("switch", "-q", "-c", "m1-numbers")
        self.stays_its_own()
        begun = work._git(self.root, "rev-parse", "dev")[:12]
        self.assertIn(f"git diff {begun} ", work._review("", self.info, "M1", None, "", False, hunting=True)[2]["reviewer"].get("changes", ""))

    def test_what_a_module_without_a_branch_wrote_stays_its_own_too(self):
        self.stays_its_own()

    def test_the_brief_names_the_tests_of_the_step(self):
        brief = lambda step, action: work._brief(self.info, {"step": step, "status": "Active", "next_action": action})  # noqa: E731
        planned = brief("3.3", "Add tasks with test paths for feature M1.1.")
        self.assertIn("**Tests now**: none.", planned)
        self.assertIn("only the new tests of that part", planned)
        self.assertIn("**Tests now**: only the new ones, `tests/test_new.py`, `tests/test_grown.py`", brief("3.4", "Write a failing test for M1.1.1"))
        self.assertIn("**Tests now**: only `tests/test_new.py`.", brief("3.4", "Write least code to make M1.1.1 pass"))
        self.assertIn("only the new ones", work.work("affected", path=self.info, files=["main.py"])["tests_now"])  # whoever asks what a change can break
        (self.docs / "roadmap.md").write_text(self.roadmap().replace("| depends: none", "| depends: none | path: light", 1), encoding="utf-8")
        self.assertIn("No trial version: M1 is on the light path.", brief("3.3", "Add tasks with test paths for feature M1.1."))


if __name__ == "__main__":
    unittest.main()
