"""What v0.14 adds: checks run on this computer and not on a server, GitHub is asked seldom, and the specification has fixed tables and records."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline  # noqa: E402
import spec  # noqa: E402
import update  # noqa: E402
import work  # noqa: E402
import test_release_cycle  # noqa: E402
import test_update  # noqa: E402
import test_v04  # noqa: E402
import test_v09  # noqa: E402
import test_v10  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def only(case):
    """The fixtures of another test case, without its tests."""
    return type(case.__name__, (case,), {name: None for name in dir(case) if name.startswith("test")})


def text(name):
    return " ".join((REPO / "overlord" / name).read_text(encoding="utf-8").split())


class LocalPipeline(only(test_v04.V04)):
    def steps(self, code, **more):
        self.write("overlord/_config/pipeline.json", json.dumps({"steps": [{"name": "unit", "command": ["python3", "-c", code], "inputs": ["src"], **more}]}))

    def test_a_failing_step_shows_the_end_of_its_output(self):
        self.steps("import sys\nfor n in range(900): print('line', n, flush=True)\nprint('the cause', file=sys.stderr)\nraise SystemExit(1)")
        shown = pipeline.run(self.root)["steps"][0]["output"]
        self.assertIn("the cause", shown)
        self.assertNotIn("line 1\n", shown)
        self.assertLessEqual(len(shown), 1500)
        self.assertIn("the cause", work._pipeline_problem(self.info))

    def test_a_step_that_hangs_shows_what_it_said_before(self):
        self.steps("import time\nprint('waits for the database', flush=True)\ntime.sleep(60)", timeout=3)
        step = pipeline.run(self.root)["steps"][0]
        self.assertEqual((step["result"], step["output"]), ("failed", "waits for the database"))
        self.assertIn("timed out", step["error"])
        self.assertIn("timed out", work._pipeline_problem(self.info))

    def test_a_step_that_passes_shows_nothing(self):
        self.steps("print('fine')")
        self.assertNotIn("output", pipeline.run(self.root)["steps"][0])

    def test_it_writes_no_workflow_and_refuses_what_it_does_not_know(self):
        self.steps("open('ran', 'w')")
        run = lambda *args: subprocess.run([sys.executable, "-B", "overlord/tooling/pipeline.py", *args], cwd=self.root, capture_output=True, text=True)  # noqa: E731
        self.assertEqual(run("--github").returncode, 1)
        self.assertFalse((self.root / ".github").exists() or (self.root / "ran").exists())
        self.assertEqual(run("--ci").returncode, 0)  # the workflows that projects have go on working
        self.assertTrue((self.root / "ran").exists())


class OldWorkflow(only(test_update.Update)):
    def test_an_update_names_the_old_workflow_and_leaves_it(self):
        self.assertNotIn("no_longer_used", self.run_update(dry=True))
        (self.project / ".github/workflows").mkdir(parents=True)
        self.put(".github/workflows/overlord-pipeline.yml", "name: pipeline\n")
        self.save(self.project)
        for said in (self.run_update(dry=True), self.run_update()):
            self.assertIn(".github/workflows/overlord-pipeline.yml", said["no_longer_used"])
            self.assertIn("when the user agrees", said["no_longer_used"])
        self.assertEqual(self.read(".github/workflows/overlord-pipeline.yml"), "name: pipeline\n")


class Texts(unittest.TestCase):
    def test_no_text_sends_checks_to_a_server(self):
        for file in (REPO / "overlord").rglob("*"):
            if file.suffix in (".md", ".py") and file.name != "update.py":
                said = file.read_text(encoding="utf-8")
                for words in ("pipeline.py --github", "Stage 4 and on the server", "the server is where"):
                    self.assertNotIn(words, said, file.name)

    def test_the_whole_suite_has_one_rule(self):
        self.assertIn("earlier only when the change calls for it: shared base code, the database schema, dependencies, settings, the build or containers", text("3_development_loop/6_validate_module/skills.md"))
        self.assertIn("without waiting for a server", text("agent.md"))
        self.assertIn("`ruff check --no-cache`", text("2_architecture_and_planning/7_set_up_project/skills.md"))
        self.assertNotIn("Wait until every check on the server", text("guides/merging.md"))


if __name__ == "__main__":
    unittest.main()
