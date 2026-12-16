"""v0.7: versions are RELEASE.MILESTONE.MODULE.FEATURE, and older projects can be converted."""
from pathlib import Path
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import renumber  # noqa: E402
from roadmap import Roadmap, RoadmapError  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402
import test_release_cycle  # noqa: E402
import test_v06  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
NEW = """# Roadmap

Version: 0.4.0.0

## Milestone 5 Trade
### [ ] 0.4.17 M17 Goods | depends: none
- [ ] 0.4.17.1 F Store
  - [ ] 0.4.17.1.1 T Keeps goods | test: check_x.py
## Milestone 6 Editor
### [ ] 0.5.18 M18 Windows | depends: 0.4.17
"""


class Numbers(unittest.TestCase):
    def test_items_know_their_kind_and_module(self):
        rm = Roadmap.parse(NEW)
        self.assertTrue(rm.numbered)
        self.assertEqual([i.kind for i in rm.items.values()], ["module", "feature", "task", "module"])
        self.assertEqual([rm.module_of(i) for i in ("0.4.17.1.1", "0.4.17", "", None)], ["0.4.17", "0.4.17", "", ""])
        self.assertEqual((rm.milestone(), rm.render()), ("0.4", NEW))

    def test_the_version_is_the_feature(self):
        rm = Roadmap.parse(NEW)
        rm.reach("0.4.17.1.1")
        self.assertEqual(rm.version, "0.4.17.1")
        rm.reach("0.4.9.3.1")
        self.assertEqual(rm.version, "0.4.17.1")

    def test_only_a_full_release_raises_the_first_number(self):
        for full, version in ((False, "0.6.0.0"), (True, "1.0.0.0")):
            rm = Roadmap.parse(NEW)
            rm.finish(full)
            rm.finish(full)  # a repeated handoff
            self.assertEqual(rm.version, version)

    def test_both_numberings_do_not_mix(self):
        for line in ("### [ ] 0.19 M19 X | depends: none\n", "- [ ] 0.5.18.1.1 F X\n", "  - [ ] 0.5.18.1 T X\n"):
            with self.subTest(line), self.assertRaisesRegex(RoadmapError, "does not fit|no parent"):
                Roadmap.parse(NEW + line)

    def test_headings_and_numbers_agree(self):
        Roadmap.parse(NEW).check_milestones()
        for old, new in (("0.5.18", "0.4.18"), ("0.4.17", "0.6.17")):
            with self.subTest(new), self.assertRaisesRegex(RoadmapError, "milestone number"):
                Roadmap.parse(NEW.replace(old, new)).check_milestones()

    def test_template_explains_them(self):
        self.assertIn(renumber.EXPLAINED, (REPO / "overlord/docs/roadmap.md").read_text(encoding="utf-8"))


class Milestones(test_release_cycle.ReleaseCycle):
    """The whole cycle of two milestones with the new numbers."""
    test_v02_stops_after_handoff_and_next_release_reopens_intake = None
    test_next_release_needs_a_finished_release = test_retry_keeps_the_first_archive_and_one_mark = None
    test_two_full_cycles = None

    def to_next(self):
        self.write("roadmap.md", re.sub(r"(?<![\d.])0\.1(?=[ .])", "0.0.1", self.read("roadmap.md")))
        self.assertEqual(self.build("0.0.1", "check_x.py")["step"], "4.1")
        self.assertIn("Version: 0.0.1.1\n", self.read("roadmap.md"))
        self.finalize("FR-1")

    def test_next_milestone(self):
        self.to_next()
        self.assertIn("Version: 0.1.0.0\n", self.read("roadmap.md"))
        self.assertNotIn("error", self.do("next_release"))
        self.assertIn("FR-1", self.read("releases/v0.1/scope-and-acceptance.md"))
        self.assertIn("<!-- overlord-release 0.1 -->", self.read("test-results.md"))

    def test_full_release_needs_the_user(self):
        real = self.do

        def do(action, **options):
            if options.get("phase") != "handoff":
                return real(action, **options)
            self.assertIn("user's word", real(action, full_release=True, **options)["error"])
            return real(action, full_release=True, approved=True, **options)
        self.do = do
        self.to_next()
        self.assertIn("Version: 1.0.0.0\n", self.read("roadmap.md"))


class Renumber(test_v06.Loop):
    def prepare(self):
        """A project with one signed-off module and one that is only planned."""
        self.green()
        self.gate("0.1.1.1")
        for item in ("0.1.1", "0.1"):
            self.check(item)
            self.gate(item)
        workspace.inspect(self.info)
        self.assertNotIn("error", self.gate("0.1", signoff=True, approved=True))
        docs = self.info.parent.parent / "docs"
        (docs / "modules").mkdir(exist_ok=True)
        (docs / "modules" / "M1.md").write_text("# M1\n\n## 0.1.1 Feature\n\n- 0.1.1.1 Task. Step 3.4, engine 0.1, outline 0.1, v1.0.1.1.1\n", encoding="utf-8")
        (docs / "design-record.md").write_text("Task 0.1.1.1 uses lib 0.1.1 and Tool v0.1. See [checks](checks/0.1.md), module 0.1 and tag v0.1.0.0.\n", encoding="utf-8")
        (docs / "releases" / "v1").mkdir(parents=True)
        (docs / "releases" / "v1" / "handoff.md").write_text("Task 0.1.1.1\n", encoding="utf-8")
        return docs

    def test_records_move_and_the_evidence_still_holds(self):
        docs = self.prepare()
        checks = (docs / "checks" / "0.1.md").read_text(encoding="utf-8")
        output = "\n- Passed\n<!-- note -->\n\n    Compiling x v0.1.1.1 (0.1.1), module 0.1\n"
        with (docs / "test-results.md").open("a", encoding="utf-8") as results:
            results.write(output)
        before = {p: p.read_bytes() for p in docs.rglob("*.md")}
        preview = work.work("renumber", path=self.info, dry=True)
        self.assertEqual({p: p.read_bytes() for p in docs.rglob("*.md")}, before)
        done = work.work("renumber", path=self.info)
        self.assertNotIn("error", done, done)
        self.assertEqual(preview["renumber"], done["renumber"])
        self.assertEqual(done["problems"], [])
        self.assertEqual(self.gate(None, verify=True)["problems"], [])
        roadmap = (docs / "roadmap.md").read_text(encoding="utf-8")
        self.assertIn("### [x] 0.0.1 ", roadmap)
        self.assertNotRegex(roadmap, r"(?m)^\s*(?:###|-) \[.\] 0\.1\.1(?:\.1)? ")
        self.assertEqual((docs / "checks" / "0.0.1.md").read_text(encoding="utf-8"),
                         checks.replace('"item":"0.1', '"item":"0.0.1').replace("module 0.1", "module 0.0.1"))
        self.assertFalse((docs / "checks" / "0.1.md").exists())
        self.assertIn(output, (docs / "test-results.md").read_text(encoding="utf-8"))
        self.assertEqual((docs / "modules" / "M1.md").read_text(encoding="utf-8"),
                         "# M1\n\n## 0.0.1.1 Feature\n\n- 0.0.1.1.1 Task. Step 3.4, engine 0.1, outline 0.1, v1.0.1.1.1\n")
        self.assertEqual((docs / "design-record.md").read_text(encoding="utf-8"),
                         "Task 0.0.1.1.1 uses lib 0.1.1 and Tool v0.1. See [checks](checks/0.0.1.md), module 0.0.1 and tag v0.0.1.0.\n")
        self.assertEqual((docs / "releases" / "v0.1" / "handoff.md").read_text(encoding="utf-8"), "Task 0.1.1.1\n")
        self.assertIn("already", work.work("renumber", path=self.info)["error"])

    def test_tags_are_only_listed(self):
        self.prepare()
        self.repository()
        for tag in ("v0.1.0.0", "v0.2.0", "other"):
            subprocess.run(["git", "tag", tag], cwd=self.root, check=True)
        done = work.work("renumber", path=self.info)
        self.assertEqual(done["renumber"]["tags"], [["v0.1.0.0", "v0.0.1.0"]])
        self.assertEqual(self.asked("tag", "--list").split(), ["other", "v0.1.0.0", "v0.2.0"])

    def test_refused_in_the_middle_of_a_module(self):
        self.green()
        self.gate("0.1.1.1")
        self.assertIn("in progress", work.work("renumber", path=self.info)["error"])

    def test_refused_with_open_changes(self):
        docs = self.prepare()
        self.repository()
        (docs / "design-record.md").write_text("changed", encoding="utf-8")
        self.assertIn("Commit", work.work("renumber", path=self.info)["error"])
        self.assertTrue((docs / "checks" / "0.1.md").exists())


if __name__ == "__main__":
    unittest.main()
