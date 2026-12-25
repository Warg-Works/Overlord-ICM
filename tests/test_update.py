"""Updating a project that has an older Overlord."""
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_merging  # noqa: E402
import durable  # noqa: E402
import update  # noqa: E402
import work  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


class Update(unittest.TestCase):
    """The new version is a copy of this repository with a small history of its own, the old one its first commit."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.new, self.project = base / "new", base / "project"
        for place in ("overlord", ".claude"):
            shutil.copytree(REPO / place, self.new / place, ignore=shutil.ignore_patterns("__pycache__", ".local"))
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
        (self.new / update.SHIPPED).write_text("\n".join(update.shipped(self.new)) + "\n", encoding="utf-8")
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

    def test_what_python_keeps_of_the_tools_stays_out_of_git(self):
        (self.project / "overlord/tooling/.gitignore").unlink()
        for name in ("overlord/tooling/__pycache__", "overlord/tooling/readers/__pycache__"):
            (self.project / name).mkdir()
            self.put(f"{name}/a.cpython-314.pyc", "x")
        self.git(self.project, "add", "-f", "overlord")
        self.save(self.project)
        r = self.run_update()
        self.assertEqual(r["out_of_git"], ["overlord/tooling/__pycache__/a.cpython-314.pyc", "overlord/tooling/readers/__pycache__/a.cpython-314.pyc"])
        self.assertTrue((self.project / r["out_of_git"][0]).is_file())
        self.assertNotIn(".pyc", self.git(self.project, "ls-files") + self.git(self.project, "status", "--porcelain", "--untracked-files=all"))

    def test_new_workflow_and_untouched_project(self):
        own = {
            "overlord/docs/roadmap.md": "# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] 0.1 M1 Mine | depends: none\n\n### [ ] 0.2 M2 Yours | owns: b\n",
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

        self.assertNotIn("depends", preview := self.run_update(dry=True))
        self.assertEqual((preview["status"], preview["from"], preview["to"]), ("Preview", "v0.5.0", self.version), preview)
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")
        r = self.run_update()
        self.assertEqual((r["status"], r["problems"]), ("Updated", []), r)
        self.assertIn(self.version, self.read("overlord/agent.md"))
        self.assertIn("standard specification", r["offer"])
        self.assertTrue(r["depends"].startswith("In the roadmap M2 has no “depends:”, which counts as none"), r["depends"])
        self.assertTrue(r["roles"].startswith("A step of another role is now for another session, also with the same model"), r["roles"])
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
        self.assertEqual(self.git(self.project, "log", "-1", "--format=%h %s"), f"{r['committed']} Update Overlord to {self.version}\n")
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")  # the update is committed, and nothing else
        again = self.run_update()
        self.assertEqual((again["status"], again["replaced"], again.get("added"), again.get("roles")), ("Updated", [], None, None))
        self.assertEqual((again["not_committed"], "commit" in again["next_action"]), ("nothing changed: the project has this version already", False))

    def test_the_roadmap_gets_the_new_explanation_and_keeps_the_rest(self):
        old = "<!--\nWork has names: as before v0.13.\n-->"
        for changed in (False, True):
            with self.subTest(changed=changed):
                board = f"# Roadmap\n\nVersion: 0.3.6.2\n\n{old}\n\n### [x] M1 A | depends: none | version: 0.3.6.0\n".replace("\n", "\r\n")
                self.put("overlord/docs/roadmap.md", board)
                self.save(self.project)
                if changed:
                    self.put("overlord/docs/roadmap.md", board + "## Backlog\r\n")  # work in progress is left alone
                self.run_update()
                now = self.read("overlord/docs/roadmap.md")
                if changed:
                    self.assertEqual(now, board + "## Backlog\r\n")
                    continue
                self.assertNotIn(old.replace("\n", "\r\n"), now)
                self.assertIn("Semantic Versioning", now)
                self.assertTrue(now.startswith("# Roadmap\r\n\r\nVersion: 0.3.6.2\r\n\r\n<!--\r\nWork has names:") and now.endswith("-->\r\n\r\n### [x] M1 A | depends: none | version: 0.3.6.0\r\n"), now)
                self.assertNotIn("\r\r", now)  # a Windows checkout keeps its line ends
                self.assertEqual(self.git(self.project, "status", "--porcelain"), "")

    def test_the_update_commits_only_its_own_files(self):
        self.put("app.py", "one = 1\n")
        self.put("notes.txt", "mine\n")
        self.save(self.project)
        self.put("app.py", "one = 2\n")
        self.git(self.project, "add", "app.py")  # staged by the user
        self.put("notes.txt", "still mine\n")  # changed, not staged
        r = self.run_update()
        shown = self.git(self.project, "show", "--name-only", "--format=", "HEAD").split()
        self.assertIn("overlord/agent.md", shown)
        self.assertFalse({"app.py", "notes.txt"} & set(shown), shown)
        left = [line for line in self.git(self.project, "status", "--porcelain").splitlines() if not line[3:].startswith("overlord/")]
        self.assertEqual(sorted(left), [" M notes.txt", "M  app.py"], r)  # the map of the new code is no part of the update

    def test_changed_workflow_files_stop_it(self):
        self.put("overlord/agent.md", self.read("overlord/agent.md") + "\nAlways sing.\n")
        self.save(self.project)
        r = self.run_update()
        self.assertEqual((r["status"], r["changed_here"]), ("Blocked", ["overlord/agent.md"]))
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")
        self.assertEqual(self.run_update(replace=True)["status"], "Updated")
        self.assertNotIn("Always sing.", self.read("overlord/agent.md"))

    def test_what_a_project_changed_in_the_old_guide_of_the_check_belongs_in_the_new_one(self):
        data = b"# 3.6 as it was\n"
        (self.project / update.OLD_CHECK).parent.mkdir()
        self.put(update.OLD_CHECK, data.decode() + "\nAlso listen to it.\n")
        self.save(self.project)
        with (self.new / update.SHIPPED).open("a", encoding="utf-8") as listed:
            listed.write(f"{update._blob(data)} {update.OLD_CHECK}\n")
        for r in (self.run_update(dry=True), self.run_update()):
            self.assertEqual((r["own_files"], r["no_longer_used"]), ([update.OLD_CHECK], f"{update.OLD_CHECK}: this project changed it, and its additions belong in {update.CHECK} now. Tell the user, and delete it when the user agrees."))
        self.assertIn("Also listen to it.", self.read(update.OLD_CHECK))
        self.put(update.OLD_CHECK, data.decode())
        self.save(self.project)
        r = self.run_update()
        self.assertEqual((r["remove"], "no_longer_used" in r), ([update.OLD_CHECK], False))
        self.assertTrue((self.project / update.CHECK).is_file())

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

    def newer(self, number):
        """One more release of the new version."""
        agent = self.new / "overlord/agent.md"
        agent.write_text(agent.read_text(encoding="utf-8").replace("v" + ".".join(map(str, update.version(self.new))), number), encoding="utf-8")
        self.save(self.new)
        (self.new / update.SHIPPED).write_text("\n".join(update.shipped(self.new)) + "\n", encoding="utf-8")
        self.save(self.new)

    def test_an_update_that_nobody_committed_does_not_stop_the_next_one(self):
        (self.project / "overlord/_config/notifications.json").unlink()
        (self.project / "overlord/docs/map").mkdir(exist_ok=True)
        self.put("overlord/docs/map/index.html", "old page")
        self.git(self.project, "add", "-f", "overlord/docs/map/index.html")
        self.put(".gitattributes", "*.png binary\n")
        self.put("overlord/_config/principles.md", self.read("overlord/_config/principles.md").replace("# ", "# Older ", 1) + "\n- Mine.\n")
        (self.new / update.SHIPPED).write_text((self.new / update.SHIPPED).read_text(encoding="utf-8") + "".join(
            f"{update._blob(update._with_exceptions(self.read(update.PRINCIPLES).replace(chr(13), ''), (self.new / update.PRINCIPLES).read_text(encoding='utf-8')).encode())} {update.PRINCIPLES}\n"), encoding="utf-8")
        self.save(self.new)
        self.save(self.project)
        hook = self.project / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        first = self.run_update()
        self.assertIn("not_committed", first)
        self.assertNotIn("Older", self.read(update.PRINCIPLES))
        hook.unlink()
        self.newer("v98.0.0")
        done = self.run_update()
        self.assertIn("committed", done)
        self.assertEqual(self.git(self.project, "status", "--porcelain"), "")  # the commit holds both
        self.assertIn("- Mine.", self.read(update.PRINCIPLES))

    def test_the_same_update_again_commits_what_the_first_could_not(self):
        hook = self.project / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        self.assertIn("not_committed", self.run_update())
        hook.unlink()
        self.put("overlord/tooling/my_helper.py", "mine = 1\n")
        self.put("overlord/docs/roadmap.md", "# Roadmap\n\nVersion: 0.0.0.0\n")
        self.assertIn("committed", self.run_update())
        self.assertEqual(self.git(self.project, "status", "--porcelain").splitlines(), [" M overlord/docs/roadmap.md", "?? overlord/tooling/my_helper.py"])

    def test_what_the_user_changed_still_stops_it(self):
        self.put(".gitattributes", "*.png binary\n")
        self.save(self.project)
        self.put(".gitattributes", "*.png binary\n*.txt text\n")
        with self.assertRaisesRegex(ValueError, r"(?s)Commit these changes.*\.gitattributes"):
            self.run_update()
        self.git(self.project, "checkout", "--", ".")
        (self.project / "overlord/tooling/lean.py").unlink()
        with self.assertRaisesRegex(ValueError, "lean.py"):
            self.run_update()

    def test_files_that_git_never_holds_do_not_keep_the_records(self):
        self.put("overlord/docs/.gitignore", "/status.html\n/map/index.html\n")
        self.put("app.py", "def one():\n    return 1\n")
        self.save(self.project)
        self.assertIn("committed", self.run_update())  # its map changes graph.md and the pages
        self.assertIn("overlord:map", self.read("overlord/tooling/graph.md"))
        self.put("overlord/docs/.gitignore", self.read("overlord/docs/.gitignore") + "/time.md\n/step-brief.md\n/pipeline-state.json\n")
        for name in ("time.md", "step-brief.md", "pipeline-state.json", "status.html"):
            self.put(f"overlord/docs/{name}", "x\n")
        self.put("overlord/docs/map/by-hand.md", "mine\n")
        self.assertRegex(update.uninstall(self.new, self.project, records=True)["error"], r"no copy of overlord/docs/map/by-hand\.md, so")
        (self.project / "overlord/docs/map/by-hand.md").unlink()
        self.assertEqual(update.uninstall(self.new, self.project, records=True)["status"], "Removed")

    def test_what_overlord_made_in_the_source_is_not_installed(self):
        for name in ("time.md", "affected/pytest.txt"):
            (self.new / "overlord/docs" / name).parent.mkdir(exist_ok=True)
            (self.new / "overlord/docs" / name).write_text("x\n", encoding="utf-8")
        added = self.run_update(dry=True)["added"] + update.install(self.new, self.new.parent / "empty")["added"]
        self.assertFalse([name for name in added if "affected" in name and "docs" in name or "time.md" in name])

    def test_only_the_list_knows_overlords_files(self):
        copy = self.new.parent / "copy"  # as Overlord Desktop bundles it: no history, and an originals.txt that is no longer read
        shutil.copytree(self.new, copy, ignore=shutil.ignore_patterns(".git"))
        (copy / "originals.txt").write_text("", encoding="utf-8")
        self.assertEqual(update.update(copy, self.project, dry=True), self.run_update(dry=True))
        listed = self.new / update.SHIPPED
        listed.write_text("".join(line for line in listed.read_text(encoding="utf-8").splitlines(True) if "old_tool" not in line), encoding="utf-8")
        self.assertEqual(self.run_update(dry=True)["own_files"], ["overlord/tooling/old_tool.py"])

    def test_install_into_a_folder(self):
        folder = self.new.parent / "fresh project"
        folder.mkdir()
        (folder / "main.py").write_text("mine", encoding="utf-8")
        preview = update.install(REPO, folder, tools=["codex"], dry=True)
        self.assertEqual(preview["also_changed"], [".gitignore"])
        self.assertEqual([f.name for f in folder.iterdir()], ["main.py"])
        done = update.install(REPO, folder, tools=["codex"])
        self.assertEqual(done["also_changed"], [".gitignore"])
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

    def test_releases_come_without_it(self):
        self.put(".gitattributes", "*.png binary\r\n")
        self.put("app.py", "print(1)\n")
        self.save(self.project)
        self.assertEqual([self.run_update(dry=True)["also_changed"], self.run_update()["also_changed"]], 2 * [[".gitattributes"]])
        first = self.read(".gitattributes")
        self.assertTrue(first.startswith("*.png binary\r\n\r\n# Overlord helps"), first)
        self.save(self.project)
        self.run_update()
        self.assertEqual(self.read(".gitattributes"), first)
        self.put(".gitattributes", first.replace("*.png binary", "*.png binary\r\n*.jpg binary"))
        self.assertEqual(self.run_update()["status"], "Updated")  # open changes of the user do not matter here
        self.put(".gitattributes", first)
        with zipfile.ZipFile(io.BytesIO(subprocess.run(["git", "archive", "--format=zip", "HEAD"], cwd=self.project, check=True, capture_output=True).stdout)) as packed:
            self.assertEqual({name for name in packed.namelist() if "verlord" in name}, set())
            self.assertIn("app.py", packed.namelist())
        self.assertNotIn("also_changed", update.uninstall(self.new, self.project, force=True, dry=True))  # the records stay, and so do the lines
        for dry in (True, False):
            self.assertEqual(update.uninstall(self.new, self.project, records=True, force=True, dry=dry)["also_changed"], [".gitattributes"])
        self.assertEqual(self.read(".gitattributes"), "*.png binary\r\n")

    def test_take_it_out_again(self):
        out = lambda **more: update.uninstall(self.new, self.project, **more)  # noqa: E731
        self.put("overlord/docs/roadmap.md", "# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 Mine | depends: none\n")
        self.put("overlord/tooling/my_helper.py", "mine = 1\n")
        self.put("app.py", "print(1)  # planned with Overlord\n")
        for folder in ("docs", "overlord/tooling/__pycache__", ".opencode/skills"):  # the last one stays empty after an update from v0.8
            (self.project / folder).mkdir(exist_ok=True, parents=True)
        self.put("overlord/tooling/__pycache__/work.cpython-314.pyc", "x")
        self.put("docs/specification.md", "# Mine\n")
        self.save(self.project)
        before = self.git(self.project, "status", "--porcelain")
        look = out(dry=True)
        self.assertEqual((look["status"], self.git(self.project, "status", "--porcelain")), ("Preview", before))
        self.put("overlord/docs/roadmap.md", self.read("overlord/docs/roadmap.md") + "\nNew.\n")
        self.assertIn("Commit it first", out(records=True)["error"])
        self.assertTrue((self.project / "overlord/agent.md").is_file())
        self.save(self.project)
        done = out()
        self.assertEqual(done["status"], "Removed", done)
        self.assertEqual(done["own_files"], ["overlord/tooling/my_helper.py"])
        self.assertIn("overlord/docs/roadmap.md", done["records_kept"])
        self.assertEqual(done["still_mentioned_in"], ["app.py"])
        for name, there in (("overlord/agent.md", False), ("overlord/tooling/work.py", False), (".claude", False), (".opencode", False), ("overlord/tooling/__pycache__", False),
                            ("overlord/docs/roadmap.md", True), ("overlord/tooling/my_helper.py", True), ("docs/specification.md", True), ("app.py", True)):
            self.assertEqual((self.project / name).exists(), there, name)
        self.git(self.project, "checkout", "--", ".")  # git brings all of it back
        self.assertTrue((self.project / "overlord/tooling/work.py").is_file())
        self.put("overlord/agent.md", "mine\n")
        self.assertEqual(out(dry=True)["changed_here"], ["overlord/agent.md"])
        self.assertEqual(out(records=True, force=True)["left"], ["overlord/tooling/my_helper.py"])  # never, also not with force
        self.assertTrue((self.project / "docs/specification.md").is_file())
        with self.assertRaisesRegex(ValueError, "no Overlord"):
            out()
        with self.assertRaisesRegex(ValueError, "another copy"):
            update.uninstall(self.new, self.new)

    def test_a_copy_inside_of_somebodys_repository(self):
        tools = self.project / "tools/overlord-copy"
        shutil.copytree(self.new, tools, ignore=shutil.ignore_patterns(".git"))
        self.put("overlord/tooling/my_helper.py", "mine = 1\n")
        self.put("overlord/docs/roadmap.md", "# Mine\n")
        self.save(self.project)
        looked = update.uninstall(tools, self.project, dry=True)
        self.assertEqual(looked["own_files"], ["overlord/tooling/my_helper.py"])
        self.assertIn("overlord/docs/roadmap.md", looked["records_kept"])
        self.assertTrue({"overlord/agent.md", "overlord/tooling/old_tool.py"} <= set(looked["remove"]))  # older files: the copy has the list

    def test_links_and_open_files(self):
        outside = self.project.parent / "outside"
        (outside / "__pycache__").mkdir(parents=True)
        (outside / "__pycache__/x.pyc").write_text("x", encoding="utf-8")
        (outside / "empty").mkdir()
        link = self.project / "overlord/tooling/elsewhere"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
        real, held = Path.unlink, self.project / "overlord/tooling/work.py"

        def unlink(file, *args, **more):
            if file == held:
                raise PermissionError(13, "in use")
            return real(file, *args, **more)
        with mock.patch.object(Path, "unlink", unlink):
            self.assertEqual(update.uninstall(self.new, self.project)["stuck"], ["overlord/tooling/work.py"])
        self.assertEqual(update.uninstall(self.new, self.project)["status"], "Removed")
        self.assertFalse(held.exists())
        self.assertTrue((outside / "__pycache__/x.pyc").is_file() and (outside / "empty").is_dir())
        link.rmdir() if os.name == "nt" else link.unlink()

    def test_a_copied_helper_under_another_name_is_the_users(self):
        for name in ("my_lean.py", "my_old.py"):
            self.put(f"overlord/tooling/{name}", self.read("overlord/tooling/lean.py" if name == "my_lean.py" else "overlord/tooling/old_tool.py"))
        mine = ["overlord/tooling/my_lean.py", "overlord/tooling/my_old.py"]
        looked = update.uninstall(self.new, self.project, dry=True)
        self.assertEqual(looked["own_files"], mine)
        self.assertIn("overlord/tooling/old_tool.py", looked["remove"])  # a name that Overlord gave up
        self.save(self.project)
        done = self.run_update()
        self.assertEqual((done["own_files"], done["remove"]), (mine, ["overlord/tooling/old_tool.py"]))

    def test_no_other_command_writes_while_it_removes(self):
        from intake import _lock
        with _lock(self.project / "overlord/tooling/info.md"):
            with self.assertRaises(BlockingIOError):
                update.uninstall(self.new, self.project, dry=True)

    def test_a_file_with_the_words_of_another_one_is_changed(self):
        self.put("overlord/tooling/lean.py", self.read("overlord/tooling/old_tool.py"))
        self.save(self.project)
        self.assertEqual(update.uninstall(self.new, self.project, dry=True)["changed_here"], ["overlord/tooling/lean.py"])
        self.assertEqual(self.run_update()["changed_here"], ["overlord/tooling/lean.py"])

    def test_without_git_it_asks_first(self):
        folder = self.new.parent / "plain"
        update.install(self.new, folder, in_git=True)
        (folder / "app.py").write_text("print(1)", encoding="utf-8")
        (folder / "overlord/docs/session-notes.md").write_text("mine", encoding="utf-8")
        self.assertEqual(update.uninstall(self.new, folder, records=True)["status"], "Blocked")
        self.assertTrue((folder / "overlord/agent.md").is_file())
        self.git(folder, "init", "-q")
        self.git(folder, "add", "-A")  # only staged
        self.assertEqual(update.uninstall(self.new, folder, records=True)["status"], "Blocked")
        self.save(folder)
        self.git(folder, "update-index", "--skip-worktree", "overlord/docs/session-notes.md")
        (folder / "overlord/docs/session-notes.md").write_text("mine, newer", encoding="utf-8")
        self.assertIn("session-notes", update.uninstall(self.new, folder, records=True)["error"])
        shutil.rmtree(folder / ".git", onexc=lambda act, name, _: (os.chmod(name, 0o700), act(name))) if sys.version_info >= (3, 12) else self.skipTest("rmtree of git's files")
        self.assertEqual(update.uninstall(self.new, folder, records=True, force=True)["status"], "Removed")
        self.assertEqual([f.name for f in folder.iterdir()], ["app.py"])

    def test_fetch_from_a_git_address(self):
        info = self.project / "overlord/tooling/info.md"
        r = update.fetch(info, self.new.as_uri(), dry=True)
        self.assertEqual(r["status"], "Preview", r)
        self.assertIn("Cannot get", update.fetch(info, (self.new / "none").as_uri())["error"])
        self.assertIn("needs v0.6", update.fetch(info, str(self.new / "overlord"))["error"])


class AskedFor(test_merging.PlanOnDev):
    """The user asks for an update while modules are built. None of them gets another Overlord under its hands, and the next ones begin with it."""

    def setUp(self):
        super().setUp()
        self.new = self.base / "new"
        shutil.copytree(self.dev / "overlord", self.new / "overlord", ignore=shutil.ignore_patterns(".local"))
        agent = self.new / "overlord/agent.md"
        agent.write_text(re.sub(r"Overlord v[\d.]+", "Overlord v9.9.9", agent.read_text(encoding="utf-8")), encoding="utf-8")
        names = [name for name in update._listed(self.dev, "overlord") if update.OWNED.fullmatch(name)]
        self.write(self.new, update.SHIPPED, "".join(f"{update._blob(update._text((self.dev / name).read_bytes()))} {name}\n" for name in names))

    def update(self, root, *args):
        with mock.patch.object(work, "INFO_PATH", root / "overlord/tooling/info.md"), mock.patch.object(sys, "argv", ["work.py", "update", *args]), \
                mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="utf-8")) as said:
            work.main()
            said.seek(0)
            return json.loads(said.read())

    def has(self, root):
        return update.version(root) == (9, 9, 9)

    def alone(self):
        """One module after the other, each on its branch in the project's own folder."""
        self.write(self.dev, "overlord/_config/branches.json", "{}")
        self.write(self.dev, "overlord/docs/roadmap.md", re.sub(r" \| owns: [^\n]*", "", self.board))
        self.commit(self.dev, "One after the other")
        self.git(self.dev, "switch", "-q", "-c", "m1-one")
        self.places["M1"] = self.dev

    def test_one_module_after_the_other(self):
        self.alone()
        asked = self.update(self.dev, "--source", str(self.new))
        self.assertEqual((asked["status"], self.has(self.dev)), ("Waits", False), asked)
        self.assertIn("M1 is being built here", asked["next_action"])
        self.assertNotIn("update_due", r := self.ok("resume", self.dev))
        self.assertIn("M1.1.1", r["next_action"])
        self.build("M1")
        self.finish("M1")
        r = self.ok("resume", self.dev)
        self.assertIn("`git switch dev`", r["update_due"])
        self.assertEqual((r["next_action"].count(r["update_due"]), r.get("branch")), (1, None))
        self.assertEqual((self.update(self.dev), self.has(self.dev)), ({"status": "Waits", "next_action": r["update_due"]}, False))  # its commit would not reach dev from this branch
        self.git(self.dev, "switch", "-q", "dev")
        self.git(self.dev, "merge", "-q", "--no-edit", "m1-one")
        r = self.ok("resume", self.dev)
        self.assertNotIn("git switch", r["update_due"])
        self.assertIn("work.py update", r["next_action"])
        done = self.update(self.dev)  # from where the user said
        self.assertEqual((done["status"], done["to"], self.has(self.dev)), ("Updated", "v9.9.9", True), done)
        self.assertEqual(self.git(self.dev, "log", "-1", "--format=%s"), "Update Overlord to v9.9.9\n")
        self.assertNotIn("update_due", r := self.ok("resume", self.dev))
        self.assertIn("M2 gets its own branch", r["branch"])

    def leads(self, root=None):
        """Do what `resume` says of the update, word for word, and it is done."""
        due, at = self.ok("resume", root or self.dev)["update_due"], root or self.dev
        self.assertEqual(self.update(at)["next_action"], due) if "Run `" not in due else None  # both say the same
        for command in re.findall(r"`(git [^`]+)`", due):
            self.git(at, *command.split()[1:])
        at = next((Path(place) for place in re.findall(r"Open ([^,]+), where", due)), at)
        self.assertIn("run `python3 overlord/tooling/work.py update`", due.replace("Run", "run"))
        done = self.update(at)
        self.assertEqual((done["status"], self.has(at), self.git(at, "branch", "--show-current")), ("Updated", True, "dev\n"), (due, done))
        self.assertEqual(self.git(at, "log", "-1", "--format=%s", "dev"), "Update Overlord to v9.9.9\n")
        for place in {at, root or self.dev}:
            self.assertNotIn("update_due", self.ok("resume", place))
        return due

    def serve(self):
        server = self.base / "server.git"
        self.git(self.base, "init", "-q", "--bare", str(server))
        self.git(self.dev, "remote", "add", "origin", str(server))
        self.git(self.dev, "push", "-q", "origin", "main", "dev")

    def signed_off(self, server=False):
        """M1 is finished on its branch, and waits for the user's word to its merge, as the settings are from the start."""
        self.alone()
        if server:
            self.serve()
        self.build("M1")
        self.finish("M1")
        self.assertIn("m2-two dev", self.ok("resume", self.dev)["branch"])  # M2 depends on nothing
        self.assertEqual(self.update(self.dev, "--source", str(self.new))["status"], "Waits")

    def test_a_finished_module_that_is_not_merged_holds_no_update(self):
        for server in (False, True):
            with self.subTest(server=server):
                self.signed_off(server)
                due = self.leads()
                self.assertEqual((due.count("`git "), "`git switch dev`" in due), (1, True))
                self.follow(self.advice())
                self.assertEqual((self.git(self.dev, "branch", "--show-current"), self.has(self.dev)), ("m2-two\n", True))
                self.commit(self.dev, "M2: the map of the new version")
                self.git(self.dev, "switch", "-q", "m1-one")  # and M1 comes into dev as before
                self.assertIn("v9.9.9", self.ok("merge", self.dev)["next_action"])
                self.git(self.dev, "switch", "-q", "dev")
                self.git(self.dev, "merge", "-q", "--ff-only", "m1-one")
                self.assertEqual((self.has(self.dev), self.ok("gate", self.dev, verify=True)["problems"]), (True, []))
                self.doCleanups()
                self.setUp()

    def test_the_last_module_waits_for_its_merge_and_holds_no_update(self):
        self.board = self.board[:self.board.index("### [ ] M2")] + "## Backlog\n"
        self.write(self.dev, "overlord/docs/roadmap.md", self.board)
        self.commit(self.dev, "One module")
        self.alone()
        self.build("M1")
        self.finish("M1")
        self.assertTrue(self.ok("resume", self.dev)["blocked"])  # the user is asked for the merge
        self.assertEqual(self.update(self.dev, "--source", str(self.new))["status"], "Waits")
        self.assertIn("`git switch dev`", self.leads())
        self.assertIn("Ask the user whether to merge", self.ok("resume", self.dev)["next_action"])  # on dev too

    def test_commits_on_no_branch_are_kept_first(self):
        self.signed_off()
        self.git(self.dev, "switch", "-q", "--detach")
        self.commit(self.dev, "On no branch")
        said = self.update(self.dev)
        self.assertEqual((said["status"], "git switch" in said["next_action"], "on no branch" in said["next_action"]), ("Waits", False, True))
        self.assertIn("Keep them first", self.advice())

    def test_dev_of_the_server_went_on(self):
        self.signed_off(server=True)
        self.git(self.dev, "push", "-q", "origin", "m1-one:dev")  # the user merged it there
        self.git(self.dev, "fetch", "-q")
        self.assertIn("`git switch dev`, then `git merge --ff-only origin/dev`", self.leads())
        self.assertIn("M1: signed off", self.git(self.dev, "log", "--format=%s", "dev"))

    def test_open_work_goes_first(self):
        self.signed_off()
        self.write(self.dev, "src/shared.py", "A = 4\n")
        self.assertIn("Commit what is open on m1-one first. Then `git switch dev`", self.ok("resume", self.dev)["update_due"])

    def test_dev_in_another_folder_and_none_yet(self):
        self.signed_off()
        place = self.base / "at dev"
        self.git(self.dev, "worktree", "add", "-q", str(place), "dev")
        self.assertIn(f"Open {place}, where dev is", self.leads())
        self.doCleanups()
        self.setUp()
        self.alone()
        self.git(self.dev, "switch", "-q", "main")
        self.git(self.dev, "merge", "-q", "--ff-only", "dev")
        self.git(self.dev, "branch", "-q", "-D", "dev", "m1-one")
        self.assertEqual(self.update(self.dev, "--source", str(self.new))["status"], "Waits")
        self.assertIn("`git branch dev main`, then `git switch dev`", self.leads())

    def agree(self, *said):
        """Both `resume` and `update` lead to the same step: to dev, to the update at once, or on with the module. Never to each other."""
        with mock.patch.object(update, "fetch", lambda *_, **__: {"status": "Updated"}):  # it is not done yet
            done = self.update(self.dev, "--source", str(self.new))
        if done["status"] == "Updated":
            durable.write(work._update_note(self.dev / "overlord/tooling/info.md"), json.dumps({"source": str(self.new)}))
        due = self.ok("resume", self.dev).get("update_due", "")
        if due:
            self.assertEqual((done["status"] == "Updated", done.get("next_action", due)), ("begins. Run `" in due, due))
        else:
            self.assertRegex(done["next_action"], "^M1 is being built here")
        self.assertEqual(("`git switch dev`" in due, bool(due)), said, (due, done))

    def merged(self):
        self.alone()
        self.build("M1")
        self.finish("M1")
        self.git(self.dev, "switch", "-q", "dev")
        self.git(self.dev, "merge", "-q", "--no-ff", "--no-edit", "m1-one")

    def test_on_the_branch_of_a_repair(self):
        self.merged()
        self.git(self.dev, "switch", "-q", "-c", "m1-fix")
        self.agree(True, True)  # nothing of the repair is there yet
        fix = "- [ ] M1.2 F Fix: says it twice\n"
        for more, *said in ((fix, False, True), (fix + "  - [ ] M1.2.1 T Once | test: tests/one/test_once.py\n", False, False)):
            text = self.read("overlord/docs/roadmap.md")
            self.write(self.dev, "overlord/docs/roadmap.md", re.sub(r"(?:- \[ \] M1\.2 .*\n)?\n(?=### \[ \] M2)", lambda _, more=more: more + "\n", text, count=1))
            self.agree(*said)
        run = dict(command=["python3", "tests/one/test_once.py"], files=["tests/one/test_once.py"], kind="behavior")
        self.write(self.dev, "tests/one/test_once.py", "raise SystemExit(1)\n")
        self.ok("check", self.dev, item="M1.2.1", **run)
        self.agree(False, False)
        self.write(self.dev, "tests/one/test_once.py", "pass\n")
        for item in ("M1.2.1", "M1.2"):
            self.agree(False, False)
            self.ok("check", self.dev, item=item, **run)
            self.ok("gate", self.dev, item=item)
        self.agree(True, True)
        self.commit(self.dev, "M1.2: once")
        self.agree(True, True)
        self.leads()

    def test_on_the_branch_of_the_tidying_up(self):
        self.board = self.board[:self.board.index("### [ ] M2")] + self.board[self.board.index("## Milestone B"):]
        self.merged()
        self.agree(False, True)
        self.git(self.dev, "switch", "-q", "-c", "m1-tidy")
        self.agree(True, True)
        self.leads()
        self.follow(self.advice())
        self.assertEqual(self.git(self.dev, "branch", "--show-current"), "m1-tidy\n")  # and it goes on there
        self.ok("tidy", self.dev, item="M1")
        self.agree(False, False)
        self.write(self.dev, "src/one/it.py", '"""Says one."""\nsaid = "one" + " 1"\n')
        self.commit(self.dev, "Tidier")
        self.check("M1", "M1")
        self.ok("hunt", self.dev, item="M1", outcome="passed", markdown="No bugs.")
        self.agree(False, False)
        self.ok("tidy", self.dev, item="M1", outcome="passed", markdown="Tidier.")
        self.agree(True, True)

    def test_without_git_it_comes_before_a_module_that_is_only_planned(self):
        self.write(self.dev, "overlord/_config/branches.json", "{}")
        shutil.rmtree(self.dev / ".git")
        self.assertEqual(self.ok("resume", self.dev)["step"], "3.4")  # the plans of all three are there
        self.assertEqual((self.update(self.dev, "--source", str(self.new))["status"], self.has(self.dev)), ("Updated", True))
        self.write(self.dev, "tests/one/test_it.py", "raise SystemExit(1)\n")
        self.write(self.dev, "src/one/it.py", "")
        self.places["M1"] = self.dev
        self.check("M1", "M1.1.1", passed=False)
        self.assertIn("M1 is being built here", self.update(self.dev)["next_action"])

    def test_a_failed_one_forgets_that_changed_files_may_go(self):
        self.write(self.dev, "overlord/guides/ui-ux.md", "mine\n")
        self.commit(self.dev, "My own guide")
        self.assertEqual(self.update(self.dev, "--source", str(self.base / "gone"), "--replace")["status"], "Blocked")
        shutil.copytree(self.new, self.base / "gone")
        self.assertIn("overlord/guides/ui-ux.md", self.update(self.dev)["changed_here"])
        self.assertEqual(self.read("overlord/guides/ui-ux.md"), "mine\n")

    def test_modules_in_folders_of_their_own(self):
        self.ok("map", self.dev)
        self.commit(self.dev, "The map")
        self.start("M1")
        self.start("M2")
        asked = self.update(self.places["M1"], "--source", str(self.new))
        self.assertEqual((asked["status"], self.has(self.places["M1"]), self.has(self.dev)), ("Waits", False, False), asked)
        self.assertNotIn("update_due", self.ok("resume", self.places["M1"]))
        r = self.ok("parallel", self.dev)
        self.assertEqual((r["parallel"], "work.py update" in r["next_action"]), ([], True))  # M3 does not begin before it
        self.assertEqual(self.update(self.dev)["status"], "Updated")
        self.assertEqual([self.has(place) for place in (self.dev, self.places["M1"], self.places["M2"])], [True, False, False])
        self.start("M3")
        self.assertTrue(self.has(self.places["M3"]))
        self.build("M1")
        self.finish("M1")
        self.assertIn("v9.9.9", self.merge("M1")["next_action"])
        self.assertTrue(self.has(self.places["M1"]))
        self.assertNotIn("v9.9.9", self.ok("merge", self.places["M1"])["next_action"])
        self.sound("0.1.0-1")

    def test_a_dry_run_says_whether_it_would_wait_and_for_which_module(self):
        look = lambda root, *more: self.update(root, "--source", str(self.new), "--dry-run", *more)  # noqa: E731
        free = look(self.dev)
        self.assertEqual((free["status"], free["waits_for"], free.get("waits")), ("Preview", [], None))
        self.start("M1")
        self.assertEqual(look(self.dev)["waits_for"], [])  # it keeps the Overlord of its own folder
        there = look(self.places["M1"])
        self.assertEqual((there["waits_for"], there["waits"].startswith("This is the folder of one module.")), (["M1"], True), there)
        self.git(self.dev, "worktree", "remove", "--force", str(self.places["M1"]))
        self.git(self.dev, "branch", "-D", "m1-one")
        self.alone()
        here = update.update(self.new, self.dev, dry=True)
        self.assertEqual(here["waits_for"], ["M1"], here)
        self.assertEqual(here["waits"], "M1 is being built here. `work.py update` would note it, and it would come before the next module begins.")  # nothing is noted yet
        self.assertIn("M1 is being built here. The update is noted", self.update(self.dev, "--source", str(self.new))["next_action"])
        self.update(self.dev, "--cancel")
        self.write(self.dev, "overlord/guides/ui-ux.md", "mine\n")
        self.assertEqual([update.update(self.new, self.dev, dry=True)[key] for key in ("status", "waits_for")], ["Blocked", ["M1"]])
        self.assertFalse(self.has(self.dev))

    def test_a_dry_run_in_a_version_that_waits_for_nothing_says_so(self):
        self.alone()
        agent = self.dev / "overlord/agent.md"
        agent.write_text(re.sub(r"Overlord v[\d.]+", "Overlord v0.22.1", agent.read_text(encoding="utf-8")), encoding="utf-8")
        said = update.update(self.new, self.dev, dry=True)
        self.assertEqual(said["waits_for"], [])
        self.assertIn("M1 is being built here. The Overlord of this project, v0.22.1, does not wait for that", said["next_action"])
        self.assertNotIn("waits", said)

    def test_a_dry_run_after_the_last_module_names_the_way_to_dev(self):
        self.git(self.dev, "switch", "-q", "-c", "m1-one")
        self.places["M1"] = self.dev
        self.write(self.dev, "overlord/_config/branches.json", "{}")
        self.build("M1")
        self.finish("M1")
        said = update.update(self.new, self.dev, dry=True)
        self.assertEqual((said["waits_for"], said["waits"]), ([], "`work.py update` would wait until you are on dev. `git switch dev`."))
        self.assertEqual(self.update(self.dev, "--source", str(self.new))["status"], "Waits")

    def test_left_out_of_git_taken_back_and_failed(self):
        self.alone()
        self.git(self.dev, "switch", "-q", "dev")
        self.git(self.dev, "rm", "-rq", "--cached", "overlord")
        self.write(self.dev, ".gitignore", "/overlord/\n__pycache__/\n")
        self.commit(self.dev, "Out")
        self.git(self.dev, "switch", "-q", "-C", "m1-one")
        self.assertEqual(self.update(self.dev, "--source", str(self.new), "--dry-run")["status"], "Preview")
        self.build("M1")
        self.git(self.dev, "switch", "-q", "dev")  # which has the same Overlord as the branch of M1
        self.assertEqual(self.update(self.dev, "--source", str(self.new))["status"], "Waits")
        self.git(self.dev, "switch", "-q", "m1-one")
        self.update(self.dev, "--cancel")
        self.assertEqual(list((self.dev / "overlord/.local").glob("*.update.json")), [])
        self.update(self.dev, "--source", str(self.base / "gone"))
        self.finish("M1")
        self.assertIn("begins. Run `python3", self.ok("resume", self.dev)["update_due"])  # on every branch, since no commit has it
        failed = self.update(self.dev)
        self.assertEqual((failed["status"], failed["error"].startswith("Cannot get Overlord from")), ("Blocked", True), failed)
        self.assertNotIn("update_due", self.ok("resume", self.dev))  # one that cannot be done holds nothing up
        shutil.copytree(self.new, self.base / "gone")
        self.assertEqual((self.update(self.dev, "--dry-run")["status"], self.update(self.dev)["to"]), ("Preview", "v9.9.9"))  # and where it comes from is still known

    def test_at_once_all_the_same(self):
        self.start("M1")
        place = self.places["M1"]
        self.assertEqual(self.update(place, "--source", str(self.new))["status"], "Waits")
        self.assertEqual((self.update(place, "--now")["status"], self.has(place), self.has(self.dev)), ("Updated", True, False))
        self.assertIn("update_due", self.ok("resume", self.dev))  # there it is still to come


for _name in [n for n in vars(test_merging.PlanOnDev) if n.startswith("test_")]:
    setattr(AskedFor, _name, None)


class Shipped(unittest.TestCase):
    git, save = Update.git, Update.save

    def test_the_list_holds_every_file_of_this_release(self):
        listed = set((REPO / update.SHIPPED).read_text(encoding="utf-8").splitlines())
        self.assertEqual([line for line in update.shipped(REPO) if line not in listed], [], "Run python overlord/tooling/update.py --shipped .")

    def test_writing_the_list_keeps_every_line_and_needs_git(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            (root / "overlord/tooling").mkdir(parents=True)
            (root / "overlord/agent.md").write_bytes(b"# Agent\n")
            self.git(root, "init", "-q")
            self.save(root)
            listed = root / update.SHIPPED
            self.assertEqual(update.ship(root), {"status": "Written", "lines": 1})
            gone = "f" * 40 + " overlord/old.md\n"
            listed.write_text(listed.read_text(encoding="utf-8") + gone, encoding="utf-8")  # as if from a deeper clone
            update.ship(root)
            self.assertIn(gone, listed.read_text(encoding="utf-8"))
            listed.write_text(listed.read_text(encoding="utf-8") + "<<<<<<< HEAD\n=======\n>>>>>>> side\n", encoding="utf-8")  # a merge conflict
            update.ship(root)
            self.assertNotIn("=======", listed.read_text(encoding="utf-8"))
            self.assertIn(" overlord/agent.md\n", listed.read_text(encoding="utf-8"))
            with mock.patch.object(update, "git", return_value=None), self.assertRaisesRegex(ValueError, "git"):
                update.ship(root)

    def test_merged_branches_edits_and_deleted_files(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root, agent = Path(folder), Path(folder) / "overlord/agent.md"
            agent.parent.mkdir()
            (root / "overlord/gone.md").write_text("gone\n", encoding="utf-8")
            self.git(root, "init", "-q", "-b", "main")
            for version, branch in (("1", "main"), ("2", "side"), ("3", "side"), ("4", "main")):
                if branch == "side" and version == "2":
                    self.git(root, "switch", "-q", "-c", "side")
                if version == "4":
                    self.git(root, "switch", "-q", "main")
                    self.git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "merge", "-q", "--no-ff", "side", "-m", "merge")
                agent.write_bytes(b"v%s\n" % version.encode())
                if version != "4":  # the last one is not committed yet
                    self.save(root)
            (root / "overlord/gone.md").unlink()  # deleted, and still in git
            (root / "overlord/new.md").write_bytes(b"new\n")
            self.git(root, "add", "overlord/new.md")  # staged, not committed
            (root / "overlord/scratch.md").write_bytes(b"mine\n")  # unknown to git: no release has it
            listed = update.shipped(root)
            self.assertTrue({update._blob(b"v%s\n" % n.encode()) + " overlord/agent.md" for n in "1234"} | {update._blob(b"new\n") + " overlord/new.md"} <= listed)
            self.assertNotIn("scratch", " ".join(listed))


if __name__ == "__main__":
    unittest.main()
