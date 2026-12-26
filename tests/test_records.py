"""Files that the project names as its records, such as the evidence that a check writes: they make no check stale."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline  # noqa: E402
import project_files  # noqa: E402
import test_merging  # noqa: E402
import test_v04  # noqa: E402

SETTING = "overlord/_config/checks.json"


class Names(test_v04.V04):
    def named(self, *names):
        self.write(SETTING, json.dumps({"records": list(names)}))
        return project_files.records(self.root)

    def test_files_folders_and_patterns(self):
        record = self.named("evidence", "bench/*.json", "docs/times.csv", "deep/")
        for name, one in (("evidence/M1.json", True), ("evidence/a/b.txt", True), ("bench/one.json", True), ("docs/times.csv", True), ("deep/x.bin", True),
                          ("evidence.json", False), ("bench/a/one.json", False), ("bench/one.txt", False), ("src/evidence/x.json", False)):
            self.assertEqual(record(name), one, name)

    def test_source_code_is_never_a_record(self):
        record = self.named("**")
        self.assertTrue(record("a/b.json"))
        for name in ("main.py", "src/lib.rs", "src/a.ts", "x.sql", "tests/a.test.js", "main.go", "bench/run.sh", "bench/RUN.PS1", "a/View.Vue", "a/page.html", "a/b.css", "x.rb", "package.json", "a/package-lock.json",
                     "tsconfig.base.json", "uv.lock", "Makefile", "bench/Dockerfile", "bench/run", ".env", "ci.yml", "a.YAML", "Cargo.toml", "CMakeLists.txt", "requirements-dev.txt", "pom.xml"):
            self.assertFalse(record(name), name)
        for name in ("evidence/M1.json", "bench/build-times.json", "bench/package-sizes.csv", "a/output.txt", "a/run.log", "a/x.png", "a/x.bin"):
            self.assertTrue(record(name), name)

    def test_the_test_of_a_task_and_what_a_check_names_are_never_records(self):
        self.write("evidence/run.json", "0")
        record = self.named("evidence", "*.json")
        self.assertTrue(record("evidence/run.json"))
        self.green(files=("check_x.py", "main.py", "evidence/run.json"))
        self.write("evidence/run.json", "1")
        self.assertIn("evidence/run.json", self.gate("M1.1.1")["error"])
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("test: check_x.py", "test: evidence/case.json"), encoding="utf-8")
        self.assertFalse(project_files.records(self.root)("evidence/case.json"))

    def test_a_wrong_setting_is_said_by_the_check_and_breaks_nothing_else(self):
        for wrong in ('{"records": "evidence"}', '{"records": [""]}', '{"records": ["/"]}', '{"records": [1]}', '{"records": ["/tmp/x"]}'):
            self.write(SETTING, wrong)
            self.assertFalse(project_files.records(self.root)("evidence/x"))
            with self.subTest(wrong):
                self.assertIn("is a list of files, folders and patterns", self.run_check("M1.1.1", ["check_x.py", "main.py"])["error"])

    def test_a_run_that_writes_them_and_a_later_change_count_for_nothing(self):
        self.write("evidence/run.json", "0")
        self.green(files=("check_x.py", "main.py", "evidence"))
        self.write("evidence/run.json", "1")
        self.assertIn("evidence/run.json", self.gate("M1.1.1")["error"])
        self.named("evidence")
        self.assertNotIn("error", self.gate("M1.1.1"))
        self.write("check_x.py", "import pathlib\npathlib.Path('evidence/run.json').write_text('2')\n")
        self.assertTrue(self.run_check("M1.1", ["check_x.py", "main.py", "evidence"])["passed"])
        self.write("evidence/more.json", "3")
        self.assertNotIn("error", self.gate("M1.1"))

    def test_a_step_of_the_pipeline_does_not_run_again_for_them(self):
        self.write("evidence/run.json", "0")
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": name, "command": ["python3", "-c", "pass"], **more} for name, more in (("all", {}), ("some", {"inputs": ["main.py", "evidence"]}))]}))
        self.named("evidence")
        self.assertEqual([one["result"] for one in pipeline.run(self.root)["steps"]], ["passed", "passed"])
        self.write("evidence/run.json", "1")
        self.assertEqual([one["result"] for one in pipeline.run(self.root)["steps"]], ["unchanged", "unchanged"])
        self.write("main.py", "OK = 1\n")
        self.assertEqual([one["result"] for one in pipeline.run(self.root)["steps"]], ["passed", "passed"])
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "one", "command": ["python3", "-c", "pass"], "inputs": ["evidence/run.json"]}]}))
        pipeline.run(self.root)
        self.write("evidence/run.json", "2")  # a step that names the file itself wants it
        self.assertEqual([one["result"] for one in pipeline.run(self.root)["steps"]], ["passed"])


class Merge(test_merging.MayMerge):
    """What a check of a module writes is committed after it, and the module may still go into dev."""

    def test_a_commit_with_only_records_asks_for_no_second_check(self):
        for named in (True, False):
            with self.subTest(named=named):
                self.write(self.root, SETTING, json.dumps({"records": ["evidence/*.json"]} if named else {}))
                self.commit(self.root, "Setting")
                self.finish("M2")
                self.assertEqual(self.state(), ("passed", ""))
                self.write(self.root, "evidence/M2.json", '{"fast": 1}\n')
                self.commit(self.root, "Evidence")
                self.assertEqual(self.state()[0], "passed" if named else "missing")
                self.write(self.root, "src/two/it.py", "said = 0\n")
                self.commit(self.root, "Code")
                self.assertEqual(self.state()[0], "missing")
            self.doCleanups()
            self.setUp()

    def test_a_check_for_the_merge_may_write_them(self):
        self.write(self.root, SETTING, '{"records": ["evidence"]}')
        self.write(self.root, "evidence/M2.json", "0\n")
        self.passes = "import pathlib\npathlib.Path('evidence/M2.json').write_text(str(__import__('time').time()))\n"
        self.write(self.root, "tests/two/test_more.py", self.passes)
        self.commit(self.root, "Evidence and its test")
        self.finish("M2")
        self.git(self.root, "checkout", "-q", "--", "evidence")
        self.write(self.root, "src/two/it.py", "said = 3\n")
        self.commit(self.root, "Repair")
        self.again()
        self.assertEqual(self.state(), ("passed", ""))

    def test_the_quality_check_holds_after_them(self):
        self.write(self.root, SETTING, '{"records": ["evidence"]}')
        self.commit(self.root, "Setting")
        self.ok("hunt", self.root, item="M2", outcome="passed", markdown="No bugs.")
        self.write(self.root, "evidence/M2.json", "1\n")
        self.commit(self.root, "Evidence")
        self.assertNotIn("quality check", self.ok("resume", self.root)["next_action"])


for name in [name for name in dir(test_merging.MayMerge) if name.startswith("test_")]:
    setattr(Merge, name, None)  # they run there


if __name__ == "__main__":
    unittest.main()
