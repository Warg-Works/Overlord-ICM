"""What v0.11 adds: sources inside of the project, merges and reviews as settings, all milestones, and the start."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tests import test_v10
from tests.workspace import set_cursor, spec, work


REPO = Path(__file__).resolve().parents[1]


class Sources(test_v10.Documents):
    def test_no_document_outside_of_the_project_is_opened(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        outside = Path(folder.name).resolve() / "private.md"
        outside.write_text("The password of the theatre is seventeen letters long.\n", encoding="utf-8")
        own = self.root / "docs/outline.md"
        own.parent.mkdir(exist_ok=True)
        own.write_text("Row 37 stands near the pillar of the hall.\n", encoding="utf-8")
        self.spec(level="prototype", files=["docs/outline.md"])
        self.fill()
        link = self.root / "docs/link"
        if os.name == "nt":  # a junction, since Windows allows links only to some users
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), folder.name], check=True, capture_output=True)
        else:
            link.symlink_to(folder.name)
        self.addCleanup(link.rmdir if os.name == "nt" else link.unlink)
        sibling = self.root.parent / f"{self.root.name}-private"
        sibling.mkdir()
        self.addCleanup(shutil.rmtree, sibling)
        (sibling / "more.md").write_text("The password of the bar is one letter long.\n", encoding="utf-8")
        rows = [f"../{sibling.name}/more.md", f"../{outside.parent.name}/private.md", outside.as_posix(), "docs/link/private.md"]
        listed = self.root / "overlord/docs/specification-sources.md"
        listed.write_text(listed.read_text(encoding="utf-8").replace("text |  |", "text | 1 |") + "".join(f"| {row} | the whole text | 1 |\n" for row in rows), encoding="utf-8")
        opened, read = [], Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda path: opened.append(path.resolve()) or read(path)):
            result = self.spec()
        self.assertIn(own.resolve(), opened)
        self.assertFalse({outside, (sibling / "more.md").resolve()} & set(opened))
        self.assertNotIn("password", str(result))
        for row in rows:
            self.assertTrue(any(row in hint and "outside of the project" in hint for hint in result["hints"]), row)
        self.assertEqual(result["open"], [])


class Milestones(test_v10.Documents):
    save = test_v10.Design.save

    def setUp(self):
        super().setUp()
        self.fill(level="technical")
        self.spec(approved=True)
        set_cursor(self.info, "2.6", "overlord/2_architecture_and_planning/6_roadmap/skills.md", "Plan.")
        self.info.write_text(self.info.read_text(encoding="utf-8").replace("- Tech Stack:", "- Tech Stack: Python"), encoding="utf-8")

    def test_the_design_needs_every_milestone_of_the_specification(self):
        self.spec(outcome="passed", markdown="Read.")
        self.assertNotIn("error", self.save())  # A alone is in both
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("| A | Book one seat |", "| **B Tickets** | Pay |\n| A | Book one seat |\n| Omega | All |"), encoding="utf-8")
        self.assertIn("does not have B Tickets, Omega from section 16", self.save()["error"])
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("## Backlog", "## Milestone B Tickets\n\nPay for a seat.\n\n## Milestone Omega Check all\n\n## Backlog"), encoding="utf-8")
        self.assertIn("one line below 'Milestone Omega", self.save()["error"])
        board.write_text(board.read_text(encoding="utf-8").replace("Check all\n", "Check all\n\nEverything holds.\n"), encoding="utf-8")
        self.assertNotIn("error", self.save())
        self.assertEqual(work.work("approve_design", path=self.info, approved=True)["step"], "2.7")
        shown = work.status.collect(self.info, {}, work._roadmap(self.info)[1], "x")["planned"]
        self.assertEqual(shown, [{"name": "Milestone B Tickets", "about": "Pay for a seat."}, {"name": "Milestone Omega Check all", "about": "Everything holds."}])
        self.assertIn('textContent: "Later"', (REPO / "overlord/tooling/status_view.html").read_text(encoding="utf-8"))

    def test_the_line_is_needed_without_a_specification_too(self):
        self.info.write_text(self.info.read_text(encoding="utf-8").replace(spec.REQUIRED, ""), encoding="utf-8")
        shutil.rmtree(self.root / "docs")
        (self.root / "overlord/docs/scope-and-acceptance.md").write_text("# Scope\n\n## In Scope\n\n- FR-1: Book a seat.\n  - Acceptance check: It is taken.\n", encoding="utf-8")
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n## Milestone A First\n\n### [ ] M1 Seats | depends: none\n\n## Milestone B Tickets\n\n## Backlog\n", encoding="utf-8")
        self.assertNotIn("error", self.save())
        self.assertIn("one line below 'Milestone B", work.work("approve_design", path=self.info, approved=True)["error"])


class Texts(unittest.TestCase):
    def test_each_step_that_shows_a_screen_sends_the_agent_to_the_check(self):
        guide = (REPO / "overlord/guides/ui-ux.md").read_text(encoding="utf-8")
        check = guide.partition("## Before you show a screen")[2].partition("\n## ")[0]
        for point in ("Once.", "Needed.", "Together and alike.", "Short."):
            self.assertIn(point, check)
        for step in ("2_architecture_and_planning/5_ui_and_ux", "3_development_loop/2_features/ux_and_ui", "3_development_loop/5_validate_feature/pictures"):
            self.assertIn("guides/ui-ux.md#before-you-show-a-screen", (REPO / "overlord" / step / "skills.md").read_text(encoding="utf-8"), step)

    def test_copilot_is_asked_twice_at_most_and_its_findings_are_checked(self):
        guide = (REPO / "overlord/guides/merging.md").read_text(encoding="utf-8")
        for says in ("Check each finding yourself", "do not ask a third time", "Never get around a rule of the server"):
            self.assertIn(says, guide)


if __name__ == "__main__":
    unittest.main()
