"""Since v0.25.0 the check in 3.6 has the words of ordinary software testing. The names that projects and the app keep, and the old commands, go on working."""
import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
import roadmap  # noqa: E402
import test_v09  # noqa: E402
import test_v12  # noqa: E402
import work  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
OLD = re.compile(r"\w*hunt\w*|\bbugs?\b|\bplant\w*|security pass", re.I)
# Names that a project's files hold: roles and sections of assignments.md, limits.json, a folder that a saved step can name.
KEPT = re.compile(r"\b(?:second-|not )?hunter\b(?=[`=\"' ]| \(the tester\)|$)|\bSecond hunter\b|3\.6-hunt\b|\b(?:failed|max)_hunts\b|`hunts`|bug_hunter/")
# The app looks for the first two in the answers of `resume`. The others are read, and never said: a commit's title, a heading of before v0.25.0, an old option.
READ = ("Ask the user who hunts for bugs in module ", " refused the hunt on ", "(?:bug ?)?fix", "(?:bug hunt|quality check), failed", "--bugs")
FIELDS = {"hunt", "hunts", "hunted", "hunter", "failed hunts", "failed_hunt_rate", "not hunted by", "plant", "planted", "bug", "second_hunter", "Second hunter", "Hunt for bugs", "Do the security pass", ".planted.json"}


class Words(unittest.TestCase):
    def test_the_guides(self):
        found = []
        for file in sorted([*(REPO / "overlord").rglob("*.md"), *(REPO / "docs").rglob("*.md"), REPO / "README.md", *(REPO / ".claude").rglob("*.md"), *(REPO / ".agents").rglob("*.md")]):
            for line in file.read_text(encoding="utf-8").splitlines():
                found += [f"{file.relative_to(REPO)}: {word}" for word in OLD.findall(KEPT.sub("", line))]
        self.assertEqual(found, [])

    def test_what_the_tools_say(self):
        found = []
        for file in sorted((REPO / "overlord/tooling").glob("*.py")):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            docs = {id(node.body[0].value) for node in ast.walk(tree) if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs and node.value.strip() not in FIELDS and not any(words in node.value for words in READ):
                    found += [f"{file.name}:{node.lineno}: {word}" for word in OLD.findall(KEPT.sub("", node.value))]
        self.assertEqual(found, [])

    def test_the_access_and_data_review_says_once_what_project_it_is(self):
        said = test_v12.SecurityAndRisk.position(self, "Passwords")[2]
        self.assertTrue(said.startswith("Do the access and data review of module M1, which names “Passwords”: this is the project that the user works on with Overlord, and this review is a step of its workflow."), said)
        self.assertEqual(said.count("that the user works on"), 1)
        self.assertIn("Write overlord/docs/security/M1.md: what the module trusts", said)
        self.assertNotRegex(said, roadmap.ASKING)

    def test_nothing_claims_to_know_whose_project_it_is(self):
        """It can be a client's, a fork or a team's, and nobody has to have asked for the check."""
        for name in ("3_development_loop/6_validate_module/quality/skills.md", "3_development_loop/6_validate_module/review/skills.md", "tooling/roadmap.py", "tooling/work.py"):
            self.assertNotRegex((REPO / "overlord" / name).read_text(encoding="utf-8"), r"user's own (?:project|code)|belongs to the user|asked for this (?:check|review)|on their computer", name)

    BOARD = test_v12.SecurityAndRisk.BOARD


class OldNames(test_v09.Fixing):
    features = test_v09.Hunt.features

    def setUp(self):
        super().setUp()
        self.features()

    def cli(self, *words):
        return json.loads(self.said(*words))

    def said(self, *words):
        return subprocess.run([sys.executable, "-B", "overlord/tooling/work.py", *words], cwd=self.root, capture_output=True, text=True, encoding="utf-8").stdout

    def test_the_commands(self):
        new, old = self.cli("quality", "--id=M1"), self.cli("hunt", "--id=M1")
        self.assertEqual((new, new["reviewer"]["read"]), (old, "overlord/3_development_loop/6_validate_module/quality/skills.md"))
        self.write("shop.py", "limit = 3\n")
        self.write("test_shop.py", "import shop\nassert shop.limit == 3\n")
        self.write("changes.json", json.dumps([{"file": "shop.py", "old": "3", "new": "4", "name": "limit"}, {"file": "shop.py", "old": "limit", "new": "more = limit", "name": "more"}]))
        command = ("--command=python3", "--command=test_shop.py")
        for words, answer, one in ((("mutate", "--changes=changes.json"), "mutated", "change"), (("plant", "--bugs", "changes.json"), "planted", "bug")):
            found = self.cli(*words, *command)[answer]
            self.assertEqual(([name[one] for name in found["caught"]], found["survived"]), (["limit"], ["more"]))
        self.assertNotIn("error", self.cli("hunt", "--id=M1", "--outcome=passed", "--markdown=Nothing."))
        self.assertIn(": quality check, passed\n", self.log("reviews/M1.md"))
        said = self.said("--help")
        self.assertEqual(OLD.findall(KEPT.sub("", said)), [])
        self.assertIn("mutate", said)

    def test_assign_takes_both(self):
        for tester, second, section in (("hunter", "second-hunter", "3.6-hunt"), ("tester", "second-tester", "3.6-quality")):
            work.work("assign", path=self.info, owners=["preset=standard-claude", "second-hunter=none"], approvals=["3.6-hunt=user"])
            said = work.work("assign", path=self.info, owners=[f"{tester}=opencode gpt-6.2-sol max", f"{second}=opencode opus high"], approvals=[f"{section}=auto"])
            table = (self.root / "overlord/_config/assignments.md").read_text(encoding="utf-8")
            self.assertEqual((said["assignments"]["3.6-hunt"]["model"], said["assignments"]["3.6-hunt"]["approval"], said["second_hunter"]["model"]), ("gpt-6.2-sol", "auto", "opus"))
            self.assertIn("| `hunter` | 3.6 quality check, 4.1 | opencode | gpt-6.2-sol max |", table)
            self.assertIn("\nSecond hunter: opencode opus high\n", table)

    def test_a_step_that_an_older_version_saved(self):
        for action in ("Hunt for bugs in module M1: run work.py hunt --id M1", "Do the security pass of module M1, which names “data”: write"):
            self.assertEqual(assignments.key_for("3.6", action), "3.6-hunt")


if __name__ == "__main__":
    unittest.main()
