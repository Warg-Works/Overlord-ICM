"""The list of tests that a change reaches: complete, by every link that the files show, and no wider than that."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected  # noqa: E402
import test_v04  # noqa: E402
import work  # noqa: E402


class App(unittest.TestCase):
    """An app with a window: its tests run cases, files that a helper starts by their quoted names."""
    FILES = {
        "package.json": '{"name": "app", "scripts": {"test": "node --test --test-concurrency=2 \\"test/*.test.js\\""}}',
        "src/main.js": 'require("./app").start("window.html")\n',
        "src/app.js": 'const notes = require("./notes")\nexports.start = page => page\n',
        "src/notes.js": "exports.add = () => 1\n", "src/clock.js": "exports.now = () => 1\n",
        "src/window.html": '<link rel="stylesheet" href="window.css"><script src="window.js"></script>\n', "src/window.js": "let x = 1\n", "src/window.css": "a { background: url(dot.svg) }\n",
        "src/dot.svg": "<svg/>\n", "vendor/tool/run.py": "x = 1\n",
        "test/help/place.js": 'const path = require("node:path")\nexports.run = name => require("node:child_process").spawn("electron", [path.join(__dirname, "host.js"), path.join(__dirname, name)])\n',
        "test/help/host.js": 'require("../../src/main")\n',
        "test/help/card.js": "module.exports = () => 1\n", "test/help/opens.js": 'const card = require("./card")\nmodule.exports = () => card()\n',
        "test/notes.test.js": 'const { add } = require("../src/notes")\n', "test/clock.test.js": 'const { now } = require("../src/clock")\n',
        "test/opens.test.js": 'const { run } = require("./help/place")\nrun("opens.js")\n',
        "test/looks.test.js": 'const fs = require("node:fs"), path = require("node:path")\nconst SRC = path.join(__dirname, "../src"), read = name => fs.readFileSync(path.join(SRC, name), "utf8")\nread("window.css")\n',
        "test/page.test.js": 'const path = require("node:path")\nrequire("node:fs").readFileSync(path.join(__dirname, "..", "src", "window.html"))\n',
        "test/tool.test.js": 'const tool = require("node:path").join(__dirname, "../vendor/tool")\n',
        "test/made.test.js": 'require("node:fs").writeFileSync("package.json", "{}")\n',
    }

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for name, text in self.FILES.items():
            self.write(name, text)

    def write(self, name, text):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, encoding="utf-8")

    def ask(self, *files):
        return affected.affected(self.root, "app", list(files))

    def named(self, *files):
        return sorted(name for key, (_, names) in self.ask(*files).get("lists", {}).items() if not key.startswith(("shared", "component", "closest")) for name in names)

    def test_a_case_and_its_helper_lead_to_the_test_that_quotes_it(self):
        self.assertEqual(self.named("test/help/opens.js"), ["test/opens.test.js"])
        self.assertEqual(self.named("test/help/card.js"), ["test/opens.test.js"])

    def test_a_source_file_that_a_test_reads_as_text(self):
        self.assertIn("test/looks.test.js", self.named("src/window.css"))
        self.assertEqual(self.named("test/looks.test.js"), ["test/looks.test.js"])

    def test_a_page_leads_to_its_scripts_styles_and_pictures(self):
        for changed in ("src/window.html", "src/window.js", "src/window.css", "src/dot.svg"):
            self.assertIn("test/page.test.js", self.named(changed), changed)
        self.assertNotIn("test/clock.test.js", self.named("src/dot.svg"))

    def test_tests_of_the_component_without_a_link_are_counted_apart(self):
        found = self.ask("src/clock.js")
        self.assertEqual(found["lists"]["node"][1], ["test/clock.test.js"])
        self.assertEqual((found["same_component"], found["lists"]["component-node"][1]), (1, ["test/notes.test.js"]))

    def closest(self, *files):
        return sorted(name for key, (_, names) in self.ask(*files)["lists"].items() if key.startswith("closest") for name in names)

    def test_the_closest_are_one_step_of_use_away(self):
        self.write("src/list.js", 'require("./notes")\n')
        self.write("src/shop/cart.js", 'require("../notes")\n')
        self.write("src/shop/page.js", 'require("./cart")\n')
        for name, used in (("list", "../src/list"), ("cart", "../src/shop/cart"), ("page-of-shop", "../src/shop/page"), ("helped", "./help/shared")):
            self.write(f"test/{name}.test.js", f'require("{used}")\n')
        self.write("test/help/shared.js", 'require("../../src/notes")\n')
        found = self.ask("src/notes.js", "test/clock.test.js")
        self.assertEqual(self.closest("src/notes.js", "test/clock.test.js"), [f"test/{name}.test.js" for name in ("cart", "clock", "list", "notes")])
        self.assertEqual(found["closest"], [["node", "--test", "--test-concurrency=2", *found["lists"]["closest-node"][1]]])
        self.assertLess(set(found["lists"]["closest-node"][1]), set(found["lists"]["node"][1]))
        self.assertIn("test/helped.test.js", found["lists"]["node"][1])  # it runs with the module
        self.assertNotIn("closest", self.ask("test/help/card.js"))
        for n in range(9):
            self.assertIn("test/helped.test.js", self.closest("test/help/shared.js"))
            self.write(f"test/more-{n}.test.js", 'require("./help/shared")\n')
        self.assertEqual(self.closest("test/help/shared.js", "src/clock.js"), ["test/clock.test.js"])  # a helper of many is no change of one feature

    def test_a_vendored_folder(self):
        self.assertEqual(self.named("vendor/tool/run.py"), ["test/tool.test.js"])

    def test_a_usual_name_alone_is_no_link(self):
        self.assertNotIn("test/made.test.js", self.named("package.json"))

    def test_only_tests_are_named_and_not_their_helpers(self):
        for changed in self.FILES:
            self.assertEqual([t for t in self.named(changed) if not t.endswith(".test.js")], [], changed)

    def test_the_command_of_the_project_runs_them(self):
        self.assertIn(["node", "--test", "--test-concurrency=2", "test/opens.test.js"], self.ask("test/help/card.js")["commands"])
        self.write("package.json", '{"name": "app", "devDependencies": {"vitest": "1"}}')
        self.assertIn(["npx", "vitest", "run", "test/opens.test.js"], self.ask("test/help/card.js")["commands"])
        self.write("overlord/_config/affected.json", '{"runners": {".js": ["node", "test/retry.js"]}}')
        self.assertIn(["node", "test/retry.js", "test/opens.test.js"], self.ask("test/help/card.js")["commands"])

    def test_what_most_tests_share_is_said_apart_and_does_not_widen_the_list(self):
        for n in range(20):
            self.write(f"test/help/case-{n}.js", "module.exports = () => 1\n")
            self.write(f"test/w{n}.test.js", f'const {{ run }} = require("./help/place")\nrun("case-{n}.js")\n')
        found = self.ask("src/window.js")
        self.assertEqual([t for t in found["lists"]["node"][1] if re.search(r"/w\d", t)], [])
        self.assertEqual(found["shared"], {"through": ["test/help/place.js"], "tests": 21})
        self.assertEqual(len(found["lists"]["shared-node"][1]), 21)
        self.assertEqual(self.named("test/help/case-3.js"), ["test/w3.test.js"])
        self.assertEqual(self.ask("test/help/place.js")["shared"]["tests"], 21)

    def test_links_that_only_the_project_knows(self):
        self.assertNotIn("test/clock.test.js", self.named("src/dot.svg"))
        self.write("overlord/_config/affected.json", json.dumps({"inputs": {"src/*.svg": ["test/cl*.test.js"], "docs/**": ["test/none-*"]}}))
        found = self.ask("src/dot.svg")
        self.assertIn("test/clock.test.js", found["lists"]["node"][1])
        self.assertEqual(found["settings_without_test"], ["docs/**"])
        self.assertNotIn("test/clock.test.js", self.named("test/help/card.js"))
        for wrong in ('{"inputs": ["a"]}', '{"inputs": {"a": "b"}}', "[]", "{"):
            self.write("overlord/_config/affected.json", wrong)
            with self.assertRaisesRegex(ValueError, "affected.json: write"):
                self.ask("src/dot.svg")

    def test_a_test_whose_source_is_gone_is_broken(self):
        (self.root / "src/clock.js").unlink()
        (self.root / "src/window.css").unlink()
        broken = self.ask("src/clock.js", "src/window.css")["broken_tests"]
        self.assertEqual(broken, {"test/clock.test.js": "imports src/clock.js, which was deleted", "test/looks.test.js": "names src/window.css, which was deleted"})

    def test_a_test_or_helper_that_imports_what_never_was(self):
        self.write("test/help/card.js", 'require("./nowhere")\n')
        self.write("test/notes.test.js", 'require("../src/notes")\nrequire("../dist/built")\nconst text = `require("./made-up")`\n')
        self.assertEqual(self.ask("src/clock.js")["broken_tests"], {"test/help/card.js": "imports test/help/nowhere, which is missing; 1 test need it".replace("need", "needs")})

    def test_a_changed_case_that_no_test_runs(self):
        self.write("test/help/forgotten.js", "module.exports = 1\n")
        self.assertEqual(self.ask("test/help/forgotten.js")["in_no_test"], ["test/help/forgotten.js"])


class Python(App):
    FILES = {"shop/__init__.py": "", "shop/price.py": "def price(): pass\n", "shop/cart.py": "from shop.price import price\n", "schema.sql": "create table a (b int);\n",
             "tests/conftest.py": "x = 1\n", "tests/make.py": "def made(): pass\n", "tests/test_cart.py": "from shop.cart import price\n",
             "tests/test_table.py": "from pathlib import Path\ntext = Path(__file__).parent.parent / 'schema.sql'\n", "tests/test_made.py": "from make import made\nimport email.mime.text\n"}

    def test_links(self):
        self.assertEqual(self.named("schema.sql"), ["tests/test_table.py"])
        self.assertEqual((self.closest("schema.sql"), self.closest("shop/price.py")), (["tests/test_table.py"], ["tests/test_cart.py"]))
        self.assertIn("tests/test_made.py", self.named("tests/make.py"))
        self.assertEqual(len(self.named("tests/conftest.py")), 3)

    def test_broken(self):
        (self.root / "shop/price.py").unlink()
        self.write("tests/test_price.py", "from shop.price import price\n")
        self.write("tests/test_never.py", "import shop.never\n")
        self.assertEqual(self.ask("shop/price.py")["broken_tests"], {
            "tests/test_never.py": "imports shop/never, which is missing", "tests/test_price.py": "imports shop/price.py, which was deleted"})
        self.assertNotIn("broken_tests", affected.affected(self.root, "x", ["shop/cart.py"]) if not (self.root / "tests/test_never.py").unlink() and not (self.root / "tests/test_price.py").unlink() else {})


for name in {n for n in vars(App) if n.startswith("test")}:
    setattr(Python, name, None)


class OverlordItself(App):
    """A repository like Overlord's own: the product is overlord/, and the tests take their code from there."""
    HEAD = 'import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))\n'
    FILES = {
        "overlord/tooling/work.py": "import count\nPAGE = '_config/checks.json'\n", "overlord/tooling/count.py": "x = 1\n", "overlord/tooling/alone.py": "x = 1\n",
        "overlord/_config/checks.json": "{}\n", "overlord/guides/merging.md": "# Merging\n", ".opencode/plugins/guard/index.ts": "export const x = 1\n",
        "tests/test_work.py": HEAD + "import work\n", "tests/test_alone.py": HEAD + "import alone\n",
        "tests/test_links.py": 'from pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\nfound = [f for place in ("overlord", ".opencode") for f in (ROOT / place).rglob("*.md")]\n',
    }
    WHOLE = "tests/test_links.py"

    def setUp(self):
        super().setUp()
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.root, check=True, capture_output=True)

    def test_its_own_files_lead_to_their_tests(self):
        for changed, test in (("overlord/tooling/count.py", "tests/test_work.py"), ("overlord/tooling/alone.py", "tests/test_alone.py"),
                              ("overlord/_config/checks.json", "tests/test_work.py")):
            self.assertEqual(self.named(changed), sorted([self.WHOLE, test]), changed)
        self.write("README.md", "# Overlord\n")
        self.write("tests/test_links.py", (self.root / self.WHOLE).read_text(encoding="utf-8") + 'found.append(ROOT / "README.md")\n')
        for changed in ("README.md", "overlord/guides/merging.md", ".opencode/plugins/guard/index.ts"):
            self.assertEqual(self.named(changed), [self.WHOLE], changed)
        self.assertEqual(self.named("tests/test_work.py"), ["tests/test_work.py"])
        self.assertEqual(self.ask("tests/test_work.py")["commands"], [["python3", "-m", "unittest", "tests/test_work.py"]])

    def test_what_differs_from_the_last_commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        self.write("overlord/tooling/work.py", "import count, alone\n")
        (self.root / "overlord/guides/merging.md").unlink()
        changed = ["overlord/guides/merging.md", "overlord/tooling/work.py"]
        self.assertEqual(affected.changed_files(self.root), changed)
        self.assertEqual(self.named(*changed), [self.WHOLE, "tests/test_work.py"])
        self.write(".gitattributes", "/overlord export-ignore\n")
        self.assertEqual(affected.changed_files(self.root), [".gitattributes"])

    def test_a_project_that_uses_overlord_is_as_before(self):
        self.write("app.py", "x = 1\n")
        self.write("tests/test_app.py", "import app\n")
        self.write(".gitattributes", "/overlord export-ignore\n")
        self.assertEqual(self.ask("overlord/tooling/count.py").get("lists", {}), {})
        self.assertEqual(self.ask("app.py")["commands"], [["pytest", "tests/test_app.py"]])
        (self.root / ".gitattributes").unlink()
        for test in ("test_work", "test_alone"):  # nor one without the rule, whose tests do not take code from there
            (self.root / f"tests/{test}.py").unlink()
        self.assertEqual(self.ask("app.py")["commands"], [["pytest", "tests/test_app.py"]])
        self.assertEqual(self.ask("overlord/tooling/count.py").get("lists", {}), {})

    def test_this_repository(self):
        ask = lambda name: affected.affected(Path(__file__).resolve().parents[1], "", [name])["lists"]  # noqa: E731
        every = lambda name: {test for key, (_, tests) in ask(name).items() if not key.startswith("component") for test in tests}  # noqa: E731
        self.assertLessEqual({"tests/test_v07.py", "tests/test_work.py", "tests/test_update.py"}, every("overlord/tooling/renumber.py"))
        self.assertLessEqual({"tests/test_links.py", "tests/test_update.py"}, every("overlord/guides/merging.md"))
        self.assertIn("tests/test_v10.py", every(".opencode/plugins/overlord-guard/index.ts"))


for name in {n for n in vars(App) if n.startswith("test")}:
    setattr(OverlordItself, name, None)


class Lists(test_v04.V04):
    """Each list is a file, and a check runs exactly that list."""

    def setUp(self):
        super().setUp()
        self.write("overlord/_config/affected.json", '{"runners": {".py": ["python3", "-m", "unittest"]}}')
        self.write("shop/price.py", "x = 1\n")
        for n in range(45):
            self.write(f"tests/test_p{n}.py", "import sys, unittest\nsys.path.insert(0, 'shop')\nimport price\nclass A(unittest.TestCase):\n    def test_a(self):\n        pass\n")

    def ask(self, **more):
        return work.work("affected", path=self.info, **more)["affected"]

    def test_every_test_is_in_the_file_and_the_check_runs_exactly_those(self):
        found = self.ask(files=["shop/price.py"])
        closest, listed = found["lists"]
        self.assertEqual((closest["file"], closest["tests"], listed["tests"]), ("overlord/docs/affected/closest-python3.txt", 45, 45))
        names = (self.root / listed["file"]).read_text(encoding="utf-8").split()
        self.assertEqual(len(set(names)), 45)
        self.assertEqual(listed["check"], f"--command=python3 --command=-m --command=unittest --tests-from={listed['file']}")
        self.assertLess(len(json.dumps(found)), 2500)
        r = work.work("check", path=self.info, command=["python3", "-m", "unittest"], tests_from=listed["file"], files=["shop"], kind="behavior", item="M1.1.1")
        self.assertTrue(r.get("passed"), r)
        self.assertRegex(r["output"], "45 tests ran|Ran 45 tests")  # in batches, or in one
        self.assertEqual(self.full()[-1]["command"], ["python3", "-m", "unittest", *names])

    def test_several_lists_run_together_and_no_test_twice(self):
        for name, numbers in (("one.txt", (1, 2)), ("two.txt", (2, 3))):
            self.write(name, "".join(f"tests/test_p{n}.py\n" for n in numbers))
        with mock.patch.object(work, "work", return_value={}) as asked, mock.patch("sys.argv", ["work.py", "check", "--tests-from=one.txt", "--tests-from", "two.txt"]), mock.patch("builtins.print"):
            work.main()
        r = work.work("check", path=self.info, command=["python3", "-m", "unittest"], tests_from=asked.call_args.kwargs["tests_from"], files=["shop"], kind="behavior", item="M1.1.1")
        self.assertTrue(r.get("passed"), r)
        self.assertEqual(self.full()[-1]["command"], ["python3", "-m", "unittest", "tests/test_p1.py", "tests/test_p2.py", "tests/test_p3.py"])

    def test_overlords_files_are_not_the_projects(self):
        self.assertIn("workspace-relative", work.work("affected", path=self.info, files=["overlord/tooling/work.py"])["error"])

    def test_a_list_that_is_not_there_or_no_longer_true(self):
        ask = lambda file: work.work("check", path=self.info, command=["python3"], tests_from=file, files=["shop"], kind="behavior", item="M1.1.1")["error"]  # noqa: E731
        self.assertIn("no file of the project", ask("overlord/docs/affected/none.txt"))
        self.assertIn("no file of the project", ask("../x.txt"))
        listed = self.ask(files=["shop/price.py"])["lists"][0]
        (self.root / "tests/test_p3.py").unlink()
        self.assertIn("not there any more: tests/test_p3.py", ask(listed["file"]))

    def test_git_ignores_the_lists_and_names_what_was_moved(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        self.git("mv", "shop/price.py", "shop/cost.py")
        found = self.ask()
        self.assertEqual(len(found["broken_tests"]), 45)
        shown = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertNotIn("docs/affected", shown)

    def test_the_settings_are_empty_by_default(self):
        self.assertEqual(json.loads((Path(__file__).resolve().parents[1] / "overlord/_config/affected.json").read_text(encoding="utf-8")), {"runners": {}, "inputs": {}})


for name in {n for base in Lists.__mro__[1:] for n in vars(base) if n.startswith("test")}:
    setattr(Lists, name, None)

if __name__ == "__main__":
    unittest.main()
