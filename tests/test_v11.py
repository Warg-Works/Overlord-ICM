"""What v0.11 adds: sources inside of the project, merges and reviews as settings, all milestones, and the start."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tests import test_v10
from tests.workspace import intake, set_cursor, spec, work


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
        self.assertEqual(shown, [{"name": "Milestone B Tickets", "release": "0.2.0", "about": "Pay for a seat."}, {"name": "Milestone Omega Check all", "release": "1.0.0", "about": "Everything holds."}])
        self.assertIn('textContent: "Later"', (REPO / "overlord/tooling/status_view.html").read_text(encoding="utf-8"))

    def test_a_breaking_milestone_needs_its_decision(self):
        self.spec(outcome="passed", markdown="Read.")
        self.modules(" | covers: FR-1, NFR-1")
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("## Milestone A First", "## Milestone A First | breaks: D-9"), encoding="utf-8")
        self.assertNotIn("error", self.save())
        self.assertIn("breaks with D-9, which is no decision yet. Write it into docs/specification/decisions/ (one file each): what changes", work.work("approve_design", path=self.info, approved=True)["error"])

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
        for point in ("Once.", "Needed.", "Together and alike.", "Short.", "Set for its place."):
            self.assertIn(point, check)
        for step in ("2_architecture_and_planning/5_ui_and_ux", "3_development_loop/2_features/ux_and_ui", "3_development_loop/5_validate_feature/pictures"):
            self.assertIn("guides/ui-ux.md#before-you-show-a-screen", (REPO / "overlord" / step / "skills.md").read_text(encoding="utf-8"), step)

    def test_the_look_reads_the_words_too(self):
        self.assertIn("Read every word", (REPO / "overlord/3_development_loop/5_validate_feature/pictures/skills.md").read_text(encoding="utf-8"))

    def test_a_movement_is_one_that_somebody_sees(self):
        look = (REPO / "overlord/3_development_loop/5_validate_feature/pictures/skills.md").read_text(encoding="utf-8")
        for says in ("a row of pictures while the page scrolls", "not from the tests"):
            self.assertIn(says, look)
        self.assertNotIn("a test that it moves", look)  # such tests held paths to exact places
        self.assertIn("happens once, ends, and stands still with less motion", look)
        self.assertIn("when most of it is in the window", (REPO / "overlord/templates/style-guide.md").read_text(encoding="utf-8"))

    def test_the_texts_say_what_a_design_is_before_what_it_is_not(self):
        read = lambda name: (REPO / "overlord" / name).read_text(encoding="utf-8")  # noqa: E731
        guide, template = read("guides/ui-ux.md"), read("templates/style-guide.md")
        self.assertLess(guide.index("## A design with character"), guide.index("## Firm"))
        self.assertIn("## Don't overdo", guide)
        self.assertNotIn("## Do not", guide)
        for gone in ("must never look like", "Nothing moves", "GOV.UK", "main screen with real content"):
            self.assertNotIn(gone, template)
        for says in ("the idea that carries it", "Too much would be", "“none” is usual", "What changes on the screen over time, and why", "No model for a page"):
            self.assertIn(says, template)

    def test_copilot_is_asked_twice_at_most_and_its_findings_are_checked(self):
        guide = (REPO / "overlord/guides/merging.md").read_text(encoding="utf-8")
        for says in ("Check each finding yourself", "do not ask a third time", "Never get around a rule of the server"):
            self.assertIn(says, guide)


class Start(test_v10.Documents):
    def test_resume_with_nothing_begun_leads_to_the_opening_question(self):
        state = intake.resume(self.info)
        self.assertEqual((state["step"], state["next_action"]), ("1.1", "What are you trying to build today?"))
        self.assertIn("at 1.1 without a project brief, nothing was begun: ask the same question", (self.root / state["step_file"]).read_text(encoding="utf-8"))
        rules = (self.root / "overlord/agent.md").read_text(encoding="utf-8")
        self.assertRegex(rules, r"session-notes\.md\) first, unless nothing was begun yet: the cursor is at 1\.1 and there is no project brief")
        self.assertRegex(rules, r"When it is 1\.1 without a project brief, nothing was begun: greet the user and ask the \[opening question\]")

    def test_the_style_guide_waits_for_the_release_with_the_first_screens(self):
        self.fill({3: test_v10.REQUIREMENTS.replace("The plan of seats appears quickly.", "The plan of seats meets WCAG 2.2 AA.")}, level="standard")
        intake._atomic_write(*intake._accept(self.info))
        set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Map the flows.")
        self.info.write_text(self.info.read_text(encoding="utf-8").replace("- Tech Stack:", "- Tech Stack: React"), encoding="utf-8")
        self.assertIn("When this release builds screens, finish the style guide", work.work("resume", path=self.info)["next_action"])
        self.spec(outcome="passed", markdown="Read.")
        self.modules(" | covers: FR-1, NFR-1")
        design = "Interface: {}\n\nMilestone B needs the style guide.\n\n## Patterns\n\nNone\n\n## Decisions\n\n## Assumptions\n"
        self.assertIn("Make the style guide first", work.work("save_design", path=self.info, markdown=design.format("visual"))["error"])
        self.assertNotIn("error", work.work("save_design", path=self.info, markdown=design.format("nonvisual")))
        self.assertEqual(work.work("approve_design", path=self.info, approved=True)["step"], "2.7")
        step = (self.root / "overlord/2_architecture_and_planning/5_ui_and_ux/skills.md").read_text(encoding="utf-8")
        self.assertIn("A release whose modules build screens is visual and makes the style guide", step)
        self.assertNotIn("When there is none yet, make it first", (self.root / "overlord/3_development_loop/2_features/ux_and_ui/skills.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
