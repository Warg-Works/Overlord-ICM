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
import affected  # noqa: E402
import batch  # noqa: E402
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
        self.assertIn("found at the end of the milestone, where the whole suite runs", text("3_development_loop/6_validate_module/skills.md"))
        self.assertIn("Run nothing else, unless the user asks for more.", text("agent.md"))
        self.assertIn("without waiting for a server", text("guides/merging.md"))
        self.assertIn("merged once `merge_check` in `resume` and `status` says `may_merge`, and not before", text("agent.md"))
        self.assertIn("`ruff check --no-cache`", text("2_architecture_and_planning/7_set_up_project/skills.md"))
        self.assertNotIn("Wait until every check on the server", text("guides/merging.md"))

    def test_work_goes_on_between_tasks(self):
        self.assertEqual(text("agent.md").count("Do not end your turn between tasks, features, steps or modules, nor after a merge"), 1)


class Python(only(test_v04.V04)):
    def test_python_by_its_windows_name(self):
        self.write("check_y.py", "pass\n")
        for name in ("python.exe", "python3.exe", "C:/Tools/Python/python.exe", "/opt/python3.12"):
            for args in (["check_y.py"], ["-m", "unittest", "check_y.py"]):
                with self.subTest(name=name, args=args):
                    work._check_target([name, *args], self.root, self.root, ["check_y.py"])
        with self.assertRaises(ValueError):
            work._check_target(["pythonx.exe", "check_y.py"], self.root, self.root, ["check_y.py"])

    def test_options_of_python_itself_change_nothing(self):
        self.write("check_y.py", "pass\n")
        for args in (["-B", "-m", "unittest", "check_y.py"], ["-B", "-Es", "-m", "unittest", "check_y.py"], ["-B", "check_y.py"]):
            with self.subTest(args):
                work._check_target(["python3", *args], self.root, self.root, ["check_y.py"])
        for option in ("-O", "-c"):  # without the asserts, or no file at all
            with self.subTest(option), self.assertRaises(ValueError):
                work._check_target(["python3", option, "check_y.py"], self.root, self.root, ["check_y.py"])
        typed = ["python3", "-B", "-m", "unittest", "tests.test_a", "tests/test_b.py"]
        self.assertEqual((affected.runner(typed), batch.known_runner(typed[:4])), ("unittest", "unittest"))
        self.assertTrue(batch.names_all(typed, ".", ["tests/test_a.py", "tests/test_b.py"]))
        self.assertEqual(work._only(typed, ["tests.test_a.A.test_b"]), [*typed[:4], "tests.test_a.A.test_b"])


GOALS = "| Goal | Today | Target | Measured |\n|---|---|---|---|\n| No phone calls | unknown | 0 a week | Count the calls in the first month |"
BREAKS = "| What breaks | What the user sees | Who tries again | How often | When it stops |\n|---|---|---|---|---|\n| The network | “Try again” | the page | every 5 s | after a minute |"
PART = "| Part | Job |\n|---|---|\n| page | shows and books |\n\n"
CALL = """### Interface: book a seat

- Offered by: the server
- Used by: the page
- Input: the seat, such as

  ```json
  {"seat": "A7"}
  ```
- Result: the code, such as `KQZTRWAB`
- Errors: `taken` when the seat is gone
- Time limit: 2 s, then the page asks again
- Repeated or late: the same visitor gets the same code
- Older versions: none before this one"""


class NewParts(only(test_v10.Documents)):
    def open(self, **changes):
        self.fill({int(n[1:]): body for n, body in changes.items()})
        return " ".join(spec.problems(self.root)[0])

    def old(self):
        """As a version before v0.14 wrote it."""
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(spec.FORM + "\n", ""), encoding="utf-8")

    def test_a_new_document_is_asked_for_the_tables_and_records(self):
        self.spec(level="technical")
        self.assertEqual(self.open(s2=GOALS, s5=BREAKS, s7=PART + CALL, s12=CALL), "")
        self.assertIn("2. Goals and limits needs the table “Goal | Today | Target | Measured”", self.open(s2="### Goals\n\n- No calls."))
        self.assertIn("unknown", self.open(s2=GOALS.replace("unknown", "")))
        self.assertIn("5. Main flows and rules needs the table “What breaks |", self.open(s5="A visitor picks a seat."))
        self.assertIn("5. Main flows", self.open(s5=BREAKS.replace("after a minute", "-")))
        for number, name in ((7, "Parts and interfaces"), (12, "Exact contracts")):
            self.assertIn(f"{number}. {name} needs a record “### Interface: <name>”", self.open(**{f"s{number}": "The page asks the server."}))
            self.assertIn(f"{number}. {name}: the interface “book a seat” does not say: Errors, Time limit.",
                          self.open(**{f"s{number}": re.sub(r"- (Errors|Time limit):.*", r"- \1:", CALL)}))
            self.assertEqual(self.open(**{f"s{number}": PART + "### Interface: none\n\nThere is one part."}), "")

    def test_a_chapter_counts_when_the_section_links_to_it(self):
        self.spec(level="standard")
        chapter = self.root / "docs/specification/calls.md"
        chapter.parent.mkdir()
        chapter.write_text(f"# Calls\n\n{CALL}\n", encoding="utf-8")
        self.assertIn("7. Parts and interfaces needs a record", self.open(s7="One call."))
        self.assertEqual(self.open(s7="See [calls](specification/calls.md)."), "")

    def test_a_prototype_is_not_asked(self):
        self.spec(level="prototype")
        self.assertEqual(self.open(s2="### Goals\n\n- No calls."), "")

    def test_a_document_from_before_is_asked_only_when_it_is_raised(self):
        self.spec(level="standard")
        self.old()
        before = {"s2": "### Goals\n\n- No calls.", "s5": "A visitor picks a seat.", "s7": "The page asks the server."}
        self.assertEqual(self.open(**before), "")
        self.spec(level="standard")  # the same level is no raise
        self.assertEqual(self.open(**before), "")
        self.spec(level="technical")
        said = self.open(**before)
        for number in (2, 5, 7):
            self.assertIn(f"{number}. ", said)
        self.assertEqual(self.doc.read_text(encoding="utf-8").count(spec.FORM), 1)

    def test_the_next_release_reopens_it(self):
        self.spec(level="standard")
        self.old()
        made = spec.reopened(self.doc.read_text(encoding="utf-8"))
        self.assertEqual((made.count(spec.FORM), spec.reopened(made)), (1, made))

    def test_the_example_stays_in_the_guide(self):
        guide = (REPO / "overlord/guides/specification.md").read_text(encoding="utf-8")
        example = guide.partition("## 6. An example")[2]
        self.assertLess(len(example.split()), 450)
        self.spec(level="technical")
        document = self.doc.read_text(encoding="utf-8")
        for line in (line for line in example.splitlines() if re.match(r"[-|] ?\w", line) and len(line) > 40):
            self.assertNotIn(line, document)
        # What it shows is what the tool asks for.
        body = lambda title: example.partition(f"\n## {title}\n")[2].partition("\n## ")[0]  # noqa: E731
        self.assertEqual(self.open(s2=body("2. Goals and limits"), s5=body("5. Main flows and rules"), s7=PART + body("7. Parts and interfaces")), "")


GH = """#!{python}
import json, os, sys
folder = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(folder, "calls"), "a").write(" ".join(sys.argv[1:]) + "\\n")
said = open(os.path.join(folder, "says")).read()
if said == "limit":
    sys.exit("GraphQL: API rate limit exceeded for user ID 4711.")
if said == "logged out":
    sys.stderr.write("To get started with GitHub CLI, please run:  gh auth login\\n")
    sys.exit(4)
print(said)
"""


@unittest.skipIf(os.name == "nt", "the stand-in for gh is a script")
class AskGitHub(only(test_v09.Fixing)):
    features = test_v09.Hunt.features

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bin = Path(folder.name)
        (self.bin / "gh").write_text(GH.replace("{python}", sys.executable), encoding="utf-8")
        (self.bin / "gh").chmod(0o755)
        self.addCleanup(os.environ.__setitem__, "PATH", os.environ["PATH"])
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        self.says("[]")
        self.repository()
        self.git("branch", "-M", "main")
        self.git("branch", "dev")
        self.git("switch", "-q", "-c", "m1-core")
        self.git("remote", "add", "origin", "https://github.com/someone/project.git")
        self.write("overlord/_config/branches.json", '{"merge_into_dev": "auto"}')
        self.add("### [ ] M2 Next | depends: M1\n")
        self.gated()
        self.review("passed")
        self.signed = self.gate("M1", signoff=True, approved=True)
        self.git("add", "-A")
        self.git("commit", "-qm", "M1 signed off")
        self.calls()

    def says(self, words):
        (self.bin / "says").write_text(words, encoding="utf-8")

    def calls(self):
        """What gh was asked since the last look."""
        log = self.bin / "calls"
        asked = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
        log.unlink(missing_ok=True)
        return asked

    def ask(self, action="status"):
        return work.work(action, path=self.info)["next_action"]

    def test_after_the_merge_git_alone_knows(self):
        self.git("update-ref", "refs/remotes/origin/dev", "m1-core")
        for action in ["status"] * 10 + ["resume", "assign", "metrics"]:
            self.assertIn("Plan module M2", self.ask(action))
        self.assertEqual(self.calls(), [])

    def test_before_the_merge_status_asks_nothing_and_resume_each_time(self):
        self.git("branch", "-f", "dev", "m1-core")  # merged on this computer only
        for _ in range(10):
            self.assertIn("m1-core is not merged into dev on GitHub", self.ask())
        self.assertEqual(self.calls(), [])
        self.says(json.dumps([{"headRefOid": self.asked("rev-parse", "m1-core").strip()}]))  # squashed: git cannot see it
        self.assertIn("not merged", self.ask())
        self.assertIn("Plan module M2", self.ask("resume"))
        asked = self.calls()
        self.assertEqual((len(asked), asked[0][:7]), (1, "pr list"))
        for action in ("status", "resume"):
            self.assertIn("Plan module M2", self.ask(action))
        self.assertEqual(self.calls(), [])  # what is merged stays merged

    def test_a_github_that_refuses_is_said_and_the_next_module_waits(self):
        self.says("limit")
        for action in ["resume"] + ["status"] * 5:
            said = self.ask(action)
            self.assertIn("could not be checked", said)
            self.assertIn("limit", said)
            self.assertNotIn("4711", said)
            self.assertNotIn("Plan module M2", said)
        self.assertEqual(len(self.calls()), 1)
        self.git("update-ref", "refs/remotes/origin/dev", "m1-core")
        self.assertIn("Plan module M2", self.ask())

    def test_without_a_login_or_a_github_remote_nothing_waits(self):
        self.says("logged out")
        self.assertIn("Plan module M2", self.ask("resume"))
        self.says("limit")
        self.git("remote", "set-url", "origin", "https://example.com/project.git")
        self.calls()
        self.assertIn("Plan module M2", self.ask("resume"))
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
