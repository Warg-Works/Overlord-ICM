"""Updating a project that has an older Overlord."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import update  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


class Update(unittest.TestCase):
    """The new version is a copy of this repository with a small history of its own, the old one its first commit."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.new, self.project = base / "new", base / "project"
        for place in ("overlord", ".claude"):
            shutil.copytree(REPO / place, self.new / place, ignore=shutil.ignore_patterns("__pycache__"))
        agent, notify = self.new / "overlord/agent.md", self.new / "overlord/tooling/notify.py"
        text, code = agent.read_text(encoding="utf-8"), notify.read_bytes()
        self.version = "v" + ".".join(map(str, update.version(REPO)))
        agent.write_text(text.replace(f"Overlord {self.version}", "Overlord v0.5.0"), encoding="utf-8")
        (self.new / "overlord/tooling/old_tool.py").write_text("old = 1\n", encoding="utf-8")
        notify.unlink()
        self.git(self.new, "init", "-q")
        self.save(self.new)
        for place in ("overlord", ".claude"):
            shutil.copytree(self.new / place, self.project / place)
        self.git(self.project, "init", "-q")
        self.save(self.project)
        agent.write_text(text, encoding="utf-8")
        (self.new / "overlord/tooling/old_tool.py").unlink()
        notify.write_bytes(code)
        self.save(self.new)

    def git(self, where, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *args],
                              cwd=where, check=True, capture_output=True, text=True, encoding="utf-8").stdout

    def save(self, where):
        self.git(where, "add", "-A")
        self.git(where, "commit", "-qm", "x")

    def put(self, name, text):
        (self.project / name).write_bytes(text.encode("utf-8"))

    def read(self, name):
        return (self.project / name).read_bytes().decode("utf-8")

    def run_update(self, **more):
        return update.update(self.new, self.project, **more)

    def test_new_workflow_and_untouched_project(self):
        own = {
            "overlord/docs/roadmap.md": "# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] 0.1 M1 Mine | depends: none\n",
            "overlord/_config/checks.json": '{"max_timeout_seconds": 1200}',
            "overlord/_config/assignments.md": self.read("overlord/_config/assignments.md").replace("| any |", "| codex |"),
            "overlord/docs/session-notes.md": "mine",
            "overlord/tooling/info.md": self.read("overlord/tooling/info.md").replace("- Project Name:", "- Project Name: Mine"),
        }
        for name, text in own.items():
            self.put(name, text)
        self.put("overlord/_config/principles.md", self.read("overlord/_config/principles.md") + "\n- The renderer is a plugin.\n")
        (self.project / "overlord/_config/notifications.json").unlink()
        self.put("overlord/tooling/agent_helper.py", "mine = 1\n")
        self.put("overlord/agent.md", self.read("overlord/agent.md").replace("\r\n", "\n").replace("\n", "\r\n"))  # a Windows checkout is no change
        (self.project / "overlord/docs/map").mkdir(exist_ok=True)
        self.put("overlord/docs/map/index.html", "old page")
        self.git(self.project, "add", "-f", "overlord/docs/map/index.html")
        self.save(self.project)

        preview = self.run_update(dry=True)
        self.assertEqual((preview["status"], preview["from"], preview["to"]), ("Preview", "v0.5.0", self.version), preview)
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")
        r = self.run_update()
        self.assertEqual((r["status"], r["problems"]), ("Updated", []), r)
        self.assertIn(self.version, self.read("overlord/agent.md"))
        self.assertIn("standard specification", r["offer"])
        self.assertEqual(r["remove"], ["overlord/tooling/old_tool.py"])
        self.assertFalse((self.project / "overlord/tooling/old_tool.py").exists())
        self.assertEqual(r["own_files"], ["overlord/tooling/agent_helper.py"])
        self.assertTrue((self.project / "overlord/tooling/agent_helper.py").is_file())
        self.assertEqual(set(r["added"]), {"overlord/tooling/notify.py", "overlord/_config/notifications.json"})
        self.assertEqual(r["out_of_git"], ["overlord/docs/map/index.html"])
        for name, text in own.items():
            self.assertEqual(self.read(name), text, name)
        self.assertIn("The renderer is a plugin.", self.read("overlord/_config/principles.md"))
        self.assertFalse((self.project / ".opencode").exists())
        self.save(self.project)
        again = self.run_update()
        self.assertEqual((again["status"], again["replaced"], again.get("added")), ("Updated", [], None))

    def test_changed_workflow_files_stop_it(self):
        self.put("overlord/agent.md", self.read("overlord/agent.md") + "\nAlways sing.\n")
        self.save(self.project)
        r = self.run_update()
        self.assertEqual((r["status"], r["changed_here"]), ("Blocked", ["overlord/agent.md"]))
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")
        self.assertEqual(self.run_update(replace=True)["status"], "Updated")
        self.assertNotIn("Always sing.", self.read("overlord/agent.md"))

    def test_refusals(self):
        self.put("overlord/agent.md", self.read("overlord/agent.md") + " ")
        with self.assertRaisesRegex(ValueError, "Commit these changes"):
            self.run_update(replace=True)
        self.put("overlord/agent.md", self.read("overlord/agent.md").replace("v0.5.0", "v9.0.0"))
        with self.assertRaisesRegex(ValueError, "newer"):
            self.run_update()
        with self.assertRaisesRegex(ValueError, "no Overlord"):
            update.update(self.new, self.new / "overlord")
        with self.assertRaisesRegex(ValueError, "not from the project"):
            update.update(self.new, self.new)

    def test_a_copy_without_history_knows_the_old_files(self):
        ids = {line.split()[0] for line in self.git(self.new, "cat-file", "--batch-all-objects", "--batch-check").splitlines() if " blob " in line}
        copy = self.new.parent / "copy"
        shutil.copytree(self.new, copy, ignore=shutil.ignore_patterns(".git"))
        (copy / "originals.txt").write_text("\n".join(sorted(ids)), encoding="utf-8")
        self.assertEqual(update.update(copy, self.project, dry=True), self.run_update(dry=True))
        (copy / "originals.txt").write_text("", encoding="utf-8")
        self.assertEqual(update.update(copy, self.project, dry=True)["status"], "Blocked")

    def test_install_into_a_folder(self):
        folder = self.new.parent / "fresh project"
        folder.mkdir()
        (folder / "main.py").write_text("mine", encoding="utf-8")
        preview = update.install(REPO, folder, tools=["codex"], dry=True)
        self.assertEqual([f.name for f in folder.iterdir()], ["main.py"])
        done = update.install(REPO, folder, tools=["codex"])
        self.assertEqual((done["added"], done["status"]), (preview["added"], "Installed"))
        self.assertTrue((folder / ".agents/skills/overlord/SKILL.md").is_file())
        self.assertFalse((folder / ".claude").exists() or (folder / ".opencode").exists())
        self.assertEqual((folder / "main.py").read_text(encoding="utf-8"), "mine")
        said = subprocess.run([sys.executable, "overlord/tooling/work.py", "resume"], cwd=folder, capture_output=True, text=True, encoding="utf-8")
        self.assertIn('"step":"1.1"', said.stdout)
        with self.assertRaisesRegex(ValueError, "already"):
            update.install(REPO, folder)

    def test_install_replaces_nothing(self):
        folder = self.new.parent / "other"
        (folder / ".claude/agents").mkdir(parents=True)
        (folder / ".claude/agents/overlord.md").write_text("mine", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not replaced: .claude/agents/overlord.md"):
            update.install(REPO, folder)
        self.assertFalse((folder / "overlord").exists())
        with self.assertRaisesRegex(ValueError, "Unknown tool"):
            update.install(REPO, folder, tools=["vim"])

    def test_fetch_from_a_git_address(self):
        info = self.project / "overlord/tooling/info.md"
        r = update.fetch(info, self.new.as_uri(), dry=True)
        self.assertEqual(r["status"], "Preview", r)
        self.assertIn("Cannot get", update.fetch(info, (self.new / "none").as_uri())["error"])
        self.assertIn("needs v0.6", update.fetch(info, str(self.new / "overlord"))["error"])


if __name__ == "__main__":
    unittest.main()
