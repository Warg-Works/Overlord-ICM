"""Overlord computes which tests a task, a feature, a module, a repair, a merge and the end of a milestone run: a check without a command runs exactly these."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected  # noqa: E402
import batch  # noqa: E402
import work  # noqa: E402
from test_merging import Worktrees  # noqa: E402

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

    def test_after_a_repair_only_its_test_runs(self):
        self.built()
        self.run_own()
        self.assertIn("Nothing changed since", self.do("check", self.root, item="M1")["error"])
        self.write(self.root, "src/one/it.py", '"""Says one."""\nsaid = "one, repaired"\n')
        self.assertIn("Name the test of the repair: check --id M1 --file TEST", self.do("check", self.root, item="M1")["error"])
        said, ran = self.run_own(files=["tests/one/test_it.py"])
        self.assertEqual((said["passed"], said["list"]["again"], ran), (True, 1, {"tests/one/test_it.py"}))
        self.ok("gate", self.root, item="M1")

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
        self.assertEqual(self.ok("status", self.root)["merge_check"]["state"], "passed")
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
        said, ran = self.run_own("M3", self.dev)
        self.assertEqual((said["passed"], ran), (True, {"tests/far/test_far.py"}))
        self.ok("tidy", self.dev, item="M3", outcome="passed", markdown="Nothing is worth it.")

    def test_the_end_of_a_milestone_waits_for_its_whole_suite(self):
        self.signed()
        self.end()
        done = self.do("tidy", self.dev, item="M3", outcome="passed", markdown="Nothing is worth it.")
        self.assertIn("The milestone is complete, and no module ran the whole suite", done["error"])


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

    def test_go_and_rust_run_by_folder_and_crate(self):
        self.write("crates/a/Cargo.toml")
        self.assertEqual(self.ways(["pay/pay_test.go", "pay/tax_test.go", "crates/a/tests/sums.rs"]),
                         [(".", "go test ./pay"), (".", "cargo test --manifest-path crates/a/Cargo.toml --test sums")])

    def test_what_nobody_knows_is_asked_for_once(self):
        with self.assertRaisesRegex(ValueError, "Nothing shows how to run spec/a_spec.rb. Run it once with --command and --file"):
            self.ways(["spec/a_spec.rb"])
        self.assertEqual(self.ways(["spec/a_spec.rb"], whole={"spec/a_spec.rb": (".", ["rake", "a"])}), [(".", "rake a")])


if __name__ == "__main__":
    unittest.main()
