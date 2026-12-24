"""One check records the failing tests of many tasks: each test file runs by itself, so its own exit says whether it failed."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch  # noqa: E402
import renumber  # noqa: E402
import roadmap  # noqa: E402
import work  # noqa: E402
from test_v04 import V04  # noqa: E402

UNITTEST = ["python3", "-m", "unittest"]


def test(name, body="import shop\n        self.assertEqual(shop.price(), 3)"):
    return f"import unittest\n\n\nclass {name}(unittest.TestCase):\n    def test_{name.lower()}(self):\n        {body}\n"


class Module(V04):
    tasks = ("  - [ ] M1.1.1 T Adds | test: tests/test_a.py\n  - [ ] M1.1.2 T Takes away | test: tests/test_b.py\n"
             "- [ ] M1.2 F Shows\n  - [ ] M1.2.1 T Shows the sum | test: tests/test_c.py\n")

    def setUp(self):
        super().setUp()
        for one in "abc":
            self.write(f"tests/test_{one}.py", test(one.upper()))

    def together(self, *names, item="M1", command=UNITTEST, **more):
        files = [f"tests/test_{one}.py" for one in names]
        return work.work("check", path=self.info, command=[*command, *files], files=["tests", "main.py"], kind="behavior", item=item, **more)

    def board(self, **tests):
        text = self.roadmap()
        for name, place in tests.items():
            text = text.replace(f"test: tests/{name}.py", f"test: {place}")
        (self.docs / "roadmap.md").write_text(text, encoding="utf-8")

    def red(self, task):
        test_of = work._roadmap(self.info)[1].items[task].fields["test"]
        return [c["id"] for c in work._checks(self.info) if roadmap.is_red(c, task, test_of)]


class Together(Module):
    def test_one_check_records_the_failure_of_each_task(self):
        said = self.together(*"abc")
        self.assertEqual((said["passed"], list(said["recorded"]), said.get("not_recorded")), (False, ["M1.1.1", "M1.1.2", "M1.2.1"], None))
        self.assertEqual(said["recorded"]["M1.1.1"], "ModuleNotFoundError: No module named 'shop'")
        self.assertEqual([self.red(t) for t in said["recorded"]], [[said["check_id"]]] * 3)
        self.assertIn("least code to make M1.1.1 pass", said["next_action"])
        self.write("shop.py", "def price(): return 3\n")
        for task, one in (("M1.1.1", "a"), ("M1.1.2", "b")):
            self.assertTrue(self.together(one, item=task)["passed"])
            self.assertNotIn("error", self.gate(task))
        self.assertEqual(work.work("gate", path=self.info, verify=True)["problems"], [])

    def test_without_a_command_it_takes_all_tests_of_the_module(self):
        self.write("overlord/_config/affected.json", '{"runners": {".py": ["python3", "-m", "unittest"]}}')
        said = work.work("check", path=self.info, item="M1")
        self.assertEqual((said["passed"], list(said["recorded"]), said.get("not_recorded")), (False, ["M1.1.1", "M1.1.2", "M1.2.1"], None))
        self.assertEqual([len(self.red(t)) for t in said["recorded"]], [1, 1, 1])

    def test_after_a_mistake_in_one_test_only_that_one_runs_again(self):
        self.write("overlord/_config/affected.json", '{"runners": {".py": ["python3", "-m", "unittest"]}}')
        work.work("check", path=self.info, item="M1")
        self.write("tests/test_b.py", test("B", "import shop\n        self.assertEqual(shop.price(), 4)"))
        said = work.work("check", path=self.info, item="M1")
        self.assertEqual((list(said["recorded"]), said["list"]["own"], [len(self.red(t)) for t in ("M1.1.1", "M1.1.2", "M1.2.1")]), (["M1.1.2"], 1, [1, 2, 1]))

    def test_a_test_that_passes_already_or_did_not_run_counts_for_nothing(self):
        self.write("tests/test_a.py", test("A", "pass"))
        self.write("tests/test_b.py", "import unittest\n")
        said = self.together(*"abc")
        self.assertEqual(list(said["recorded"]), ["M1.2.1"])
        self.assertIn("tests/test_a.py passes already", said["not_recorded"]["M1.1.1"])
        self.assertIn("tests/test_b.py", said["not_recorded"]["M1.1.2"])
        self.assertEqual((self.red("M1.1.1"), self.red("M1.1.2")), ([], []))
        self.assertIn("Write a failing test for M1.1.1", said["next_action"])
        said = self.together("a", item="M1.1")
        self.assertEqual((said["passed"], list(said["not_recorded"])), (True, ["M1.1.1", "M1.1.2"]))

    def test_a_task_that_the_command_leaves_out_is_named(self):
        said = self.together(*"ab")
        self.assertEqual((list(said["recorded"]), list(said["not_recorded"])), (["M1.1.1", "M1.1.2"], ["M1.2.1"]))
        self.assertIn("not in the command", said["not_recorded"]["M1.2.1"])
        self.assertEqual(list(self.together(*"ab", item="M1.1").get("recorded", ())), [])  # both are recorded
        self.assertEqual(list(self.together(*"c", item="M1.2")["recorded"]), ["M1.2.1"])

    def test_the_check_covers_the_tests_that_it_names(self):
        said = work.work("check", path=self.info, command=[*UNITTEST, "tests/test_a.py", "tests/test_b.py"], files=["tests/test_a.py", "main.py"], kind="behavior", item="M1.1")
        self.assertEqual((list(said["recorded"]), self.red("M1.1.2")), (["M1.1.1", "M1.1.2"], [said["check_id"]]))
        self.assertNotIn("M1.1.2 at", said["next_action"])

    def test_a_file_that_ends_before_its_tests_counts_for_nothing(self):  # as where the runner is missing
        self.write("tests/test_a.py", "import os\nos.write(1, b'cannot start\\n')\nos._exit(1)\n")
        said = self.together(*"ab")
        self.assertEqual((list(said["recorded"]), said["not_recorded"]["M1.1.1"]), (["M1.1.2"], "tests/test_a.py ran no test: cannot start"))

    @unittest.skipIf(os.name == "nt", "a stand-in for npx that Windows does not start")
    def test_a_browser_run_that_has_to_fail_ends_at_the_first_failure_of_each_file(self):
        self.write("npx", "#!/bin/sh\n[ \"$1\" = playwright ] || exit 0\necho \"$@\" >> ran\necho 'Error: no page\n\n  1 failed\n  45 did not run'\nexit 1\n")
        (self.root / "npx").chmod(0o755)
        for one in "ab":
            self.write(f"e2e/{one}.spec.ts", "")
        self.board(test_a="e2e/a.spec.ts", test_b="e2e/b.spec.ts")
        ran = lambda: ((self.root / "ran").read_text().splitlines(), (self.root / "ran").unlink())[0]  # noqa: E731
        check = lambda item, *files: work.work("check", path=self.info, command=["npx", "playwright", "test", *files], files=[*files, "main.py"], kind="behavior", item=item)  # noqa: E731
        with mock.patch.dict("os.environ", {"PATH": f"{self.root}{os.pathsep}{os.environ['PATH']}"}):
            said = check("M1", "e2e/a.spec.ts", "e2e/b.spec.ts")
            self.assertEqual(said["recorded"], dict.fromkeys(("M1.1.1", "M1.1.2"), "Error: no page The run ended there: 45 more tests of the file did not run."))
            self.assertEqual(ran(), [f"playwright test --max-failures=1 e2e/{one}.spec.ts" for one in "ab"])
            self.write("e2e/b.spec.ts", "// a mistake\n")
            self.assertIn("45 more tests of the file did not run.", check("M1.1.2", "e2e/b.spec.ts")["next_action"])
            self.assertEqual(ran(), ["playwright test e2e/b.spec.ts --max-failures=1"])
            check("M1.1.2", "e2e/b.spec.ts")
            self.assertEqual(ran(), ["playwright test e2e/b.spec.ts"])  # from now on all that fails is of use

    def test_every_other_runner_goes_on_to_the_end(self):
        for head in ("pytest", "python3 -m unittest", "npx vitest run", "npx jest", "node --test", "npx playwright", "npx playwright test --max-failures=2", "cargo test"):
            self.assertEqual(batch.to_first([*head.split(), "a.spec.ts"]), [*head.split(), "a.spec.ts"])

    @mock.patch.object(roadmap, "LOCK_TESTS", True)
    def test_a_test_must_not_change_after_it_failed(self):
        self.together(*"abc")
        self.write("tests/test_a.py", test("A", "pass"))
        self.assertTrue(self.together("a", item="M1.1.1")["passed"])
        self.assertIn("changed since it last failed", self.gate("M1.1.1")["error"])
        self.write("tests/test_a.py", test("A", "self.fail('not yet')"))
        self.assertEqual(self.together(*"abc")["recorded"], {"M1.1.1": "AssertionError: not yet"})

    def test_it_counts_as_the_first_failure_of_each_task(self):
        self.together(*"abc")
        rm, checks = work._roadmap(self.info)[1], work._checks(self.info)
        self.assertEqual(roadmap._failures(rm.items["M1.1.2"], checks), 1)
        for _ in range(rm.limits["builder_tries"]):
            self.assertIn("least code", work.work("resume", path=self.info)["next_action"])
            self.together("a", item="M1.1.1")
        self.assertIn("Fix M1.1.1: 2 tries", work.work("resume", path=self.info)["next_action"])

    def test_the_builder_sees_how_it_failed_and_not_every_test_of_the_module(self):
        self.together(*"abc")
        brief = work.work("resume", path=self.info)["step_brief"]
        text = (self.root / brief).read_text(encoding="utf-8") if (self.root / brief).is_file() else str(brief)
        self.assertIn("## Last check", text)
        files = text.partition("## Files that matter")[2].partition("## ")[0]
        self.assertIn("tests/test_a.py", files)
        self.assertNotIn("tests/test_b.py", files)

    def test_resume_says_that_one_check_is_enough(self):
        said = work.work("resume", path=self.info)["next_action"]
        self.assertTrue(said.startswith("Write a failing test for M1.1.1 at tests/test_a.py and run check."), said)
        self.assertIn("one check with --id M1", said)
        self.together(*"ab")
        self.assertNotIn("--id M1 ", work.work("resume", path=self.info)["next_action"])  # a single one is left


class Unclear(Module):
    """Where nobody can say which test failed, each task is checked by itself, as before."""

    def refused(self, said, *names):
        self.assertFalse(said["passed"])
        self.assertNotIn("recorded", said)
        self.assertIn("run check with --id of each task", said["next_action"])
        self.assertEqual([self.red(t) for t in ("M1.1.1", "M1.1.2", "M1.2.1")], [[]] * 3)

    def test_a_command_that_names_no_test_files(self):
        self.write("package.json", '{"scripts": {"test": "exit 1"}}')
        self.refused(work.work("check", path=self.info, command=["npm", "test"], files=["package.json", "tests"], kind="behavior", item="M1"))

    def test_a_script_that_runs_more_than_the_named_files(self):
        self.write("tests/test_b.py", test("B", "pass"))
        self.write("package.json", '{"scripts": {"test": "python3 -m unittest tests/test_a.py"}}')
        self.refused(work.work("check", path=self.info, command=["npm", "test", "--", "tests/test_a.py", "tests/test_b.py"], files=["package.json", "tests"], kind="behavior", item="M1"))

    def test_a_command_with_a_test_of_something_else(self):
        self.write("tests/test_old.py", test("Old", "pass"))
        self.refused(self.together("a", "b", "old"))

    def test_a_file_that_two_tasks_share(self):
        text = self.roadmap().replace("test: tests/test_b.py", "test: tests/test_a.py")
        (self.docs / "roadmap.md").write_text(text, encoding="utf-8")
        said = self.together(*"ac")
        self.assertEqual(list(said["recorded"]), ["M1.2.1"])
        self.assertIn("M1.1.2", said["not_recorded"]["M1.1.1"])


class Parts(unittest.TestCase):
    def test_the_tasks_get_their_names_with_the_others(self):
        text = '<!-- overlord-check {"item":"1.27","red":["1.27.1.1","1.27.1.2"],"output_tail":"1.27.1.1"} -->\n'
        names = {"1.27": "M27", "1.27.1.1": "M27.1.1", "1.27.1.2": "M27.1.2"}
        self.assertIn('{"item":"M27","red":["M27.1.1","M27.1.2"],"output_tail":"1.27.1.1"}', renumber._rewrite("docs/checks/1.27.md", text, names, {"module": ["1.27"]}, {}, {}))

    def test_which_commands_can_run_each_file(self):
        folder = Path(__file__).resolve().parents[1]
        ours = {folder / "tests/test_v03.py", folder / "tests/test_v04.py"}
        files = ["tests/test_v03.py", "tests/test_v04.py"]
        for head in ("pytest", "python3 -m pytest -q --tb=short", "python3 -B -m pytest -m slow -p x", "uv run --frozen pytest", "poetry run python -m pytest", ".venv/bin/pytest -x", "python3 -m unittest",
                     "npx playwright test --project chromium", "npx vitest run", "pnpm exec vitest run", "npx --no-install jest --ci --", "node_modules/.bin/jest.cmd", "node --test --import tsx"):
            self.assertEqual(batch.each(folder, [*head.split(), *files], ours), (head.split(), files), head)
        for head in ("pytest tests", "pytest -k", "npx jest --runInBand", "npx jest price", "node", "node --test tests/*.test.js", "python3 tests/batch_run.py", "bash", "npm test --", "npm run unit --", "pnpm test",
                     "yarn test", "yarn jest", "bun test", "make test", "tox --", "nox -s", "poetry run test", "pdm run test", "npx mocha", "./run.sh", "cargo t"):
            self.assertIsNone(batch.each(folder, [*head.split(), *files], ours), head)
        for command in (["pytest", *files, "tests/test_v06.py"], ["pytest", *files, "-q"], ["go", "test", "./..."], ["cargo", "test", "--test", "a", "--test", "b"]):
            self.assertIsNone(batch.each(folder, command, ours), command)

    def test_a_runner_that_takes_a_name_as_a_pattern(self):
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder).resolve()
            for name in ("t/a.test.js", "t/b.test.js", "more/t/a.test.js"):
                (place / name).parent.mkdir(parents=True, exist_ok=True)
                (place / name).write_text("")
            tests = {place / "t/a.test.js", place / "t/b.test.js"}
            for head, clear in ((["npx", "vitest", "run"], False), (["npx", "jest"], False), (["node", "--test"], True)):
                self.assertEqual(batch.each(place, [*head, "t/a.test.js", "t/b.test.js"], tests) is not None, clear, head)
                self.assertIsNotNone(batch.each(place, [*head, "t/b.test.js"], tests), head)

    def test_what_runners_say_of_a_failure(self):
        for text, why in (
                ("____ ERROR collecting tests/test_a.py ____\nImportError while importing test module '/x/tests/test_a.py'.\ntests/test_a.py:1: in <module>\n    from shop import price\nE   ModuleNotFoundError: No module named 'shop'\n", "ModuleNotFoundError: No module named 'shop'"),
                ("    def test_a(): assert price(1) == 2\nE    assert 1 == 2\nE     +  where 1 = price(1)\n", "assert 1 == 2"),
                ("E\n======\nERROR: test_a (unittest.loader._FailedTest.test_a)\nImportError: Failed to import test module: test_a\nTraceback (most recent call last):\n  File \"x\"\nModuleNotFoundError: No module named 'shop'\n", "ModuleNotFoundError: No module named 'shop'"),
                (" FAIL  v/b.test.js > deep > b fails\nAssertionError: expected 1 to be 2 // Object.is equality\n", "AssertionError: expected 1 to be 2 // Object.is equality"),
                ("FAIL j/b.spec.js\n  ● b fails\n\n    expect(received).toBe(expected) // Object.is equality\n", "expect(received).toBe(expected) // Object.is equality"),
                ("  1) [one] › p/b.spec.js:1:53 › b fails ───\n\n    Error: page.goto: net::ERR_CONNECTION_REFUSED\n\n    Error Context: x.md\n", "Error: page.goto: net::ERR_CONNECTION_REFUSED"),
                ("not ok 2 - b fails\n  ---\n  failureType: 'testCodeFailure'\n  error: '1 == 2'\n", "error: '1 == 2'"),
                ("not ok 1 - a\n  ---\n  error: |-\n    Expected values to be strictly equal:\n    \n    1 !== 2\n    \n  code: 'ERR_ASSERTION'\n", "Expected values to be strictly equal: 1 !== 2"),
                ("something else\nthe last line\n", "the last line"), ("", "")):
            self.assertEqual(batch.why(text), why)

    def test_a_file_without_a_test_is_no_failure(self):
        for text in ("Error: No tests found.\nMake sure that arguments are regular expressions matching test files.\n",
                     " FAIL  v/none.test.js [ v/none.test.js ]\nError: No test suite found in file /x/v/none.test.js\n",
                     "FAIL j/none.spec.js\n  ● Test suite failed to run\n\n    Your test suite must contain at least one test.\n",
                     "/usr/bin/python3: No module named pytest\n", "npm error code E404\nnpm error 404 Not Found\n", "sh: line 1: vitest: command not found\n",
                     "error: Failed to spawn: `pytest`\n  Caused by: No such file or directory\n", "", "No test files found, exiting with code 1\n", "No tests found, exiting with code 1\n"):
            self.assertTrue(batch.no_test(text), text)
        self.assertFalse(batch.no_test("Error: Cannot find module '../src/none.js'\nRequire stack:\n- a.spec.js\n\nError: No tests found.\n"))  # Playwright, of a file that it could not load
        self.assertFalse(batch.no_test("✖ t/a.test.js (40ms)\n"))
        self.assertFalse(batch.no_test("AssertionError: expected 'No tests found' to be ''\n"))


if __name__ == "__main__":
    unittest.main()
