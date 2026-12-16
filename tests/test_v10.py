"""The specification and the style guide: made, grown, converted, checked, and used by the steps."""
import re
import struct
import tempfile
import unittest
import zlib

from tests.workspace import intake, make_workspace, set_cursor, spec, work
import roadmap  # noqa: E402

WRITTEN = {
    1: "A booking page for a small theatre. Visitors book seats, today by phone.",
    2: "### Goals\n\n- No phone calls for bookings.\n\n### Not goals\n\n- Payment, since the theatre takes cash.",
    4: "Any browser of the last two years.",
    5: "A visitor opens a show, picks a seat and gets a code (FR-1). When the seat is gone meanwhile, the plan shows it and they pick another.",
    6: "```mermaid\nflowchart LR\n  visitor --> page --> database\n```",
    7: "| Part | Job |\n|---|---|\n| page | shows and books |",
    8: "Shows, seats and bookings, in one SQLite file.",
    9: "Names of visitors are personal data. They are deleted a week after the show.",
    10: "One program, started by the theatre's server. Settings in one file.",
    11: "### D-1 SQLite\n\nChoice: SQLite. Rejected: Postgres, since one server is enough.",
    12: "The code is eight letters from A to Z.",
    13: "| Situation | Target |\n|---|---|\n| 50 visitors at once | 200 ms |",
    14: "| ID | Requirement | Situation | Result |\n|---|---|---|---|\n| T1 | FR-1 | last seat, two visitors | one booking |\n| T2 | NFR-1 | 50 visitors | 200 ms |",
    15: "### Open questions\n\n- **Q-1**: Are there season tickets? Until then: no. Decide by: M2",
    16: "| Milestone | Check |\n|---|---|\n| A | Book one seat |",
    17: "**Show**: one evening of a play.",
    18: "| Date | Change |\n|---|---|\n| 2026-12-16 | First version |",
}
REQUIREMENTS = """### 3.1 Functional requirements

- **FR-1**: A visitor can book a seat that is free.
  - Check: With one seat left, two visitors book at once.
    One gets it, the other reads that it is gone.
- **FR-2**: The theatre can print the list of visitors.
  - Check: A show with 80 bookings prints 80 names.

### 3.2 Quality requirements

- **NFR-1**: The plan of seats appears quickly.
  - Check: Within 200 ms with 50 visitors at once, measured on the server.

### 3.3 Not in this release

- FR-2, since the first show sells few seats"""


def png(width=4, height=4):
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress(b"".join(b"\0" + b"\0" * 3 * width for _ in range(height)))) + part(b"IEND", b""))


class Documents(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.info = make_workspace(folder.name, specification=True).resolve()
        self.root = self.info.parent.parent.parent
        self.doc = self.root / "docs" / "specification.md"

    def spec(self, action="spec", **options):
        return work.work(action, path=self.info, **options)

    def fill(self, changes=None, level=None):
        """Write all sections that the document has."""
        if level:
            self.spec(level=level)
        head, sections, rest = spec._split(self.doc.read_text(encoding="utf-8"))
        for number, section in sections.items():
            section.body = {**WRITTEN, 3: REQUIREMENTS, **(changes or {})}[number]
        self.doc.write_text(spec._joined(head, sections, rest), encoding="utf-8")

    def open(self):
        return " ".join(spec.problems(self.root)[0])


class Document(Documents):
    def test_a_level_has_its_sections_and_only_grows(self):
        self.assertEqual(self.spec(level="prototype")["level"], "prototype")
        text = self.doc.read_text(encoding="utf-8")
        self.assertIn("## 11. Decisions", text)
        self.assertNotIn("## 8. Data", text)
        self.fill()
        self.assertEqual(self.open(), "")
        self.doc.write_text(self.doc.read_text(encoding="utf-8") + "\n## Appendix\n\nMine.\n", encoding="utf-8")
        result = self.spec(level="technical")
        text = self.doc.read_text(encoding="utf-8")
        self.assertIn("A booking page for a small theatre.", text)
        self.assertTrue(text.rstrip().endswith("## Appendix\n\nMine."))
        self.assertEqual([int(n) for n in re.findall(r"^## (\d+)\.", text, re.M)], list(range(1, 19)))
        self.assertIn("1. Purpose and users is open", " ".join(result["open"]))  # what the level adds is still to be written
        self.assertIn("already", self.spec(level="standard")["error"])
        self.fill()
        self.assertEqual(self.open(), "")

    def test_what_a_machine_can_see_is_missing(self):
        self.fill(level="technical")
        for number, body, says in (
            (8, "", "8. Data is empty"), (8, "| A | B |\n|---|---|", "8. Data is empty"), (9, "To be decided.", "Decide it"),
            (6, "Two parts.", "no diagram"), (15, "### Open questions\n\n- **Q-1**: Season tickets?", "Decide by"),
            (14, "| T1 | FR-1 |", "no required result for NFR-1"), (7, "See [calls](specification/calls.md).", "leads nowhere"),
            (3, REQUIREMENTS.replace("Check: A show with 80 bookings prints 80 names.", "Check:"), "FR-2 has no"),
            (3, REQUIREMENTS.replace("Check: A show with 80 bookings prints 80 names.", "Check: the theatre can print the list of visitors"), "only repeats"),
            (3, REQUIREMENTS.replace("- FR-2, since", "- FR-9, since"), "FR-9"),
            (3, REQUIREMENTS.replace("**FR-2**", "**FR-1**"), "FR-1 stands twice"),
        ):
            with self.subTest(says=says):
                self.fill({number: body})
                self.assertIn(says, self.open())
        self.fill({10: "Write `TBD` in the file.\n\n```\n## 3. No heading\nTBD\n```"})
        self.assertIn("TBD", self.open())
        self.fill({10: "As follows.\n\n```\n## 3. No heading\nTBD ???\n```"})
        self.assertEqual(self.open(), "")

    def test_a_vague_word_is_a_hint(self):
        self.fill({3: REQUIREMENTS.replace("Within 200 ms with 50 visitors at once, measured on the server.", "It does not feel late.")}, level="prototype")
        self.assertEqual(spec.problems(self.root), ([], ["NFR-1 says “quickly” without a number."]))

    def test_nothing_of_the_users_document_is_lost(self):
        own = self.root / "docs" / "outline.md"
        own.parent.mkdir()
        own.write_text("# Theatre\n\n## Seats\n\nRow 37 has `broken_seat` chairs.\n\n```\n## no heading\n```\n\n## Money | cash\n\nIt costs 12.50 each.\n", encoding="utf-8")
        before = own.read_bytes()
        self.assertIn("not a file", self.spec(level="prototype", files=["docs/nothing.md"])["error"])
        self.assertFalse(self.doc.exists())
        self.spec(level="prototype", files=["docs/outline.md"])
        self.fill({4: "Row 37 has broken chairs."})
        listed = self.root / "overlord/docs/specification-sources.md"
        self.assertEqual([row[1] for row in spec.sources(self.root)], ["Theatre", "Seats", "Money / cash"])
        self.assertIn("3 parts of the user's own document", self.open())
        listed.write_text(listed.read_text(encoding="utf-8").replace("Theatre |  |", "Theatre | 1 |").replace("Seats |  |", "Seats | 4 |")
                          .replace("cash |  |", "cash | left out: no payment |"), encoding="utf-8")
        result = self.spec()
        self.assertEqual(result["open"], [])
        self.assertEqual(sorted(result["not_found_again"]), ["12.50", "broken_seat"])
        self.spec(level="prototype", files=["docs/outline.md"])  # a second time changes nothing
        self.assertEqual(len(spec.sources(self.root)), 3)
        self.assertEqual(own.read_bytes(), before)
        self.assertIn("standard document itself", self.spec(files=["docs/specification.md"])["error"])

    def test_windows_line_ends_and_a_missing_level(self):
        self.fill(level="prototype")
        self.doc.write_bytes(self.doc.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(self.open(), "")
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("Level: prototype", ""), encoding="utf-8")
        self.assertIn("Level:", self.open())


class Intake(Documents):
    def brief(self, **options):
        return intake.advance("new", self.info, "1.1", purpose="Seats for a theatre", name="Seats", **options)

    def test_the_level_is_asked_and_what_was_said_is_kept(self):
        result = self.brief(requirements=["Visitors can book a seat"])
        self.assertEqual((result["step"], result["next_action"]), ("1.3", intake.ASK_LEVEL))
        self.assertIn("**FR-1**: Visitors can book a seat", self.doc.read_text(encoding="utf-8"))
        self.assertIn("# Seats: Technical Specification", self.doc.read_text(encoding="utf-8"))
        result = self.spec(level="standard")
        self.assertEqual((result["step"], result["next_action"]), ("1.3", intake.WRITE_SPEC))
        self.assertIn("**FR-1**: Visitors can book a seat", self.doc.read_text(encoding="utf-8"))
        result = intake.advance("", self.info, "1.3", ["Visitors can cancel"])
        self.assertIn("**FR-2**: Visitors can cancel", self.doc.read_text(encoding="utf-8"))
        self.assertEqual(result["step"], "1.3")

    def approve(self):
        return intake.advance("approve", self.info, "1.5", approve=True)

    def test_from_the_first_word_to_the_approval(self):
        self.brief()
        self.fill(level="standard")
        result = self.spec()
        self.assertEqual(result["step"], "1.3")
        self.assertIn("fresh eyes", result["open"][0])
        self.assertIn("--markdown-file", self.spec(outcome="passed")["error"])
        self.assertIn("mistakes", self.spec(outcome="failed", markdown="Two rules collide.")["open"][0])
        result = self.spec(outcome="passed", markdown="Nothing left.")
        self.assertEqual((result["step"], result["draft_file"]), ("1.5", "docs/specification.md"))
        self.assertIn("docs/specification.md", result["next_action"])
        self.assertIn("docs/specification.md", (self.root / "overlord/docs/status.html").read_text(encoding="utf-8"))
        self.assertIn("Change the requirements", intake.advance("x", self.info, "1.5", replace_requirements=True)["error"])
        good = self.doc.read_text(encoding="utf-8")
        self.doc.write_text(good.replace("Payment, since the theatre takes cash.", "TBD"), encoding="utf-8")
        self.assertIn("not ready", self.approve()["error"])
        self.doc.write_text(good, encoding="utf-8")
        self.assertEqual(self.approve()["step"], "2.1")
        scope = (self.root / "overlord/docs/scope-and-acceptance.md").read_text(encoding="utf-8")
        self.assertIn("Acceptance check: With one seat left, two visitors book at once. One gets it, the other reads that it is gone.", scope)
        self.assertIn("- FR-2", scope.partition("## Deferred")[2])
        work.work("propose_stack", path=self.info, stack_needs=["web_ui"])
        self.assertIn("part 2", work.work("resume", path=self.info)["next_action"])

    def test_a_prototype_needs_no_second_reader(self):
        self.brief()
        self.fill(level="prototype")
        self.assertEqual(self.spec()["step"], "1.5")
        self.assertEqual(self.approve()["step"], "2.1")

    def test_only_the_user_leaves_the_reading_out(self):
        self.brief()
        self.fill(level="standard")
        self.assertIn("Only the user", self.spec(outcome="skipped", markdown="No time.")["error"])
        self.assertEqual(self.spec(outcome="skipped", markdown="No time.", approved=True)["step"], "1.5")

    def test_an_older_project_goes_on_as_before(self):
        self.info.write_text(self.info.read_text(encoding="utf-8").replace(spec.REQUIRED, ""), encoding="utf-8")
        result = self.brief(requirements=["Visitors can book a seat"])
        self.assertEqual((result["step"], result["draft_file"]), ("1.5", intake.DRAFT_FILE))
        self.assertFalse(self.doc.exists())

    def test_the_next_release_goes_on_in_the_same_document(self):
        self.brief()
        self.fill(level="prototype")
        self.spec()
        self.approve()
        text = spec.finish(self.doc.read_text(encoding="utf-8"), ["FR-1", "NFR-1"], "v0.1")
        self.assertEqual(list(spec.in_scope(text)), [])
        self.assertTrue(spec.requirements(text)[0]["FR-1"].check.endswith("reads that it is gone."))
        self.assertEqual(spec.finish(text, ["FR-1", "NFR-1"], "v0.1"), text)
        text = spec.add(text.replace("- FR-2, since the first show sells few seats", "None."), ["Visitors can cancel"])
        self.assertEqual(list(spec.in_scope(text)), ["FR-2", "FR-3"])
        self.doc.write_text(text.replace("print the list", "print a list").replace("- Check:\n", "- Check: A code of today is refused tomorrow.\n"), encoding="utf-8")
        for update in intake._approved_specification(self.info):
            if update:
                update[0].write_text(update[1], encoding="utf-8")
        listed = (self.root / "overlord/docs/functional-requirements.md").read_text(encoding="utf-8")
        self.assertIn("- FR-2: The theatre can print a list of visitors.", listed)  # new words for what nobody built yet
        self.assertEqual(listed.count("FR-1:"), 1)


class Design(Documents):
    def setUp(self):
        super().setUp()
        self.fill(level="standard")
        for update in intake._approved_specification(self.info):
            if update:
                update[0].write_text(update[1], encoding="utf-8")
        set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Map the flows.")
        self.info.write_text(self.info.read_text(encoding="utf-8").replace("- Tech Stack:", "- Tech Stack: Python"), encoding="utf-8")

    def save(self, text="Interface: nonvisual\n\nThe whole specification is new.\n\n## Patterns\n\nNone\n\n## Decisions\n\n## Assumptions\n"):
        return work.work("save_design", path=self.info, markdown=text)

    def modules(self, covers):
        (self.root / "overlord/docs/roadmap.md").write_text(
            f"# Roadmap\n\nVersion: 0.0.0.0\n\n## Milestone A First\n\n### [ ] M1 Seats | depends: none{covers}\n\n## Backlog\n", encoding="utf-8")

    def test_the_whole_document_before_the_design_is_approved(self):
        self.assertIn("fresh eyes", self.save()["error"])
        self.spec(outcome="passed", markdown="Read.")
        result = self.save()
        self.assertEqual((result["step"], result["specification"]), ("2.6", "docs/specification.md"))
        approve = lambda: work.work("approve_design", path=self.info, approved=True)  # noqa: E731
        self.modules("")
        self.assertIn("No module covers FR-1, NFR-1", approve()["error"])
        self.modules(" | covers: FR-1, NFR-1, FR-7")
        self.assertIn("does not have FR-7 in M1", approve()["error"])
        self.modules(" | covers: FR-1, NFR-1")
        self.assertEqual(approve()["step"], "2.7")
        set_cursor(self.info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
        self.assertEqual(work.work("resume", path=self.info)["requirements"][0],
                         "FR-1: A visitor can book a seat that is free. Check: With one seat left, two visitors book at once. One gets it, the other reads that it is gone.")

    def test_a_visual_project_needs_the_style_guide(self):
        self.spec(outcome="passed", markdown="Read.")
        visual = "Interface: visual\n\n## Patterns\n\nNone\n\n## Decisions\n\n## Assumptions\n"
        self.assertIn("Make the style guide", self.save(visual)["error"])
        self.assertIn("2. Color is open", " ".join(self.spec("style", level="prototype")["open"]))
        guide = self.root / "docs" / "style-guide.md"
        head, sections, rest = spec._split(guide.read_text(encoding="utf-8"))
        for section in sections.values():
            section.body = "Plain and calm."
        sections[2].body = ("### Roles\n\n| Role | Dark | Light | Used for |\n|---|---|---|---|\n| Canvas | #12101D | #F5F3FB | Window |\n| Text | #FFFFFF | #8A8A8A | Words |\n\n"
                            "### Readable pairs\n\n| Text | Background | Least |\n|---|---|---|\n| Text | Canvas | 4.5 |")
        guide.write_text(spec._joined(head, sections, rest), encoding="utf-8")
        self.assertIn("Text on Canvas (Light) has a contrast of 3.14, and needs 4.5", self.save(visual)["error"])
        guide.write_text(guide.read_text(encoding="utf-8").replace("#8A8A8A", "#12101D"), encoding="utf-8")
        self.assertIn("style-guide.png", self.save(visual)["error"])
        sections[12].body = "![Palette and main screen](style-guide.png)"
        sections[2].body = sections[2].body.replace("#8A8A8A", "#12101D")
        guide.write_text(spec._joined(head, sections, rest), encoding="utf-8")
        self.assertIn("leads nowhere", self.save(visual)["error"])
        (self.root / "docs" / "style-guide.png").write_bytes(png())
        saved = self.save(visual)
        self.assertEqual((saved.get("error"), saved.get("ui_plan_file")), (None, "docs/style-guide.md"))
        self.modules(" | covers: FR-1, NFR-1")
        (self.root / "docs" / "style-guide.png").write_bytes(png(5))
        self.assertIn("changed", work.work("approve_design", path=self.info, approved=True)["error"])
        self.save(visual)
        self.assertEqual(work.work("approve_design", path=self.info, approved=True)["step"], "2.7")


class Contrast(unittest.TestCase):
    def test_as_wcag_defines_it(self):
        self.assertEqual(spec.contrast("#000000", "#FFFFFF"), 21)
        self.assertEqual(round(spec.contrast("#767676", "#FFFFFF"), 2), 4.54)


class Templates(unittest.TestCase):
    def test_every_section_says_what_belongs_there(self):
        for kind in (spec.SPEC, spec.STYLE):
            for section in spec.template(kind)[1].values():
                with self.subTest(kind=kind, section=section.number):
                    self.assertIn(section.level, section.notes)
                    self.assertTrue(set(section.notes) <= set(spec.LEVELS[spec.LEVELS.index(section.level):]))


if __name__ == "__main__":
    unittest.main()
