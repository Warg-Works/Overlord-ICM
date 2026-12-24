"""The specification and the style guide: made, grown, converted, checked, and used by the steps."""
import json
import os
import re
import shutil
from pathlib import Path
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zlib

from tests.workspace import intake, make_workspace, set_cursor, spec, work
import roadmap  # noqa: E402
import ui_preview  # noqa: E402

CALL = """### Interface: book a seat

- Offered by: the server
- Used by: the page
- Input: the seat, such as `A7`
- Result: the code, such as `KQZTRWAB`
- Errors: `taken`
- Time limit: 2 s
- Repeated or late: the same visitor gets the same code
- Older versions: none before this one"""
WRITTEN = {
    1: "A booking page for a small theatre. Visitors book seats, today by phone.",
    2: "### Goals\n\n| Goal | Today | Target | Measured |\n|---|---|---|---|\n| No phone calls for bookings | unknown | 0 a week | Count the calls in the first month |\n\n### Non-goals\n\n- Payment, since the theatre takes cash.",
    4: "Any browser of the last two years.",
    5: "A visitor opens a show, picks a seat and gets a code (FR-1). When the seat is gone meanwhile, the plan shows it and they pick another.\n\n| What breaks | What the user sees | Who tries again | How often | When it stops |\n|---|---|---|---|---|\n| The network | “Try again” | the page | every 5 s | after a minute |",
    6: "```mermaid\nflowchart LR\n  visitor --> page --> database\n```",
    7: "| Part | Job |\n|---|---|\n| page | shows and books |\n\n" + CALL,
    8: "Shows, seats and bookings, in one SQLite file.",
    9: "Names of visitors are personal data. They are deleted a week after the show.",
    10: "One program, started by the theatre's server. Settings in one file.",
    11: "### D-1 SQLite\n\nChoice: SQLite. Rejected: Postgres, since one server is enough.",
    12: "The code is eight letters from A to Z.\n\n" + CALL,
    13: "| Situation | Target |\n|---|---|\n| 50 visitors at once | 200 ms |",
    14: "| ID | Requirement | Situation | Result |\n|---|---|---|---|\n| T1 | FR-1 | last seat, two visitors | one booking |\n| T2 | NFR-1 | 50 visitors | 200 ms |\n\n| Part | Proof | Command, or why none |\n|---|---|---|\n| page | none | a mistake is seen at once |",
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

    def modules(self, covers):
        (self.root / "overlord/docs/roadmap.md").write_text(
            f"# Roadmap\n\nVersion: 0.0.0.0\n\n## Milestone A First\n\n### [ ] M1 Seats | depends: none{covers}\n\n## Backlog\n", encoding="utf-8")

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
            (8, "", "8. Data is empty"), (8, "| A | B |\n|---|---|", "8. Data is empty"), (9, "TBD", "Decide it"), (9, "---", "9. Security and privacy is empty"),
            (6, "Two parts.", "no diagram"), (15, "### Open questions\n\n- **Q-1**: Season tickets?", "Decide by"),
            (14, "| T1 | FR-1 |", "no required result for NFR-1"), (7, "See [calls](specification/calls.md).", "leads nowhere"),
            (7, "See [the data](#8-data) and [more](#8-date).", "#8-date in"),
            (3, REQUIREMENTS.replace("Check: A show with 80 bookings prints 80 names.", "Check:"), "FR-2 has no"),
            (3, REQUIREMENTS.replace("Check: A show with 80 bookings prints 80 names.", "Check: the theatre can print the list of visitors"), "only repeats"),
            (3, REQUIREMENTS.replace("- FR-2, since", "- FR-9, since"), "FR-9"),
            (3, REQUIREMENTS.replace("**FR-2**", "**FR-1**"), "FR-1 stands twice"),
            (3, REQUIREMENTS + "\n- **FR-003**: More.", "FR-003"), (3, REQUIREMENTS + "\n- FR-2a: More.", "FR-2a"),
            (3, REQUIREMENTS.replace("- **FR-2**", "2. **FR-2**"), "FR-2 cannot be read"), (3, REQUIREMENTS.replace("### 3.2", "| ID | What |\n|---|---|\n| FR-7 | Print |\n\n### 3.2"), "FR-7 cannot be read"), (3, REQUIREMENTS + "\n\n| FR-1 | later |", "Write FR-1 under 3.3 as a row"),
            (3, REQUIREMENTS.replace("### 3.2", "#### FR-8 Seats\n\n### 3.2"), "FR-8 cannot be read"), (3, REQUIREMENTS.replace("### 3.2", "  - **FR-9**: More.\n\n### 3.2"), "FR-9 cannot be read"),
        ):
            with self.subTest(says=says):
                self.fill({number: body})
                self.assertIn(says, self.open())
        self.fill({10: "Write `TBD` in the file.\n\n```\n## 3. No heading\nTBD\n```"})
        self.assertIn("TBD", self.open())
        (self.root / "my plan.md").write_text("x", encoding="utf-8")
        for number, body in (
            (10, "As follows.\n\n```\n## 3. No heading\nTBD ???\n```"),
            (10, "As follows.\n\n````\n```\n## 3. No heading\n```\n````"),
            (10, "Call `handlers[name](event)` and see [my plan](<../my plan.md>)."),
            (10, "A draw is to be decided by the jury."),
            (15, "### Open questions\n\n- **Q-1**: Season tickets?\n  Until then: no. TBD by the owner.\n  Decide by: M2"),
        ):
            with self.subTest(body=body):
                self.fill({number: body})
                self.assertEqual(self.open(), "")

    def test_every_kind_of_list_puts_off(self):
        self.fill({3: REQUIREMENTS.replace("- FR-2, since", "* FR-2, since").replace("- **FR-2**", "* **FR-2**")}, level="prototype")
        self.assertEqual(self.open(), "")
        self.assertEqual(spec.requirements(self.doc.read_text(encoding="utf-8"))[1], ["FR-2"])

    def test_no_requirement_is_left_out_without_a_word(self):
        for row in ("- [ ] **FR-5**: Pay.", "**FR-5**: Pay.", "FR-5: Pay.", "- `FR-5`: Pay.", "- __FR-5__: Pay.", "- ***FR-5***: Pay.", "- [FR-5](#x): Pay.", "  - [x] FR-5: Pay.", "**FR-5** – Pay.", "FR-5 - Pay."):
            with self.subTest(row=row):
                self.fill({3: REQUIREMENTS.replace("### 3.2", row + "\n\n### 3.2")}, level="prototype")
                self.assertIn("FR-5 cannot be read", self.open())
        (self.root / spec.FINISHED).parent.mkdir()
        (self.root / spec.FINISHED).write_text("# Finished\n\n- **FR-9**: Open.\n  - Check: By hand.\n  - Done: v0.1\n", encoding="utf-8")
        self.fill({3: REQUIREMENTS.replace("### 3.2", "FR-1 and FR-2 belong together. FR-9 was finished in v0.1.\n\nFR-9 still holds.\n\n### 3.2")})
        self.assertEqual(self.open(), "")
        (self.root / spec.FINISHED).unlink()
        self.assertIn("mentions FR-9", str(spec.problems(self.root)))
        for rows in ("- FR-2 and FR-1, since later", "1. **FR-2**–FR-1", "- FR-2, since few\n\nFR-1 waits, since it is late."):
            self.fill({3: REQUIREMENTS.replace("- FR-2, since the first show sells few seats", rows)})
            self.assertEqual((self.open(), [said for said in self.spec()["hints"] if said.startswith("3.3 mentions FR-1")] != []), ("", True), rows)

    def test_a_comment_in_code_hides_nothing(self):
        self.fill({9: "A comment begins with `<!--`.", 16: WRITTEN[16] + "\n\n<!-- checked -->"}, level="standard")
        self.assertEqual(self.open(), "")

    def test_usual_ways_to_write_the_same(self):
        self.fill({3: REQUIREMENTS.replace("Check:", "**Check**:", 1).replace("prints 80 names.", "prints 80 names.\n  - **Done**: v1").replace("- FR-2, since the first show sells few seats", "None."),
                   6: "~~~ mermaid\nflowchart LR\n  a --> b\n~~~\n\n[own](/docs/specification.md)",
                   15: WRITTEN[15].replace("Decide by:", "**Decide by:**") + "\n- **Q-2**: More? Until then: no. **Decide by**: M3\n- **Q-3**: Less? Until then: no. Decide\n  by:\n  M4"}, level="standard")
        self.assertEqual(self.open(), "")
        self.assertEqual(list(spec.in_scope(self.doc.read_text(encoding="utf-8"))), ["FR-1", "NFR-1"])
        made, wrong = spec.tokens("## 2. Color\n\n| Token | Dark | Light |\n|---|---|---|\n| text | #111111 | — |\n| line | #222222 | #EEEEEE |\n| shadow | #000000 |\n")
        self.assertEqual((wrong, *(sorted(made["color"][theme]) for theme in ("dark", "light"))), ([], ["$type", "line", "shadow", "text"], ["$type", "line"]))

    def test_a_chapter_can_be_open_too(self):
        self.fill({8: "See [formats](specification/formats.md)."}, level="standard")
        chapter = self.root / "docs/specification/formats.md"
        chapter.parent.mkdir()
        for text, says in (("# Formats\n\nTBD\n", "TBD"), ("# Formats\n\n<!-- write: all of them -->\n", "write"), ("# Formats\n\nOne line each.\n", "")):
            chapter.write_text(text, encoding="utf-8")
            (self.assertIn if says else self.assertEqual)(says, self.open())

    def test_links_hide_no_other_problem(self):
        self.fill({6: "One page. See [web](https://example.com), [here](#6-system-overview) and [plan](../my plan.md).", 14: "| ID | Requirement |\n|---|---|\n| T1 | FR-1 |"}, level="technical")
        said = self.open()
        self.assertIn("6. System overview has no diagram", said)
        self.assertIn("no required result for NFR-1", said)

    def test_a_row_goes_on_without_indentation(self):
        self.fill({3: REQUIREMENTS.replace("    One gets it", "One gets it")}, level="prototype")
        self.assertTrue(spec.requirements(self.doc.read_text(encoding="utf-8"))[0]["FR-1"].check.endswith("reads that it is gone."))

    def test_code_and_tables_belong_to_their_requirement(self):
        rows = ("- **FR-1**: Reads the file.\n\n  ```\n  a;b a[0](b)\n  - Check: no\n  ```\n\n  - Check: Reads this.\n\n    | a | b |\n    |---|---|\n    | 1 | 2 |\n\n"
                "- **FR-2**: Calls `handlers[name](event)`. See [prices](specification/prices.md#euro), [goals](#2-goals-and-limits), [plan](../plan.md), [web](https://example.com/a#b).\n  - Check: 12 euros.")
        self.fill({3: "### 3.1 Functional requirements\n\n" + rows + "\n\n### 3.2 Quality requirements\n\n### 3.3 Not in this release\n\nNone."}, level="prototype")
        text = self.doc.read_text(encoding="utf-8")
        found = spec.requirements(text)[0]
        self.assertEqual(found["FR-1"].text, "Reads the file. ``` a;b a[0](b) - Check: no ```")
        self.assertTrue(found["FR-1"].check.startswith("Reads this. | a | b |"))
        rest, moved = spec.finish(text, ["FR-1", "FR-2"], "v0.1")
        self.assertNotIn("a;b", rest)
        self.assertIn("\n\n    | a | b |", moved)
        self.assertIn("a[0](b)\n", moved)
        self.assertIn("Calls `handlers[name](event)`.", moved)
        self.assertIn("[prices](prices.md#euro), [goals](../specification.md#2-goals-and-limits), [plan](../../plan.md), [web](https://example.com/a#b)", moved)
        store = self.root / spec.FINISHED
        store.parent.mkdir()
        store.write_text("# Finished\n\n## v0.1\n\n" + moved, encoding="utf-8")
        self.assertEqual([(i, r.done) for i, r in spec.finished(self.root).items()], [("FR-1", "v0.1"), ("FR-2", "v0.1")])
        self.assertEqual(spec.finish(text, ["FR-1", "FR-2"], "v0.1", spec.finished(self.root)), (rest, ""))  # a second try
        with self.assertRaisesRegex(ValueError, "other words"):
            spec.finish(text.replace("Reads the file.", "Writes the file."), ["FR-1"], "v0.1", spec.finished(self.root))

    def test_headings_that_are_alike(self):
        self.assertEqual(spec._anchors("# A\n## Errors\n## Errors\n## Errors\n"), {"a", "errors", "errors-1", "errors-2"})
        self.assertEqual(spec._anchors("Title\n=====\n\n<h2 align=\"center\" id='two'>Two</h2>\n"), {"title", "two"})

    def test_a_heading_with_only_code_is_a_part(self):
        (self.root / "own.md").write_text("# Own\n\n## Format\n\n```\na;b;c\n```\n", encoding="utf-8")
        self.spec(level="prototype", files=["own.md"])
        self.assertEqual([row[1] for row in spec.sources(self.root)], ["Format"])

    def test_a_level_line_alone_makes_no_standard_document(self):
        self.doc.parent.mkdir(exist_ok=True)
        self.doc.write_text("# Ours\n\nLevel: standard\n\n## 1. Goals\n\nMany.\n", encoding="utf-8")
        self.assertFalse(spec.exists(self.root))
        self.assertIn(f"lost the line {spec.MADE}, put it back", spec.stranger(self.root))

    def test_a_file_of_the_project_with_the_same_name_is_left_alone(self):
        self.doc.parent.mkdir()
        self.doc.write_text("# My own\n\n## 1. Mine\n", encoding="utf-8")
        self.assertFalse(spec.exists(self.root))
        self.assertIn("project's own", self.spec(level="standard", files=["docs/specification.md"])["error"])
        self.assertIn("project's own", intake.advance("new", self.info, "1.1", ["Book"], purpose="Seats")["error"])
        self.assertEqual(self.doc.read_text(encoding="utf-8"), "# My own\n\n## 1. Mine\n")

    def test_a_picture_of_the_project_is_not_overwritten(self):
        (self.root / "docs").mkdir()
        for name in ("style-guide.png", "style-guide-narrow.png"):
            own = self.root / "docs" / name
            own.write_bytes(b"Ours")
            self.assertIn(f"There is a docs/{name} already", self.spec("style", level="prototype")["error"])
            self.assertEqual(spec.stranger(self.root), "")
            own.unlink()
        self.spec("style", level="prototype")
        (self.root / "docs/style-guide.png").write_bytes(png())
        self.assertNotIn("error", self.spec("style", level="standard"))

    def test_nothing_is_written_through_a_link(self):
        outside = self.root.parent / (self.root.name + "-outside")
        outside.mkdir()
        self.addCleanup(shutil.rmtree, outside, True)
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.root / "docs"))
        else:
            (self.root / "docs").symlink_to(outside, target_is_directory=True)
        self.assertIn("no links", self.spec(level="prototype")["error"])
        with self.assertRaises(ValueError):
            intake.advance("new", self.info, "1.1", ["Book"], purpose="Seats")
        self.assertEqual(list(outside.iterdir()), [])

    def test_texts_of_other_programs(self):
        (self.root / "old.txt").write_bytes("Die Bühne hat große Plätze für viele Gäste.".encode("cp1252"))
        (self.root / "bom.md").write_bytes(b"\xef\xbb\xbf# Seats\n\nMany.\n")
        (self.root / "code.md").write_text("## `a.toml` format\n\nRow 37 costs twelve euros every evening.\n\n## `b.toml`\n\nRow 38 costs thirteen euros every evening.\n", encoding="utf-8")
        (self.root / "titles.txt").write_text("Goals\n=====\n\nRow 39 costs fourteen euros every evening.\n", encoding="utf-8")
        (self.root / "lines.md").write_text("---\ntitle: no heading\n---\n\nGoals\n=====\n\nFew.\n\nMoney\n-----\n\nRow 37 costs twelve euros every evening.\n\n- no heading\n---\n", encoding="utf-8")
        self.spec(level="prototype", files=["old.txt"])
        listed = self.root / "overlord/docs/specification-sources.md"
        listed.write_text(listed.read_text(encoding="utf-8").replace("text |  |", "text | 1 |") + "\nA note of mine.\n", encoding="utf-8")
        self.spec(files=["bom.md"])
        self.assertEqual([row[1:] for row in spec.sources(self.root)], [["the whole text", "1"], ["Seats", ""]])
        self.assertIn("A note of mine.", listed.read_text(encoding="utf-8"))
        listed.write_text(listed.read_text(encoding="utf-8").replace("Seats |  |", "Seats | 1 |"), encoding="utf-8")
        self.fill()
        self.assertEqual(list(self.spec()["not_found_again"].values()), [["Die Bühne hat große Plätze für viele Gäste."]])
        listed.write_text(listed.read_text(encoding="utf-8").replace("text | 1 |", "text | left out: no news |"), encoding="utf-8")
        self.assertNotIn("not_found_again", self.spec())
        self.spec(files=["lines.md"])
        self.assertEqual([row[1] for row in spec.sources(self.root) if row[0] == "lines.md"], ["Goals", "Money"])
        self.assertEqual(list(spec.lost(self.root)), ["Money"])
        self.spec(files=["code.md", "titles.txt"])
        listed.write_text(re.sub(r"(code\.md.*|titles\.txt.*)\|  \|", r"\1| left out: no need |", listed.read_text(encoding="utf-8")), encoding="utf-8")
        self.assertEqual(list(spec.lost(self.root)), ["Money"])
        self.doc.parent.joinpath("specification").mkdir(exist_ok=True)
        (self.root / "docs/specification/mine.md").write_text("# Mine\n\nWords.\n", encoding="utf-8")
        self.assertIn("let you move it", self.spec(files=["docs/specification/mine.md"])["error"])  # or it would count as a chapter

    def test_line_ends_stay(self):
        self.fill(level="prototype")
        self.doc.write_bytes(self.doc.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.spec(level="standard")
        self.assertNotIn(b"\n", self.doc.read_bytes().replace(b"\r\n", b""))

    def test_a_vague_word_is_a_hint(self):
        self.fill({3: REQUIREMENTS.replace("Within 200 ms with 50 visitors at once, measured on the server.", "It does not feel late.")}, level="prototype")
        good = self.doc.read_text(encoding="utf-8")
        self.doc.write_text(good.replace("Not in this release", "Later"), encoding="utf-8")
        self.assertIn("needs the heading “### Not in this release”, in exactly these words", self.open())
        for row, says in (('<a id="fr-5"></a>**FR-5**: Pay', "FR-5 cannot be read"), ("**FR\u20115**: Pay", "like FR-1"), ("**FR 5**: Pay", "like FR-1"), ("(FR-5) Pay", "FR-5 cannot be read")):
            self.doc.write_text(good.replace("- **FR-1**", f"- {row}\n  - Check: Paid.\n- **FR-1**"), encoding="utf-8")
            self.assertIn(says, self.open())
        self.doc.write_text(good.replace("- **FR-1**", "- **Pay (FR-5)**: By card.\n- **FR-1**"), encoding="utf-8")
        self.assertEqual([said for said in spec.problems(self.root)[1] if "FR-5, but no row defines it" in said] != [], True)
        self.doc.write_text(good.replace("- **FR-1**", "Pays from FR76 3000 in fr-FR 12,5 %. See [report](https://x.org/FR-2024.pdf).\n\n- **FR-1**"), encoding="utf-8")
        self.assertNotIn("no row defines", str(spec.problems(self.root)))
        self.doc.write_text(good.replace("- **FR-1**", "Such as FR-1, FR-2 and NFR-1.\n\n- **FR-1**").replace("  - Check:", "  - FR-1.1: by card\n  - Check:", 1), encoding="utf-8")
        self.assertEqual(self.open(), "")  # steps of a requirement, and IDs that are there
        for wrong in ("FR-1.1", "FR-1.2.3"):
            self.doc.write_text(good.replace("**FR-1**", f"**{wrong}**"), encoding="utf-8")
            self.assertIn(f"Write the IDs {wrong} like FR-1", self.open())
        self.doc.write_text(good.replace("- FR-2, since the first show sells few seats", "None.\n\n### **FR-7** Pay"), encoding="utf-8")
        self.assertIn("FR-7 cannot be read", self.open())
        self.doc.write_text(good.replace("- FR-2, since", "<!--\n- NFR-1\n-->\n- FR-2, since"), encoding="utf-8")
        self.assertEqual(spec.requirements(self.doc.read_text(encoding="utf-8"))[1], ["FR-2"])
        self.doc.write_text(good, encoding="utf-8")
        self.assertEqual(spec.problems(self.root), ([], ["NFR-1 says “quickly” without a number."]))

    def test_nothing_of_the_users_document_is_lost(self):
        own = self.root / "docs" / "outline.md"
        own.parent.mkdir()
        own.write_text("# Theatre\n\n## Seats\n\nRow 37 has `broken_seat` chairs near the pillar of the hall.\n\n```\n## no heading\n```\n\n## Money | cash\n\nIt costs 12.50 each and is paid at the door.\n\n## Only a heading\n\n### Doors\n\nOpen.\n", encoding="utf-8")
        before = own.read_bytes()
        self.assertIn("not a file", self.spec(level="prototype", files=["docs/nothing.md"])["error"])
        self.assertFalse(self.doc.exists())
        self.spec(level="prototype", files=["docs/outline.md"])
        self.fill({4: "Row 37 has broken chairs."})
        listed = self.root / "overlord/docs/specification-sources.md"
        self.assertEqual([row[1] for row in spec.sources(self.root)], ["Seats", "Money / cash", "Doors"])
        self.assertIn("3 parts of the user's own document", self.open())
        listed.write_text(listed.read_text(encoding="utf-8").replace("Doors |  |", "Doors | docs/specification/doors.md |").replace("Seats |  |", "Seats | 4 |")
                          .replace("cash |  |", "cash | left out: no payment |"), encoding="utf-8")
        result = self.spec()
        self.assertEqual(result["open"], [])
        self.assertEqual(result["not_found_again"], {"Seats": ["Row 37 has `broken_seat` chairs near the pillar of the hall."]})
        self.assertNotIn("note", result["words"])  # a short outline always grows
        self.fill({4: "Row 37 has broken chairs. " * 300})
        self.assertIn("Much longer", self.spec()["words"]["note"])
        self.fill({4: "Row 37, near the pillar of the hall, has broken chairs (`broken_seat`)."})
        self.assertNotIn("not_found_again", self.spec())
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
        self.assertIn("# Seats: Specification", self.doc.read_text(encoding="utf-8"))
        self.assertEqual(intake.advance("", self.info, "1.3", ["Visitors can pay"])["next_action"], intake.ASK_LEVEL)
        self.fill()
        self.assertEqual((self.spec()["step"], self.spec()["next_action"]), ("1.3", intake.ASK_LEVEL))  # also when it is complete
        self.doc.unlink()
        result = self.spec(level="standard")
        self.assertEqual((result["step"], result["next_action"]), ("1.3", intake.WRITE_SPEC))
        self.spec()
        self.assertEqual(intake.advance("", self.info, "1.3", ["Visitors can book a seat"])["next_action"], intake.WRITE_SPEC)
        self.assertIn("**FR-1**: Visitors can book a seat", self.doc.read_text(encoding="utf-8"))
        result = intake.advance("", self.info, "1.3", ["Visitors can cancel"])
        self.assertIn(": Visitors can cancel", self.doc.read_text(encoding="utf-8"))
        self.assertEqual(result["step"], "1.3")

    def approve(self):
        return intake.advance("approve", self.info, "1.5", approve=True)

    def test_from_the_first_word_to_the_approval(self):
        self.brief()
        self.spec(level="standard")
        self.assertIn("First write what is open", self.spec(outcome="passed", markdown="Read.")["error"])
        self.fill()
        result = self.spec()
        self.assertEqual(result["step"], "1.3")
        self.assertIn("second reader", result["open"][0])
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
        self.doc.write_text(good.replace("today by phone", "today by mail"), encoding="utf-8")
        self.assertIn("after the user saw it", self.approve()["error"])  # complete, and not what was shown
        self.doc.write_text(good, encoding="utf-8")
        self.assertEqual(self.approve()["step"], "2.1")
        scope = (self.root / "overlord/docs/scope-and-acceptance.md").read_text(encoding="utf-8")
        self.assertRegex(scope, r"as it was accepted on \d{4}-\d\d-\d\d \d\d:\d\d\.[^#]*<!-- overlord:accepted FR-1=\w+ NFR-1=\w+ -->")
        for copy in ("scope-and-acceptance.md", "functional-requirements.md", "nonfunctional-requirements.md"):  # the requirements stand in one place
            self.assertNotIn("FR-1:", (self.root / "overlord/docs" / copy).read_text(encoding="utf-8"))
        work.work("propose_stack", path=self.info, stack_needs=["web_ui"])
        self.assertIn("part 2", work.work("resume", path=self.info)["next_action"])

    def test_it_stays_known_whose_idea_a_requirement_was(self):
        self.brief()
        self.fill(level="prototype")
        self.assertIn("FR-1, NFR-1 do not say whose idea they were", " ".join(self.spec()["hints"]))
        plain = spec.accepted(self.doc.read_text(encoding="utf-8"))
        told = REQUIREMENTS.replace("reads that it is gone.", "reads that it is gone.\n  - From: user").replace("on the server.", "on the server.\n  - **From**: Proposed, since nobody waits.\n    Longer than that")
        self.fill({3: told})
        text = self.doc.read_text(encoding="utf-8")
        found = spec.requirements(text)[0]
        self.assertEqual((found["FR-1"].origin, found["NFR-1"].origin), ("user", "Proposed, since nobody waits. Longer than that"))
        self.assertEqual(spec.accepted(text), plain)  # an older acceptance goes on counting
        said = self.spec()
        self.assertEqual(said["proposed"], ["NFR-1: The plan of seats appears quickly."])
        self.assertNotIn("whose idea", " ".join(said.get("hints", [])))
        self.approve()
        self.assertNotIn("proposed", self.spec())  # the user saw it
        self.modules(" | covers: FR-1, NFR-1")
        rows = work._covered(self.info, work._roadmap(self.info)[1], "M1")
        self.assertTrue(rows[0].endswith("the other reads that it is gone."))
        self.assertTrue(rows[1].endswith("measured on the server. (An agent proposed it: it never overrules what the user has or said.)"))
        self.fill({3: REQUIREMENTS.replace("Within 200 ms", "From: the button to the plan within 200 ms").replace("prints 80 names.", "prints 80 names.\n  - From: the list of today")})
        rows = spec.requirements(self.doc.read_text(encoding="utf-8"))[0]
        self.assertEqual((rows["FR-2"].origin, rows["FR-2"].check), ("", "A show with 80 bookings prints 80 names. - From: the list of today"))

    def test_the_words_of_the_user_are_a_source(self):
        self.brief(requirements=["Visitors can book"], source_brief="Visitors can book. Row 37 stays free for the fire brigade.")
        self.fill()
        self.assertIn("overlord/docs/brief.md", self.open())
        listed = self.root / "overlord/docs/specification-sources.md"
        listed.write_text(listed.read_text(encoding="utf-8").replace("text |  |", "text | 3 |"), encoding="utf-8")
        result = self.spec()
        self.assertIn("Row 37", str(result["not_found_again"]))
        self.fill({4: "Any browser. " * 800})
        self.assertNotIn("note", self.spec()["words"])  # a few words always become more

    def test_a_draft_from_before_is_taken_over(self):
        self.info.write_text(self.info.read_text(encoding="utf-8").replace(spec.REQUIRED, ""), encoding="utf-8")
        self.brief(requirements=["Visitors can book", "Visitors can cancel"], constraints=["Works on phones"])
        intake.advance("x", self.info, "1.5", in_scope=["FR-1", "NFR-1"])
        self.assertIn("Ask the user whether they want one", self.spec()["error"])
        self.assertEqual(self.spec(level="prototype")["step"], "1.3")
        found, later = spec.requirements(self.doc.read_text(encoding="utf-8"))
        self.assertEqual(([(i, r.text) for i, r in found.items()], later),
                         ([("FR-1", "Visitors can book"), ("FR-2", "Visitors can cancel"), ("NFR-1", "Works on phones")], ["FR-2"]))

    def test_an_id_of_a_finished_release_keeps_its_meaning(self):
        self.brief()
        self.fill(level="prototype")
        (self.root / spec.FINISHED).parent.mkdir()
        (self.root / spec.FINISHED).write_text("# Finished\n\n- **FR-1**: Book a seat.\n  - Check: By hand.\n  - Done: v0.1\n", encoding="utf-8")
        self.assertIn("FR-1 stands in docs/specification/finished.md", " ".join(self.spec()["open"]))  # before anybody approves it
        (self.root / spec.FINISHED).write_text("# Finished\n\n- **NFR-1**: Fast.\n  - Check: By hand.\n  - Done: v0.1\n", encoding="utf-8")
        self.assertIn("NFR-1 stands in", " ".join(self.spec()["open"]))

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
        filled = self.doc.read_text(encoding="utf-8").replace("\n## 6.", "\n- **FR-1**: the visitor gets a code\n\n## 6.")
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.1.0.0\n\n### [x] M1 Seats | depends: none | gate: x | signoff: 2026-12-01\n", encoding="utf-8")
        self.spec(outcome="passed", markdown="Read.")
        set_cursor(self.info, "5.3", "", "", status="Complete")
        good = self.doc.read_text(encoding="utf-8")
        (self.root / spec.FINISHED).parent.mkdir()
        (self.root / spec.FINISHED).write_text("# Finished\n\n- **FR-8**: Open.\n  - Check: By hand.\n  - Done: v0.0.1\n", encoding="utf-8")
        for old, new in (("a seat that is free", "two seats"), ("Within 200 ms", "Within 2 s"), ("- FR-2, since", "- NFR-1, since it is hard\n- FR-2, since")):
            self.doc.write_text(good.replace(old, new), encoding="utf-8")
            self.assertIn("what the user accepted", work.work("next_release", path=self.info)["error"])
            self.assertFalse((self.root / "overlord/docs/releases/v0.1.0").exists())
        good = good.replace("### 3.2", "- **FR-3**: Visitors can pay.\n  - Check: The money is there.\n\n### 3.2")  # written after the handoff, for the next release
        for text in (good.replace(spec.MADE, ""), good.replace("on the server.", "on the server.\n  - Done: v0.0.1")):
            self.doc.write_text(text, encoding="utf-8")
            self.assertTrue(work.work("next_release", path=self.info)["error"])
        self.doc.unlink()
        told = work.work("next_release", path=self.info)["error"]
        self.assertIn("Bring docs/specification.md back", told)
        self.assertNotIn("--level", told)  # no specification can be made after the handoff
        self.doc.write_text(good, encoding="utf-8")
        accepted = self.root / "overlord/docs/scope-and-acceptance.md"
        marks = accepted.read_bytes()
        self.assertNotIn(b"](", marks)  # the file moves into the archive, where a link would lead nowhere
        accepted.write_text("# Scope and Acceptance\n", encoding="utf-8")
        self.assertIn("has not accepted", work.work("next_release", path=self.info)["error"])
        accepted.write_bytes(marks)
        for place in ("scope-and-acceptance.md", "finished.md"):  # the run stops right after it wrote this file
            def cut(doc, content):
                intake._atomic_write(doc, content)
                if doc.name == place:
                    raise OSError("locked")
            with mock.patch.object(work, "_atomic_write", cut), self.assertRaises(OSError):
                work.work("next_release", path=self.info)
            self.doc.write_text(good.replace("a seat that is free", "two seats"), encoding="utf-8")
            self.assertIn("FR-1", work.work("next_release", path=self.info)["error"])  # still not what was accepted
            self.doc.write_text(good, encoding="utf-8")
        spec.add_source(self.root, spec.SPEC, "overlord/docs/design-record.md")
        listed = self.root / "overlord/docs/specification-sources.md"
        listed.write_text(listed.read_text(encoding="utf-8").replace("text |  |", "text | 4 |"), encoding="utf-8")
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace(spec.FORM + "\n", ""), encoding="utf-8")  # as before v0.14
        result = work.work("next_release", path=self.info)
        self.assertEqual((result.get("error"), result["step"]), (None, "1.3"))
        self.assertIn(spec.FORM, self.doc.read_text(encoding="utf-8"))  # from now on it is asked for the tables and records
        self.assertEqual([row[0] for row in spec.sources(self.root)], ["overlord/docs/releases/v0.1.0/design-record.md"])
        self.assertEqual(spec.reviewed(self.root, "how"), ("", False))  # the next release is read again
        self.assertIn("v0.1.0 handed off; its records are in overlord/docs/releases/v0.1.0/.", self.info.read_text(encoding="utf-8"))
        text = self.doc.read_text(encoding="utf-8")
        self.assertEqual(list(spec.requirements(text)[0]), ["FR-2", "FR-3"])
        self.assertEqual((text.count("[finished.md](specification/finished.md)"), spec.problems(self.root)[0], spec.with_finished(text)), (1, [], text))
        before = spec.finished(self.root)
        self.assertEqual({i: r.done for i, r in before.items()}, {"FR-8": "v0.0.1", "FR-1": "v0.1.0", "NFR-1": "v0.1.0"})  # added to what was there
        self.assertTrue(before["FR-1"].check.endswith("reads that it is gone."))
        self.assertIn("- **FR-1**: the visitor gets a code", spec.finish(filled, ["FR-1"], "v1")[0])  # only section 3 gives its rows away
        self.doc.write_text(text.replace("- FR-2, since the first show sells few seats", "None."), encoding="utf-8")
        intake.advance("", self.info, "1.3", ["Visitors can cancel"])
        text = self.doc.read_text(encoding="utf-8")
        self.assertEqual(list(spec.in_scope(text)), ["FR-2", "FR-3", "FR-9"])
        store = self.root / spec.FINISHED
        store.write_text(store.read_text(encoding="utf-8") + "- **FR-19**: Of long ago.\n  - Check: Yes.\n  - Done: before\n", encoding="utf-8")
        self.assertEqual(intake._id_floors(self.info)["FR"], 19)


class Design(Documents):
    def setUp(self):
        super().setUp()
        self.fill(level="standard")
        intake._atomic_write(*intake._accept(self.info))
        set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Map the flows.")
        self.info.write_text(self.info.read_text(encoding="utf-8").replace("- Tech Stack:", "- Tech Stack: Python"), encoding="utf-8")

    def save(self, text="Interface: nonvisual\n\nThe whole specification is new.\n\n## Patterns\n\nNone\n\n## Decisions\n\n## Assumptions\n"):
        if "## Milestone A First" not in (self.root / "overlord/docs/roadmap.md").read_text(encoding="utf-8"):
            self.modules(" | covers: FR-1, NFR-1")
        return work.work("save_design", path=self.info, markdown=text)

    def test_the_whole_document_before_the_design_is_approved(self):
        self.assertIn("second reader", self.save()["error"])
        self.spec(outcome="passed", markdown="Read.")
        approve = lambda: work.work("approve_design", path=self.info, approved=True)  # noqa: E731
        for covers, says in (("", "No open module covers FR-1, NFR-1"), (" | covers: FR-1, NFR-1, FR-7", "does not have FR-7 in M1"),
                             (" | covers: FR-1, NFR-1 | signoff: 2026-12-01\n\n### [ ] M2 Print | depends: M1 | covers: NFR-1", "No open module covers FR-1.")):  # nobody would build it
            self.modules(covers)
            self.assertIn(says, self.save()["error"])
        self.modules(" | covers: FR-1, NFR-1")
        result = self.save()
        self.assertEqual((result["step"], result["specification"], "requirements_changed" in result), ("2.6", "docs/specification.md", False))
        self.assertIn("Review docs/specification.md", result["next_action"])
        self.assertIn("docs/specification.md", (self.root / "overlord/docs/status.html").read_text(encoding="utf-8"))
        self.modules(" | covers: FR-1, NFR-1, FR-2")
        self.assertEqual([row[:4] for row in work._covered(self.info, work._roadmap(self.info)[1], "M1")], ["FR-1", "NFR-"])  # FR-2 waits for a later release
        self.modules(" | covers: FR-1, NFR-1, FR-3")
        self.assertIn("changed after the user saw it", approve()["error"])  # the plan is a part of it
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("### 3.2", "- **FR-3**: Visitors can cancel.\n\n### 3.2"), encoding="utf-8")
        self.assertIn("FR-3 has no “Check:” line", self.save()["error"])  # also when it is saved again
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("can cancel.", "can cancel.\n  - Check: The seat is free again."), encoding="utf-8")
        self.assertIn("Section 3 differs", self.save()["requirements_changed"])
        work.work("assign", path=self.info, approvals=["2.6=auto"])
        self.save()
        self.assertIn("what the user accepted. The design approval accepts it", work.work("approve_design", path=self.info)["error"])  # the requirements stay theirs
        kept = self.doc.read_bytes()
        self.doc.unlink()
        self.assertIn("work.py spec --level", approve()["error"])
        set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Go on.")
        for action, options in (("propose_stack", {"stack_needs": ["web_ui"]}), ("design_step", {"to_step": "2.2", "markdown": "Flows"}), ("save_design", {"markdown": "Design"})):
            self.assertIn("work.py spec --level", work.work(action, path=self.info, **options)["error"])
        self.doc.write_bytes(kept)
        self.save()
        record = self.root / "overlord/docs/design-record.md"
        saved = record.read_text(encoding="utf-8")
        record.write_text(saved.replace("# Design Record\n\n", f"# Design Record\n\n{work.STACK_PREFIX}Cobol\n\n"), encoding="utf-8")
        self.assertIn("changed after the user saw it", approve()["error"])
        record.write_text(saved, encoding="utf-8")
        self.assertEqual(approve()["step"], "2.7")
        scope = (self.root / "overlord/docs/scope-and-acceptance.md").read_text(encoding="utf-8")
        self.assertRegex(scope, r"<!-- overlord:accepted FR-1=\w+ FR-3=\w+ NFR-1=\w+ -->")  # FR-3 came with the design
        self.assertNotIn("requirements_note", work.work("resume", path=self.info))
        self.assertIn("changed after the second reader", " ".join(self.spec()["hints"]))
        self.spec(level="technical")
        self.assertEqual(spec.reviewed(self.root, "how"), ("", False))  # more was asked for, so it is read again

    def test_the_next_model_is_sent_to_the_specification(self):
        self.assertIn("finish the style guide", work.work("resume", path=self.info)["next_action"])
        work.work("assign", path=self.info, owners=["2.5=codex"])
        self.assertNotIn("finish the style guide", work.work("resume", path=self.info)["next_action"])  # another model does that
        self.assertNotIn("error", work.work("design_step", path=self.info, to_step="2.5", markdown="Flows."))
        self.assertIn("docs/specification.md", work.work("resume", path=self.info)["next_action"])

    def test_what_is_accepted_late_is_read_built_and_checked(self):
        good = self.doc.read_text(encoding="utf-8")
        signed = " | covers: FR-1, NFR-1 | signoff: 2026-12-01"
        paying = "- **FR-4**: Visitors can pay.\n  - Check: The money is there.\n\n### 3.2"
        for at, text, covers, leads in (("5.1", good.replace("200 ms", "20 ms"), signed, "4.1"),
                                        ("5.1", good.replace("### 3.2", paying), signed + "\n\n### [ ] M2 Pay | depends: M1 | covers: FR-4", "3.1"),
                                        ("4.3", good, signed, "4.1"), ("established", good.replace("200 ms", "30 ms"), signed, "established")):
            folder = {"5.1": "5_handoff_and_deployment/1_prepare_deliverable", "4.3": "4_finalization/3_validate_against_scope"}.get(at, "1_intake/established")
            set_cursor(self.info, at, f"overlord/{folder}/skills.md", "Go on.")
            self.doc.write_text(text, encoding="utf-8")
            self.modules(covers)
            self.spec()
            if not spec.reviewed(self.root, "how")[0]:
                self.assertIn("No second reader", self.spec(approved=True)["error"])
                self.spec(outcome="passed", markdown="Read.")
            result = self.spec(approved=True)
            self.assertEqual((result.get("error"), result.get("requirements_accepted"), result["step"]), (None, True, leads))
        self.doc.write_text(good, encoding="utf-8")
        self.modules("")
        self.assertNotIn("requirements_changed", self.spec())  # the modules come with the route that the user chooses
        self.assertIn("No module covers", self.spec(approved=True)["error"])

    def test_a_change_after_the_approval_waits_for_the_user(self):
        self.spec(outcome="passed", markdown="Read.")
        self.save()
        self.modules(" | covers: FR-1, NFR-1")
        self.assertEqual(work.work("approve_design", path=self.info, approved=True)["step"], "2.7")
        accepted, good = self.root / "overlord/docs/scope-and-acceptance.md", self.doc.read_text(encoding="utf-8")
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n## Milestone A First\n\n### [ ] M1 Seats | depends: none | covers: FR-1, NFR-1\n- [x] M1.1 F Book | gate: x\n\n## Backlog\n", encoding="utf-8")
        set_cursor(self.info, "3.7", "overlord/3_development_loop/7_user_check/skills.md", "Show it.")
        self.assertNotIn("requirements_note", work.work("resume", path=self.info))
        self.doc.write_text(good.replace("a seat that is free", "a free seat"), encoding="utf-8")
        before = accepted.read_bytes()
        self.assertIn("what the user accepted: FR-1. Run work.py spec,", work.work("resume", path=self.info)["requirements_note"])  # which notes what they are shown
        self.assertIn("what the user accepted: FR-1.", self.spec()["requirements_changed"])
        for delegated in (False, True):
            self.assertIn("what the user accepted", work.work("gate", path=self.info, item="M1", signoff=True, approved=True, delegated=delegated)["error"])
        self.assertNotIn("accepted", work.work("gate", path=self.info, item="M1")["error"])  # only the signoff waits
        cursor = self.info.read_text(encoding="utf-8")
        for step, phase, place in (("4.3", "validation", "4_finalization/3*"), ("5.1", "handoff", "5_handoff_and_deployment/1*")):
            folder = next((self.root / "overlord").glob(place))
            set_cursor(self.info, step, (folder / "skills.md").relative_to(self.root).as_posix(), "Go on.")
            self.assertIn("what the user accepted", work.work("resume", path=self.info)["requirements_note"])
            with mock.patch.object(work, "_requires_checks", return_value=False):
                self.assertIn("what the user accepted", work.work("checkpoint", path=self.info, phase=phase, outcome="passed", markdown="Fine.", approved=True)["error"])
                self.assertNotIn("what the user accepted", work.work("checkpoint", path=self.info, phase=phase, outcome="failed", markdown="Broken.").get("error", ""))
            set_cursor(self.info, step, (folder / "skills.md").relative_to(self.root).as_posix(), "Go on.")
        with mock.patch.object(work, "_requires_checks", return_value=False):
            self.assertIn("what the user accepted", work.work("checkpoint", path=self.info, phase="handoff", markdown="Handed over.")["error"])  # no outcome is no way around
        self.info.write_text(cursor, encoding="utf-8")
        self.doc.write_text(good.replace("a seat that is free", "any free seat"), encoding="utf-8")
        self.assertIn("not shown", self.spec(approved=True)["error"])  # other words than those shown
        self.spec(approved=True, outcome="passed", markdown="Read.")  # a second reader accepts nothing
        self.assertEqual(accepted.read_bytes(), before)
        self.assertTrue(self.spec(approved=True)["requirements_accepted"])  # shown by the call before
        self.assertNotIn("requirements_changed", self.spec())
        set_cursor(self.info, "5.1", "overlord/5_handoff_and_deployment/1_prepare_deliverable/skills.md", "Hand over.")
        paying = self.doc.read_text(encoding="utf-8").replace("### 3.2", "- **FR-4**: Visitors can pay.\n  - Check: The money is there.\n\n### 3.2")
        self.doc.write_text(paying.replace("  - Check: The money is there.", "  - Check:"), encoding="utf-8")
        self.spec()
        self.assertIn("not complete", self.spec(approved=True)["error"])
        self.doc.write_text(paying, encoding="utf-8")
        self.spec()
        self.modules(" | covers: FR-1, NFR-1 | signoff: 2026-12-01")
        self.assertIn("No module covers FR-4.", self.spec(approved=True)["error"])
        self.modules(" | covers: FR-1, NFR-1 | signoff: 2026-12-01\n\n### [ ] M2 Pay | depends: M1 | covers: FR-4")
        self.assertTrue(self.spec(approved=True)["requirements_accepted"])  # in stage 5 too
        self.assertNotIn("FR-2", work._in_scope(self.info))  # put off
        self.info.write_text(cursor, encoding="utf-8")
        self.modules("")
        signoff = lambda: work.work("gate", path=self.info, item="M1", signoff=True, approved=True)["error"]  # noqa: E731
        marks = accepted.read_bytes()
        accepted.write_text("<!-- overlord:accepted 36da97f2c96e5df3 -->\n", encoding="utf-8")  # damaged
        self.assertIn("what the user accepted: FR-1, FR-4, NFR-1.", signoff())
        accepted.write_text("# Scope and Acceptance\n", encoding="utf-8")
        self.assertIn("has not accepted section 3", signoff())
        accepted.write_bytes(marks)
        self.doc.write_text(paying.replace("- **FR-4**", "- **FR-5**").replace("there.\n", "there.\n  - Done: v0.1\n"), encoding="utf-8")
        self.assertIn("what the user accepted: FR-4, FR-5.", signoff())  # one is gone and one is new, done or not
        self.doc.write_text(paying.replace("**FR-4**", "**FR-1**"), encoding="utf-8")
        self.assertIn("FR-1 stands twice", signoff())
        self.doc.write_text(paying.replace(spec.MADE, ""), encoding="utf-8")  # a file of the project now, not the specification
        self.assertIn("Bring docs/specification.md back", signoff())
        self.doc.unlink()
        self.assertIn("Bring docs/specification.md back", signoff())

    def test_resume_gives_the_step_and_the_requirements_whatever_section_3_says(self):
        good = self.doc.read_text(encoding="utf-8")
        resume = lambda: work.work("resume", path=self.info)  # noqa: E731
        def look(step, note):
            result = resume()
            self.assertIn("- FR-1: A visitor can book a seat", result["accepted_scope"])
            self.assertNotIn("FR-2", result["accepted_scope"])  # put off
            for text, said in ((good.replace("**FR-2**", "**FR-1**"), "FR-1 stands twice"), (good.replace("- FR-2, since", "- FR-1, later\n- NFR-1, later\n- FR-2, since"), "")):
                self.doc.write_text(text, encoding="utf-8")
                result = resume()
                self.assertEqual((result["step"], result.get("error")), (step, None))
                self.assertIn(said, result["accepted_scope"])
                self.assertEqual("requirements_note" in result, note)
            self.doc.write_text(good, encoding="utf-8")
        look("2.1", False)
        self.spec(outcome="passed", markdown="Read.")
        self.save()
        look("2.6", False)
        self.modules(" | covers: FR-1, NFR-1")
        work.work("approve_design", path=self.info, approved=True)
        look("2.7", True)
        self.doc.write_text(good.replace("200 ms", "100 ms"), encoding="utf-8")
        self.spec()
        self.assertTrue(self.spec(approved=True)["requirements_accepted"])  # during setup too
        self.doc.write_text(good, encoding="utf-8")
        set_cursor(self.info, "4.3", "overlord/4_finalization/3_validate_against_scope/skills.md", "Validate.", session="Established Project")
        look("4.3", True)

    def test_only_the_words_of_this_release_count_as_accepted(self):
        text = self.doc.read_text(encoding="utf-8")
        quality = text[text.index("- **NFR-1**"):text.index("### 3.3")]
        moved = text.replace(quality, "").replace("- **FR-1**", quality.strip() + "\n- **FR-1**")
        for same in (moved, text.replace("can book a", "can  book a"), text.replace("80 names", "90 names")):
            self.assertEqual(spec.accepted(same), spec.accepted(text))
        for other in (text.replace("can book a", "can take a"), text.replace("200 ms", "2 s"), text.replace("on the server.", "on the server.\n  - Done: v0.1"), text.replace("- FR-2, since", "- NFR-1, since it is hard\n- FR-2, since")):
            self.assertNotEqual(spec.accepted(other), spec.accepted(text))

    def test_a_design_from_before_the_specification_is_shown_again(self):
        self.spec(outcome="passed", markdown="Read.")
        self.save()
        self.modules(" | covers: FR-1, NFR-1")
        self.info.write_text(intake.SHOWN.sub("", self.info.read_text(encoding="utf-8")), encoding="utf-8")
        self.assertIn("changed after the user saw it", work.work("approve_design", path=self.info, approved=True)["error"])

    def test_a_changed_picture_is_a_changed_document(self):
        self.fill({8: "![Plan](plan.png) ![Far](https://example.com/x.png)"}, level="standard")
        (self.root / "docs/plan.png").write_bytes(png())
        self.doc.write_text(self.doc.read_text(encoding="utf-8") + "\n![Root](/docs/root.png)\n", encoding="utf-8")
        (self.root / "docs/root.png").write_bytes(png())
        before = spec.digest(self.root)
        (self.root / "docs/root.png").write_bytes(png(5))
        self.assertNotEqual(spec.digest(self.root), before)
        self.assertTrue(spec.belongs(self.root, "docs/root.png"))
        before = spec.digest(self.root)
        (self.root / "docs/plan.png").write_bytes(png(5))
        self.assertNotEqual(spec.digest(self.root), before)

    def test_a_source_outside_of_the_project_changes_nothing(self):
        (self.root.parent / "outside.md").write_text("# Mine\n", encoding="utf-8")
        before = self.doc.read_bytes()
        self.assertIn("not a file in it", self.spec(level="technical", files=["../outside.md"])["error"])
        self.assertEqual(self.doc.read_bytes(), before)

    def test_a_visual_project_needs_the_style_guide(self):
        self.spec(outcome="passed", markdown="Read.")
        visual = "Interface: visual\n\n## Patterns\n\nNone\n\n## Decisions\n\n## Assumptions\n"
        self.assertIn("names a standard for accessibility", self.save(visual)["error"])
        self.assertIn("accessibility.md", " ".join(self.spec()["hints"]))
        text = self.doc.read_text(encoding="utf-8")
        self.doc.write_text(text.replace("on the server.", "on the server. The list is accessible to staff only."), encoding="utf-8")
        self.assertEqual(spec.accessible(self.root), "")  # said in passing
        seen = text.replace("### 3.3", "- **NFR-2**: Everybody can use it: WCAG 2.2, level AA.\n  - Check: The automatic test finds nothing.\n\n### 3.3")
        self.doc.write_text(seen.replace("- FR-2, since", "- NFR-2, since only we use it\n- FR-2, since"), encoding="utf-8")
        self.assertEqual(spec.accessible(self.root), "later")  # the user may leave it out
        self.assertIn("Make the style guide", self.save(visual)["error"])
        self.doc.write_text(seen.replace("### 3.3", "- **NFR-3**: Section 508 holds.\n  - Check: By its list.\n\n### 3.3").replace("- FR-2, since", "- NFR-3, since no office uses it\n- FR-2, since"), encoding="utf-8")
        self.assertEqual(spec.accessible(self.root), "yes")  # one standard is left out, the other one stays
        self.doc.write_text(seen, encoding="utf-8")
        self.assertEqual(spec.accessible(self.root), "yes")
        self.assertIn("Make the style guide", self.save(visual)["error"])
        self.assertIn("2. Color is open", " ".join(self.spec("style", level="prototype")["open"]))
        guide = self.root / "docs" / "style-guide.md"
        head, sections, rest = spec._split(guide.read_text(encoding="utf-8"))
        for section in sections.values():
            section.body = "Plain and calm."
        sections[2].body = ("### Tokens\n\n| Token | Dark | Light | Used for |\n|---|---|---|---|\n| canvas | #12101D | #F5F3FB | Window |\n| text | #FFFFFF | #8A8A8A | Words, as on #FFF |\n\n"
                            "### Contrast pairs\n\n| Foreground | Background | Least |\n|---|---|---|\n| text | canvas | 4.5 |")
        guide.write_text(spec._joined(head, sections, rest), encoding="utf-8")
        self.assertIn("3. Typography needs the table", self.save(visual)["error"])
        sections[3].body = ("| Token | Typeface | Weight | Size | Line height | Used for |\n|---|---|---|---|---|---|\n| heading-l | Tektur, Segoe UI | 700 | 28 px | 36 px | Page title |\n"
                            "| body | Inter | 400 | 14 px | 21 px | |\n\nTektur and Inter: SIL OFL 1.1.")
        sections[4].body = "| Token | Value | Used for |\n|---|---|---|\n| space-1 | 4 px | |\n| radius-control | `0.5 rem` | Buttons |"
        guide.write_text(spec._joined(head, sections, rest), encoding="utf-8")
        good = guide.read_text(encoding="utf-8")
        for old, new, says in (("Light |", "Forest |", "(Forest) has a contrast"), ("#8A8A8A", "rgb(0,0,0)", "text (light): write the color as"), ("| #", "| no ", "need values like")):
            guide.write_text(good.replace(old, new), encoding="utf-8")
            self.assertIn(says, self.save(visual)["error"])
        guide.write_text(good.replace("#8A8A8A", "dark"), encoding="utf-8")
        self.assertIn("text has no color like #12AB34 in the column Light", self.save(visual)["error"])
        for old, new, says in (("| canvas | 4.5", "| canvas | 2", "WCAG 2.2 asks"), ("| body |", "| Body Text |", "in lower case"), ("| body |", "| heading-l |", "stands twice"),
                               ("| 14 px |", "| small |", "body needs a typeface"), ("| 4 px |", "| tiny |", "space-1 needs a value such as 8 px")):
            guide.write_text(good.replace("#8A8A8A", "#12101D").replace(old, new), encoding="utf-8")
            self.assertIn(says, self.save(visual)["error"])
        guide.write_text(good, encoding="utf-8")
        self.assertIn("text on canvas (Light) has a contrast of 3.14, and needs 4.5", self.save(visual)["error"])
        guide.write_text(guide.read_text(encoding="utf-8").replace("#8A8A8A", "#12101D"), encoding="utf-8")
        (self.root / "overlord/docs/look").mkdir()
        for made in ("", "direction-a.png", "direction-a-rest.png", "direction-b.png"):  # one direction is no choice, nor is the same picture twice
            if made:
                (self.root / "overlord/docs/look" / made).write_bytes(png(width=1200 if "rest" in made else 1280))
            self.assertIn("Draw two directions first", self.save(visual)["error"])
        (self.root / "overlord/docs/look/direction-a-rest.png").unlink()
        (self.root / "overlord/docs/look/direction-b.png").write_bytes(b"no picture")
        self.assertIn("direction-b.png must be a PNG", self.save(visual)["error"])
        (self.root / "assets").mkdir()
        (self.root / "assets" / "my logo.svg").write_text("<svg/>", encoding="utf-8")
        sections[1].body = "The logo: ![Logo](<../assets/my logo.svg>), never `![x](no.png)`."
        sections[12].body = "![Colors and parts](/docs/style-guide.png)"
        sections[2].body = sections[2].body.replace("#8A8A8A", "#12101D")
        guide.write_text(spec._joined(head, sections, rest), encoding="utf-8")
        self.assertIn("leads nowhere", self.save(visual)["error"])
        (self.root / "docs" / "style-guide.png").write_bytes(png())
        self.modules(" | covers: FR-1, NFR-1, NFR-2")
        with_picture = guide.read_text(encoding="utf-8")
        guide.write_text(with_picture.replace(sections[12].body, "Direction A, since it comes from the river."), encoding="utf-8")
        for line in ("Look: given by the pages that exist", "**Look:** given", "- Look: given", "* **Look**: given", "Look: **Given** by their site", "> look: “given by the logo”"):
            given = self.save(visual.replace("visual\n", f"visual\n{line}\n", 1))
            self.assertEqual((given.get("error"), given.get("look_files")), (None, []), line)  # the guide is text, and a look that exists needs no directions
        for line in ("Look:", "**Look:**", "- Look: ", "- Look: direction A, the river", "Look: free, nothing exists yet", "Look: not given", "Outlook: given"):
            self.assertIn("direction-b.png must be a PNG", self.save(visual.replace("visual\n", f"visual\n{line}\n", 1))["error"], line)
        (self.root / "overlord/docs/look/direction-b.png").write_bytes(png(width=1200))
        for line in ("", "Look: free\n", "Look: direction c\n"):
            self.assertIn("which direction was chosen, such as “Look: direction a, since", self.save(visual.replace("visual\n", f"visual\n{line}", 1))["error"], line)
        visual = visual.replace("visual\n", "visual\n- **Look:** Direction B, the river; direction A was dull\n", 1)
        guide.write_text(with_picture, encoding="utf-8")
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("### [ ] M1", "### [x] M7 Old | depends: none | gate: x | signoff: 2026-12-01\n\n### [ ] M1"), encoding="utf-8")
        saved = self.save(visual)
        self.assertEqual((saved.get("error"), saved.get("ui_plan_file")), (None, "docs/style-guide.md"))
        self.assertEqual(saved["look_files"], ["overlord/docs/look/direction-a.png", "overlord/docs/look/direction-b.png"])
        seen = "the look, chosen for them: look/direction-b.png; the other direction: look/direction-a.png"
        kept = {file: file.read_bytes() for file in (self.info, board, self.root / "overlord/_config/assignments.md")}
        for session, approval, note in ("New Project", {"approved": True}, 0), ("New Project", {}, 1), (intake.NEXT_RELEASE, {}, 1), ("Established Project", {}, 1):  # on auto nobody saw it, and the release waits for that
            work.work("assign", path=self.info, approvals=["1=auto", "2.6=auto"])
            self.info.write_text(self.info.read_text(encoding="utf-8").replace("- Session type: New Project", f"- Session type: {session}"), encoding="utf-8")
            self.assertEqual(work.work("approve_design", path=self.info, **approval)["step"], "2.7")
            self.assertEqual([seen in line for line in board.read_text(encoding="utf-8").splitlines() if line.startswith("### ")], [False, bool(note)])
            for file, was in kept.items():
                file.write_bytes(was)
        made = json.loads((self.root / spec.TOKENS).read_text(encoding="utf-8"))
        self.assertEqual(made["color"]["dark"], {"$type": "color", "canvas": {"$value": {"colorSpace": "srgb", "components": [0.0706, 0.0627, 0.1137], "hex": "#12101d"}, "$description": "Window"},
                                                 "text": {"$value": {"colorSpace": "srgb", "components": [1.0, 1.0, 1.0], "hex": "#ffffff"}, "$description": "Words, as on #FFF"}})
        self.assertEqual(made["text"]["heading-l"]["$value"], {"fontFamily": ["Tektur", "Segoe UI"], "fontWeight": 700, "fontSize": {"value": 28, "unit": "px"},
                                                               "letterSpacing": {"value": 0, "unit": "px"}, "lineHeight": 1.2857})
        self.assertEqual(made["size"], {"$type": "dimension", "space-1": {"$value": {"value": 4, "unit": "px"}},
                                        "radius-control": {"$value": {"value": 0.5, "unit": "rem"}, "$description": "Buttons"}})
        guide.write_text(guide.read_text(encoding="utf-8").replace("| 4 px |", "| 5 px |"), encoding="utf-8")
        self.assertTrue(spec.tokens_stale(self.root))
        chapter = self.root / "docs" / "style-guide" / "type.md"
        chapter.parent.mkdir()
        whole = guide.read_text(encoding="utf-8")
        chapter.write_text("# Type\n\n" + sections[3].body, encoding="utf-8")
        guide.write_text(whole.replace(sections[3].body, "See [type](style-guide/type.md)."), encoding="utf-8")
        linked = guide.read_text(encoding="utf-8")
        guide.write_text(linked.replace("## 5. Components\n\n", "## 5. Components\n\n[Type](style-guide/type.md)\n\n| Token | Used by |\n|---|---|\n| canvas | Window |\n\n"), encoding="utf-8")
        self.assertEqual(self.spec("style")["open"], [])
        self.assertIn("heading-l", (self.root / spec.TOKENS).read_text(encoding="utf-8"))
        self.assertFalse(spec.tokens_stale(self.root))
        chapter.rename(chapter.with_name("type scale.md"))
        guide.write_text(linked.replace("style-guide/type.md", "style-guide/type%20scale.md"), encoding="utf-8")
        self.assertEqual(self.spec("style")["open"], [])
        guide.write_text(whole, encoding="utf-8")
        for text in ("{}", '{"madeFrom": "figma"}', '{"$extensions": []}', "no json, but madeFrom"):
            (self.root / spec.TOKENS).write_text(text, encoding="utf-8")
            self.assertIn("project's own", self.spec("style")["error"])
            self.assertEqual((self.root / spec.TOKENS).read_text(encoding="utf-8"), text)
        (self.root / spec.TOKENS).unlink()
        self.assertEqual(self.spec("style")["tokens"], spec.TOKENS)
        self.assertTrue((self.root / spec.TOKENS).is_file())
        for shown in (self.root / "docs" / "style-guide.png", self.root / "assets" / "my logo.svg"):  # also a picture within a line
            shown.write_bytes(png(5) if shown.suffix == ".png" else b"<svg><path/></svg>")
            self.assertIn("changed", work.work("approve_design", path=self.info, approved=True)["error"])
            self.save(visual)
        self.spec(outcome="failed", markdown="FR-1 and 5 contradict each other.")
        self.assertIn("found mistakes", work.work("approve_design", path=self.info, approved=True)["error"])
        self.spec(outcome="passed", markdown="Corrected.")
        self.assertEqual(work.work("approve_design", path=self.info, approved=True)["step"], "2.7")


class Late(Documents):
    def test_a_repair_of_a_finished_release_knows_its_requirement(self):
        self.fill(level="prototype")
        rest, moved = spec.finish(self.doc.read_text(encoding="utf-8"), ["FR-1"], "v0.1")
        self.doc.write_text(rest, encoding="utf-8")
        store = self.root / spec.FINISHED
        store.parent.mkdir()
        store.write_text("# Finished\n\n" + moved + "\n", encoding="utf-8")
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 Seats | depends: none | covers: FR-1, NFR-1\n", encoding="utf-8")
        told = work._covered(self.info, work._roadmap(self.info)[1], "M1")
        self.assertTrue(told[0].startswith("FR-1: A visitor can book a seat that is free. Check: With one seat left"))
        self.assertTrue(told[1].startswith("NFR-1: The plan of seats appears quickly. Check:"))

    def test_a_broken_style_guide_does_not_stop_the_work(self):
        self.fill(level="prototype")
        self.spec("style", level="prototype")
        guide = self.root / "docs/style-guide.md"
        guide.write_text(guide.read_text(encoding="utf-8") + "\n## 2. Color\n\nAgain.\n", encoding="utf-8")
        (self.root / spec.TOKENS).write_text('{"$extensions": {"overlord": {"madeFrom": ""}}}', encoding="utf-8")
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 Seats | depends: none\n", encoding="utf-8")
        set_cursor(self.info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
        result = work.work("resume", path=self.info)
        self.assertEqual(result["step"][0], "3")
        self.assertIn("cannot be read", result["tokens_note"])

    def test_a_late_specification_begins_with_what_was_accepted(self):
        (self.root / "overlord/docs/scope-and-acceptance.md").write_text(
            "# Scope\n\n<!-- overlord-scope:start -->\n## In Scope\n\n- FR-1: Book a seat\n  - Acceptance check: By hand.\n- NFR-2: Works on phones\n"
            "  - Acceptance check: Verify this in the delivered project: Works on phones\n\n## Deferred\n\n- FR-3: Cancel\n\n<!-- overlord-scope:end -->\n\nMy own note.\n", encoding="utf-8")
        for release, rows in (("v0.2", "- FR-8: Print\n  - Acceptance check: On paper.\n- FR-1: Book\n- FR-9: Pay cash\n"), ("v0.10", "- FR-9: Pay\n  - Acceptance check: Verify this in the delivered project: Pay\n\n## Deferred\n\n- FR-7: Refund\n- FR-6: Book a seat\n")):
            old = self.root / "overlord/docs/releases" / release / "scope-and-acceptance.md"
            old.parent.mkdir(parents=True)
            old.write_text(f"# Scope\n\n## In Scope\n\n{rows}", encoding="utf-8")
        set_cursor(self.info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] M1 Seats | depends: none\n", encoding="utf-8")
        with mock.patch.object(work, "_atomic_write", side_effect=OSError("locked")):
            self.assertIn("locked", self.spec(level="prototype")["error"])
        self.doc.unlink(missing_ok=True)
        self.spec(level="prototype")
        found, later = spec.requirements(self.doc.read_text(encoding="utf-8"))
        self.assertEqual((list(found), later), (["FR-1", "FR-3", "FR-7", "NFR-2"], ["FR-3", "FR-7"]))  # FR-7 waited since the last release, and FR-6 is FR-1 now
        self.assertEqual((found["FR-1"].check, found["NFR-2"].check), ("By hand.", ""))  # the second one says nothing
        self.assertEqual([(r.id, r.text, r.check, r.done) for r in spec.finished(self.root).values()], [("FR-8", "Print", "On paper.", "v0.2"), ("FR-9", "Pay", "", "v0.10")])
        self.assertTrue((self.root / spec.FINISHED).read_text(encoding="utf-8").startswith("# Finished requirements"))
        self.assertEqual(self.open().count("finished.md"), 0)
        self.assertEqual(self.doc.read_text(encoding="utf-8").count("[finished.md](specification/finished.md)"), 1)
        self.assertIn("has not accepted", work.work("gate", path=self.info, item="M1", signoff=True, approved=True)["error"])  # the new document counts from now on
        self.modules(" | covers: FR-1, NFR-2, FR-8 | signoff: 2026-12-01")  # built before, and FR-8 by an earlier release
        self.fill({3: REQUIREMENTS.replace("NFR-1", "NFR-2").replace("- **FR-2**", "- **FR-3**").replace("- FR-2, since", "- FR-3, since")})
        (self.root / "overlord/docs/specification-sources.md").unlink(missing_ok=True)
        for _ in range(2):
            self.spec(outcome="passed", markdown="Read.")
            self.assertTrue(self.spec(approved=True)["requirements_accepted"])
            accepted = self.root / "overlord/docs/scope-and-acceptance.md"
            scope = accepted.read_text(encoding="utf-8")
            accepted.write_text(scope.replace("FR-1=", "FR-1=0"), encoding="utf-8")
        self.assertRegex(scope, r"(?s)^# Scope\n\n<!-- overlord-scope:start -->\n.*<!-- overlord:accepted FR-1=\w+ NFR-2=\w+ -->\n<!-- overlord-scope:end -->\n\nMy own note\.\n$")
        self.assertNotIn("Book a seat", scope)
        self.doc.unlink()
        finished = (self.root / spec.FINISHED).read_bytes()
        self.spec(level="prototype")
        self.assertEqual((self.root / spec.FINISHED).read_bytes(), finished)  # taken over once
        self.assertIn("FR-7", spec.requirements(self.doc.read_text(encoding="utf-8"))[1])  # and it still waits

    def test_a_release_may_have_nothing_in_scope(self):
        self.fill({3: re.sub(r"- \*\*N?FR-1\*\*.*?(?=\n- \*\*|\n\n)", "", REQUIREMENTS, flags=re.S)}, level="prototype")  # FR-2 alone, and put off
        (self.root / spec.FINISHED).parent.mkdir()
        (self.root / spec.FINISHED).write_text("# Finished\n\n- **FR-1**: Book a seat.\n  - Check: By hand.\n  - Done: before\n", encoding="utf-8")
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.1.0.0\n\n### [x] M1 Seats | depends: none | gate: x | signoff: 2026-12-01\n", encoding="utf-8")
        set_cursor(self.info, "4.3", "overlord/4_finalization/3_validate_against_scope/skills.md", "Validate.")
        self.assertIn("has not accepted section 3", work.work("resume", path=self.info)["requirements_note"])
        self.assertIn("requirements_changed", self.spec())
        self.assertTrue(self.spec(approved=True)["requirements_accepted"])
        self.assertNotIn("requirements_note", work.work("resume", path=self.info))
        text = self.doc.read_bytes()
        self.doc.unlink()
        self.assertIn("Bring docs/specification.md back", work.work("resume", path=self.info)["requirements_note"])
        self.doc.write_bytes(text)
        set_cursor(self.info, "5.3", "", "", status="Complete")
        result = work.work("next_release", path=self.info)
        self.assertEqual((result.get("error"), result["step"]), (None, "1.3"))

    def test_everything_may_be_finished_later_on(self):
        self.fill({3: REQUIREMENTS.replace("is gone.", "is gone.\n  - Done: v0.0.1").replace("on the server.", "on the server.\n  - Done: v0.0.1")}, level="prototype")
        self.assertEqual(self.open(), "")
        self.assertIn("at least one functional", " ".join(spec.problems(self.root, parts=("what",))[0]))  # a release begins with something


class Everybody(Documents):
    def test_a_module_with_screens_is_tried_before_its_review(self):
        self.fill({3: REQUIREMENTS.replace("### 3.3", "- **NFR-2**: WCAG 2.2, level AA.\n  - Check: Nothing found.\n\n### 3.3")}, level="prototype")
        module = lambda ui: SimpleNamespace(id="M1", fields={"ui": ui})  # noqa: E731
        brief = self.root / "overlord/docs/modules/M1.md"
        brief.parent.mkdir(exist_ok=True)
        work._tried_by_hand(self.info, module("none"))
        for text in ("# M1\n", "# M1\n\n## Accessibility\n\n## Patterns\n\nNone\n", "# M1\n\n## Accessibility\n\nTBD\n"):
            brief.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "what nobody tested"):
                work._tried_by_hand(self.info, module("planned"))
        brief.write_text("# M1\n\n## Accessibility\n\n### Keyboard\n\nTab goes from seat to seat.\n", encoding="utf-8")
        work._tried_by_hand(self.info, module("planned"))
        brief.unlink()
        (self.root / "overlord/docs/roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n### [x] M1 Seats | depends: none | ui: planned\n- [x] M1.1 F Book\n", encoding="utf-8")
        set_cursor(self.info, "3.6", "overlord/3_development_loop/6_validate_module/skills.md", "Review.")
        intake._atomic_write(*intake._accept(self.info))
        self.assertIn("what nobody tested", work.work("review", path=self.info, item="M1")["error"])  # before the reviewer begins
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("- FR-2, since", "- NFR-2, only we use it\n- FR-2, since"), encoding="utf-8")
        self.assertIn("what the user accepted", work.work("review", path=self.info, item="M1")["error"])  # until the user agrees
        intake._atomic_write(*intake._accept(self.info))
        work._tried_by_hand(self.info, module("planned"))

    def test_only_the_standard_documents_are_committed_by_themselves(self):
        docs = self.root / "docs"
        docs.mkdir(exist_ok=True)
        self.doc.write_text("# What we want\n", encoding="utf-8")
        mine = ["docs/specification.md", "docs/specification-original.md", "docs/specification/notes.md", "docs/style-guide.tokens.json", "docs/style-guide.md"]
        self.assertEqual([name for name in mine if spec.belongs(self.root, name)], [])
        self.doc.unlink()
        self.fill({8: "![Plan](specification/plan%201.png) ![Look](look.png)"}, level="standard")
        (docs / "specification").mkdir()
        (docs / "specification/plan 1.png").write_bytes(png())
        self.assertEqual([name for name in (*mine, spec.FINISHED, "docs/specification/plan 1.png", "docs/specification/other.png", "docs/look.png", "docs/other.png", "src/look.png") if spec.belongs(self.root, name)],
                         ["docs/specification.md", "docs/specification/notes.md", spec.FINISHED, "docs/specification/plan 1.png", "docs/look.png"])
        git = lambda *args: subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b.c", *args], cwd=self.root, check=True, capture_output=True, encoding="utf-8").stdout  # noqa: E731
        git("init", "-q")
        (self.root / "app.py").write_text("print(1)", encoding="utf-8")
        with mock.patch.dict(os.environ, GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@b.c", GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@b.c"):
            self.assertIn("committed", work._commit(self.info, "M1: Seats", []))
        saved = git("show", "--name-only", "--format=").splitlines()
        self.assertEqual([name in saved for name in ("docs/specification.md", "overlord/agent.md", "app.py")], [True, True, False])


class Tokens(unittest.TestCase):
    def guide(self, **sections):
        return "# A\n\nLevel: standard\n\n" + "".join(f"## {number[1:]}. Title\n\n{body}\n\n" for number, body in sections.items())

    def test_colors_that_let_light_through(self):
        text = self.guide(_2="| Token | Dark | Notes | Purpose |\n|---|---|---|---|\n| **canvas** | #000000 | As #FFF | Window |\n| muted | #FFFFFF80 | | |\n| shade | #00000080 | | |\n\n"
                             "### More\n\n| Token | Light | Dark |\n|---|---|---|\n| error | #B00020 | #FF929E |\n\n"
                             "### Contrast pairs\n\n| Foreground | Background | Least |\n|---|---|---|\n| muted | canvas | 4.5 |\n| muted | canvas | 6 |\n| error | shade | 4.5 |")
        made, wrong = spec.tokens(text)
        self.assertEqual((wrong, list(made["color"])), ([], ["dark", "light"]))
        self.assertEqual(made["color"]["dark"]["muted"]["$value"], {"colorSpace": "srgb", "components": [1.0, 1.0, 1.0], "hex": "#ffffff", "alpha": 0.502})
        self.assertEqual(made["color"]["dark"]["error"]["$value"]["hex"], "#ff929e")  # each table in its own order
        said = " ".join(spec._colors(text))
        self.assertIn("muted on canvas (Dark) has a contrast of 5.32, and needs 6", said)
        self.assertNotIn("needs 4.5", said)
        self.assertIn("needs 5.5", " ".join(spec._colors(text.replace("| canvas | 6 |", "| canvas | 5,5 |"))))
        self.assertIn("shade (Dark) lets through", said)
        for cell in ("#000000 at 60 %", "rgba(0, 0, 0, 0.5)", "black"):
            self.assertIn("write the color as", " ".join(spec.tokens(text.replace("#00000080", cell))[1]))

    def test_type_and_sizes(self):
        row = "| Token | Typeface | Weight | Size | Line height | Letter spacing |\n|---|---|---|---|---|---|\n| body | Inter | 400 | {} | {} | {} |"
        for size, line, spacing, value, factor, apart in (
            ("14 px", "1.5", "0.5 px", 14, 1.5, 0.5), ("0.875 rem", "1.4", "", 0.875, 1.4, 0), ("16px", "24px", "-0.2px", 16, 1.5, -0.2), ("1 rem", "1.25 rem", "normal", 1, 1.25, 0)):
            with self.subTest(size=size, line=line):
                made, wrong = spec.tokens(self.guide(_3=row.format(size, line, spacing)))
                self.assertEqual(wrong, [])
                body = made["text"]["body"]["$value"]
                self.assertEqual((body["fontSize"]["value"], body["lineHeight"], body["letterSpacing"]["value"]), (value, factor, apart))
        for size, line in (("0 px", "20 px"), ("14", "20 px"), ("14 px", "1 rem")):
            self.assertIn("body needs a typeface", " ".join(spec.tokens(self.guide(_3=row.format(size, line, "")))[1]))
        self.assertIn("a letter spacing such as", " ".join(spec.tokens(self.guide(_3=row.format("14 px", "1.5", "-0.02em")))[1]))
        made, wrong = spec.tokens(self.guide(_4="| Token | Value |\n|---|---|\n| radius-none | 0 |\n\nAnd:\n\n| Token | Value |\n|---|---|\n| space-1 | 4px |",
                                             _10="| Token | Value |\n|---|---|\n| icon | 16 px |"))
        self.assertEqual((wrong, {name: one["$value"]["value"] for name, one in made["size"].items() if name[0] != "$"}), ([], {"radius-none": 0, "space-1": 4, "icon": 16}))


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


@unittest.skipUnless(shutil.which(ui_preview.find_browser() or "none"), "needs Chromium")
class Pictures(unittest.TestCase):
    def test_a_picture_is_as_high_as_the_page_seen_in_a_usual_window(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        (root / "overlord/docs").mkdir(parents=True)
        page = lambda *parts: (root / "a.html").write_text("<!doctype html><meta charset=utf-8><style>body { margin: 0 }</style>" + "".join(  # noqa: E731
            f'<div style="height: {one}"></div>' for one in parts) + "<script>new IntersectionObserver((seen) => seen.some((one) => one.isIntersecting) && (document.querySelector('div:last-of-type')"
            ".style.height = '100px')).observe(document.querySelector('div:last-of-type'))</script>", encoding="utf-8")
        size = lambda **more: [ui_preview.capture(root, "a.html", 500, more.get("height"), False, "look/a.png").get(one) for one in ("width", "height", "hint")]  # noqa: E731
        page("100vh", "700px", "1px")  # the last one grows when somebody has scrolled there
        self.assertEqual(size(), [500, 1600, None])
        self.assertEqual(size(height=900), [500, 900, None])
        page("20000px", "1px")
        self.assertEqual(size(), [500, 16384, "The page is 20001 px high, and a picture ends at 16384."])
        self.assertTrue((root / "overlord/docs/look/a.png").is_file())
        with self.assertRaises(ValueError):
            size(height=5000)


NODE = shutil.which("node")


@unittest.skipUnless(NODE and subprocess.run([NODE, "-e", "process.exit(process.features.typescript ? 0 : 1)"]).returncode == 0, "needs a Node.js that runs TypeScript")
class Plugins(Documents):
    """The OpenCode plugins, run in Node.js with a stand-in for OpenCode that notes which files they ask for."""
    RUN = """
        const [, , name, tool, text, input] = process.argv
        const plugin = (await import(`./.opencode/plugins/${name}/index.ts`)).default, asked = [], tools = {}, hooks = {}
        await plugin.setup({
          permission: { assert: async ({ action, resources }) => { asked.push(...resources.map((file) => `${action} ${file.replaceAll("\\\\", "/")}`)) } },
          session: { hook: async (name, run) => { hooks[name] = run }, synthetic: async () => {}, context: async () => [{ type: "user", text },
            { type: "assistant", agent: "overlord", finish: "stop", content: [{ type: "text", text: "Done." }] }] },
          tool: { transform: async (change) => change({ add: (made) => { tools[made.name] = made } }) },
        })
        const request = { sessionID: "s", agent: "overlord", messages: [{ role: "user", content: text }], system: [], tools: { overlord_work: { input: { properties: {} } }, ...tools, shell: {} } }
        const { content } = tool ? await tools[tool].execute(JSON.parse(input), { ...request, messageID: "m", id: "i" }) : await (hooks.context?.(request) ?? hooks["experimental.idle"]({ sessionID: "s", background: [] })) ?? {}
        console.log(JSON.stringify([content ? JSON.parse(content) : { told: request.system.map((part) => part.text).join() }, asked]))"""
    TURNS = """
        import { readdirSync } from "node:fs"
        const [, , provider, turns] = process.argv, hooks = [], tools = {}, history = [], messages = [], seen = []
        for (const name of readdirSync(".opencode/plugins").sort()) await (await import(`./.opencode/plugins/${name}/index.ts`)).default.setup({
          permission: { assert: async () => {} },
          session: { hook: async (name, run) => { if (name === "context") hooks.push(run) }, synthetic: async () => {}, context: async () => history },
          tool: { transform: async (change) => change({ add: (made) => { tools[made.name] = made } }) },
        })
        for (const [text, calls] of JSON.parse(turns)) {
          const turn = { tools: [], system: [], messages: [], answers: [] }
          const ask = async () => {
            const request = { sessionID: "s", agent: "overlord", model: { id: "m", providerID: provider }, messages: structuredClone(messages), system: [{ type: "text", text: "# Overlord ICM" }],
              tools: { ...Object.fromEntries(Object.values(tools).map(({ name, description, input }) => [name, structuredClone({ description, input })])), shell: {} } }
            for (const run of hooks) await run(request)
            for (const part of ["tools", "system", "messages"]) turn[part].push(JSON.stringify(request[part]))
            if (turn.messages.at(-1) !== JSON.stringify(messages)) throw new Error("A hook changed the messages.")
          }
          history.push({ type: "user", text }), messages.push({ role: "user", content: text })
          await ask()
          for (const [name, input] of calls) {
            const { content } = await tools[name].execute(input, { sessionID: "s", agent: "overlord", messageID: "m", id: "i" })
            history.push({ type: "assistant", agent: "overlord", finish: "tool-calls", content: [{ type: "tool", name, state: { status: "completed", input, content: [{ type: "text", text: content }] } }] })
            messages.push({ role: "assistant", content: [{ type: "text", text: "Hello, I am Overlord." }] }, { role: "tool", content: [{ type: "tool-result", name, result: { type: "text", value: content } }] })
            turn.answers.push(content[0] === "{" ? JSON.parse(content) : { error: content })
            await ask()
          }
          seen.push(turn)
        }
        console.log(JSON.stringify(seen))"""
    LOG = """if 1:
        import os, sys
        log = open(os.path.join(os.path.dirname(__file__), "opened"), "a", encoding="utf-8")
        looks = sys.orig_argv[-2].endswith("intake.py") and sys.orig_argv[-1] == "resume" or any("ui_preview.py" in one for one in sys.orig_argv)
        def note(event, args):
            if looks and args and str(args[0]).endswith(("specification.md", "style-guide.md")):
                return  # only for the mark of the document
            if event == "open" and isinstance(args[0], (str, os.PathLike)) and args[1] != "a" and not os.path.isdir(args[0]):
                print("edit" if "w" in (args[1] or "r") else "read", os.path.abspath(args[0]).replace(os.sep, "/"), file=log, flush=True)
            elif event == "os.rename":
                print("edit", os.path.abspath(args[1]).replace(os.sep, "/"), file=log, flush=True)
        sys.addaudithook(note)"""

    def setUp(self):
        super().setUp()
        shutil.copytree(Path(__file__).resolve().parents[1] / ".opencode", self.root / ".opencode", ignore=shutil.ignore_patterns("node_modules"))
        stand_in = self.root / "node_modules/@opencode/plugin"
        stand_in.mkdir(parents=True)
        (stand_in / "package.json").write_text('{"type": "module", "exports": "./index.js"}', encoding="utf-8")
        (stand_in / "index.js").write_text("export const Plugin = { define: (plugin) => plugin }", encoding="utf-8")
        (self.root / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        (self.root / "run.mjs").write_text(self.RUN, encoding="utf-8")
        (self.root / "node_modules/sitecustomize.py").write_text(self.LOG, encoding="utf-8")

    def call(self, plugin, tool, text="", **data):
        """What the tool answers, or without a tool what the model is told before it answers, and the project's files that were asked for."""
        opened = self.root / "node_modules/opened"
        opened.unlink(missing_ok=True)
        done = subprocess.run([NODE, "run.mjs", plugin, tool, text, json.dumps(data)], cwd=self.root, capture_output=True, encoding="utf-8",
                              env={**os.environ, "OVERLORD_BROWSER": "no-browser", "PYTHONPATH": str(opened.parent)})
        self.assertEqual(done.returncode, 0, done.stderr)
        answer, asked = json.loads(done.stdout)
        asked = {one.replace(self.root.as_posix() + "/", "") for one in asked}
        # What Python opens is asked for itself or with its folder.
        used = {one.replace(self.root.as_posix() + "/", "") for one in opened.read_text(encoding="utf-8").splitlines()} if opened.exists() else set()
        self.assertEqual({one for one in used if re.match(r"\w+ (overlord/)?docs/(?!(.*/)?tmp\w+$)|\w+ overlord/tooling/info.md", one)
                          and not any(one == path or one.startswith(path + "/") for path in asked)}, set(), (plugin, tool, data))
        return answer, asked

    def edits(self, asked):
        return {one[5:] for one in asked if one.startswith("edit ")}

    def test_the_requirements_go_into_the_document_that_the_project_uses(self):
        info, scope, lists = "overlord/tooling/info.md", "overlord/docs/scope-and-acceptance.md", {f"overlord/docs/{kind}-requirements.md" for kind in ("functional", "nonfunctional")}
        before = self.info.read_bytes()
        for older, own, made in ((False, "docs/specification.md", {"overlord/docs/brief.md", "overlord/docs/specification-sources.md"}), (True, intake.DRAFT_FILE, set())):
            with self.subTest(older=older):
                if older:
                    self.doc.write_text("# What we want\n", encoding="utf-8")  # a file of the project with the same name
                    self.info.write_bytes(before.replace(spec.REQUIRED.encode(), b""))
                answer, asked = self.call("overlord-intake", "overlord_intake", "Book a seat", action="advance", step="1.1", answer="new", purpose="Seats for a theatre",
                                  requirements=["Visitors can book a seat"], constraints=[])
                self.assertEqual("# 1.3" in answer.get("step_instructions", ""), not older)
                self.assertEqual(self.edits(asked), {info, own, *made})
                if not older:
                    self.fill(level="prototype")
                    listed = self.root / "overlord/docs/specification-sources.md"
                    listed.write_text(re.sub(r"\|[^|\n]*\|$", "| 3 |", listed.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
                    self.spec()
                told, asked = self.call("overlord-intake", "", "Please change FR-1")
                self.assertEqual(asked, {f"read {info}", f"read {own}"})
                self.assertEqual("Edit docs/specification.md itself" in told["told"], not older)
                told, asked = self.call("overlord-intake", "", "approve requirements")
                self.assertIn("The user approved this draft", told["told"])
                self.assertIn("Visitors can book a seat" if older else "A visitor can book a seat", told["told"])
                answer = self.call("overlord-intake", "overlord_intake", "Fine", action="advance", step="1.5", answer="Can it wait?")[0]
                self.assertIn("isitor", answer["saved_draft"])
                if not older:
                    kept = self.doc.read_bytes()
                    for gone in (self.doc.unlink, lambda: self.doc.write_bytes(kept.replace(spec.MADE.encode(), b""))):
                        gone()
                        for text in ("approve requirements", "Please change FR-1"):
                            if not self.doc.exists():
                                self.assertEqual(self.call("overlord-intake", "", text)[0]["told"], "")  # the tool says what is wrong
                        for text, options in (("approve requirements", {"answer": "approve"}), ("Add codes", {"answer": "revise", "requirements": ["Codes"]})):
                            answer, asked = self.call("overlord-intake", "overlord_intake", text, action="advance", step="1.5", **options)
                            self.assertIn("Bring docs/specification.md back", answer["error"])
                            self.assertNotIn(intake.DRAFT_FILE, self.edits(asked))
                    self.doc.write_bytes(kept)
                answer, asked = self.call("overlord-intake", "overlord_intake", "approve requirements", action="advance", step="1.5", answer="approve")
                self.assertEqual((answer.get("error"), answer["step"]), (None, "2.1"))
                self.assertIn("- FR-1: ", answer["accepted_scope"])
                self.assertIn("# 2.1", answer["step_instructions"])
                self.assertIn("propose_stack first", answer["agent_instruction"])
                if not older:
                    self.info.write_text(self.info.read_text(encoding="utf-8").replace("- Tech Stack:", "- Tech Stack: Python"), encoding="utf-8")
                    set_cursor(self.info, "1.5", intake.STEPS["1.5"][0], intake.HANDOFFS["1.5"])
                    self.spec()
                    answer = self.call("overlord-intake", "overlord_intake", "approve requirements", action="advance", step="1.5", answer="approve")[0]
                    self.assertIn("Write the open sections of part 2", answer["agent_instruction"])
                self.assertEqual(self.edits(asked), {info, scope, *(lists if older else ())})
                self.assertIn(f"read {own}", asked)
                answer, asked = self.call("overlord-work", "overlord_work", action="resume")
                self.assertIn("- FR-1: ", answer["accepted_scope"])
                self.info.write_text(re.sub(r"- Tech Stack:.*", "- Tech Stack: Python", self.info.read_text(encoding="utf-8")), encoding="utf-8")
                told = self.call("overlord-intake", "", "approve requirements")[0]["told"]
                self.assertEqual("docs/specification.md first" in told, not older)
                self.assertEqual("concrete interfaces and persistence" in told, older)
                for more in (asked, self.call("overlord-work", "overlord_work", action="gate", verify=True)[1], self.call("overlord-intake", "", "approve requirements")[1]):
                    self.assertIn("read docs/specification.md", more)  # also the project's own: Python looks whether it is Overlord's

    def test_the_tools_stay_the_same_so_that_no_turn_is_interrupted(self):
        """Claude Code runs a whole turn with the tools and the system text of its first request, and OpenCode stops it when they are gone or when the messages change."""
        (self.root / "turns.mjs").write_text(self.TURNS, encoding="utf-8")
        before = {place: place.read_bytes() for place in (self.info, self.root / "overlord/_config/assignments.md", self.root / "overlord/docs/roadmap.md")}
        design = "Interface: nonvisual\n\nEntry point: `app.py`\nWorking directory: `.`\nLaunch command: `python app.py`\n\n## Patterns\n\nNone\n\n## Decisions\n\n## Assumptions\n"
        brief = ("I want to build a theatre site in Python", ["overlord_intake", {"action": "advance", "step": "1.1", "answer": "new", "purpose": "Seats", "stack": "Python", "requirements": ["Book a seat"], "constraints": []}])
        accept = ("approve requirements", ["overlord_intake", {"action": "advance", "step": "1.5", "answer": "approve", "approve": True, "requirements": [], "constraints": []}])
        save, approve = ["overlord_work", {"action": "save_design", "markdown": design}], ("approve design", ["overlord_work", {"action": "approve_design"}])
        early = [["overlord_work", {"action": "save_design", "markdown": design}], ["overlord_checkpoint", {"summary": "Done"}], ["overlord_ui_preview", {"path": "look.html"}], ["overlord_setup", {}]]
        (self.root / "look.html").write_text("<p>Seats</p>", encoding="utf-8")
        for provider in ("claude-agent", "ollama"):
            for turns in ([(brief[0], [*early, brief[1], accept[1], save, approve[1]])],
                          [(brief[0], [brief[1]]), (accept[0], [accept[1], save]), ("Change the launch command", [save]), (approve[0], [approve[1]]), ("resume", [["overlord_work", {"action": "resume"}]])]):
                with self.subTest(provider=provider, turns=len(turns)):
                    for place, content in before.items():
                        place.write_bytes(content)
                    self.info.write_text(self.info.read_text(encoding="utf-8").replace(spec.REQUIRED, ""), encoding="utf-8")
                    self.modules("")
                    if len(turns) == 1:
                        work.work("assign", path=self.info, approvals=["1=auto", "2.6=auto"])
                    done = subprocess.run([NODE, "turns.mjs", provider, json.dumps(turns)], cwd=self.root, capture_output=True, encoding="utf-8")
                    self.assertEqual(done.returncode, 0, done.stderr)
                    seen = json.loads(done.stdout)
                    self.assertEqual(len({tools for turn in seen for tools in turn["tools"]}), 1)
                    self.assertTrue(all(len(set(turn["system"])) == 1 for turn in seen), [turn["system"] for turn in seen])
                    self.assertTrue(all("your harness is `opencode`" in turn["system"][0] for turn in seen))
                    answers = [answer for turn in seen for answer in turn["answers"]]
                    if len(turns) == 1:
                        refused, answers = answers[:4], answers[4:]
                        self.assertTrue(all("error" in answer for answer in refused), refused)  # each says what is wrong, though it could be called
                        self.assertFalse([answer for answer in answers if "user_reply" in answer])  # nobody is asked, and the turn goes on
                        self.assertIn("lets you approve", answers[0]["next_action"])
                    self.assertEqual([(answer.get("error"), answer["step"]) for answer in answers][:4], [(None, step) for step in (("1.5", "2.1", "2.6", "2.7") if len(turns) == 1 else ("1.5", "2.1", "2.6", "2.6"))])
                    self.assertEqual(answers[-1]["step"], "2.7")

    def test_opencode_names_itself_at_every_step(self):
        for step, folder in (("1.1", "1_intake/1_determine_project_status"), ("2.5", "2_architecture_and_planning/5_ui_and_ux"), ("3.1", "3_development_loop/1_finalize_module_plan"), ("5.1", "5_handoff_and_deployment/1_prepare_deliverable")):
            set_cursor(self.info, step, f"overlord/{folder}/skills.md", "Go on.")
            told = self.call("overlord-work", "", "resume")[0]["told"]
            self.assertEqual(told.count("your harness is `opencode`"), 1, step)

    def test_an_established_project_has_no_specification_yet(self):
        asked = self.call("overlord-intake", "overlord_intake", "It exists", action="advance", step="1.1", answer="established")[1]
        self.assertEqual(self.edits(asked), {"overlord/tooling/info.md"})
        set_cursor(self.info, "established", "overlord/1_intake/established/skills.md", "Go on.", session="Add or Change a Feature")
        self.assertEqual(intake.resume(self.info)["documents"], [])
        self.spec(level="prototype")
        self.doc.unlink()
        self.assertEqual(intake.resume(self.info)["documents"], ["docs/specification.md"])  # it has one now, and misses it

    def test_what_is_wrong_is_said(self):
        self.info.write_text(self.info.read_text(encoding="utf-8").replace("- Status:", "- State:"), encoding="utf-8")
        (self.root / "look.html").write_text("<p>Seats</p>", encoding="utf-8")
        answer = self.call("overlord-intake", "overlord_intake", "New", action="advance", step="1.1", answer="new")[0]
        self.assertIn("Expected one Status field", answer["error"])
        self.assertIn("Expected one Status field", str(self.call("overlord-work", "overlord_ui_preview", path="look.html")[0]))
        with mock.patch.dict(os.environ, PATH=str(self.root)):  # no Python there
            for plugin, tool, data in (("overlord-intake", "", {}), ("overlord-work", "overlord_ui_preview", {"path": "look.html"})):
                with self.assertRaisesRegex(AssertionError, "spawn python3? ENOENT"):
                    self.call(plugin, tool, **data)
            for plugin in ("overlord-intake", "overlord-work"):
                self.assertRegex(self.call(plugin, plugin.replace("-", "_"), action="resume")[0]["error"], "spawn python3? ENOENT")

    def test_lists_of_an_older_project_approved_by_the_agent_are_asked_for(self):
        self.info.write_text(self.info.read_text(encoding="utf-8").replace(spec.REQUIRED, ""), encoding="utf-8")
        intake.advance("new", self.info, "1.1", purpose="Seats", requirements=["Book a seat"])
        work.work("assign", path=self.info, approvals=["1=auto"])
        for how in ({"approve": True, "answer": ""}, {"answer": "approve"}):
            answer, asked = self.call("overlord-intake", "overlord_intake", "Go on", action="advance", step="1.5", **how)
            self.assertEqual((answer.get("error"), answer["step"]), (None, "2.1"))
            self.assertIn("overlord/docs/functional-requirements.md", self.edits(asked))
            set_cursor(self.info, "1.5", intake.STEPS["1.5"][0], intake.HANDOFFS["1.5"])

    def test_the_design_with_its_pictures_is_asked_for(self):
        self.fill(level="prototype")
        (self.root / "docs/seats.png").write_bytes(b"A picture")
        self.doc.write_text(self.doc.read_text(encoding="utf-8").replace("on the server.", "on the server.\n\n![The seats](seats.png)"), encoding="utf-8")
        set_cursor(self.info, "2.1", "overlord/2_architecture_and_planning/1_user_flows/skills.md", "Go on.")
        self.spec(outcome="passed", markdown="Read.")
        self.modules(" | covers: FR-1, NFR-1")
        design = "Interface: nonvisual\n\nNew.\n\n## Patterns\n\nNone\n\n## Decisions\n\n## Assumptions\n"
        answer, asked = self.call("overlord-work", "overlord_work", action="save_design", markdown=design, stack_needs=["script"])
        self.assertNotIn("edit docs/specification.md", asked)
        self.assertEqual((answer.get("error"), answer.get("step")), (None, "2.6"))
        work_tool = lambda text, **data: self.call("overlord-work", "overlord_work", text, **data)[0]  # noqa: E731
        good = self.doc.read_text(encoding="utf-8")
        self.doc.write_text(good.replace("a seat that is free", "any free seat"), encoding="utf-8")  # by hand, and then the words that the review asks for
        for answer in (work_tool("approve design", action="approve_design"), work_tool("approve design", action="save_design", markdown=design)):
            self.assertIn("“save it again”", answer["agent_instruction"])
        for approval in ("user", "auto"):  # with auto a change of section 3 still waits for the user
            work.work("assign", path=self.info, approvals=[f"2.6={approval}"])
            self.assertEqual(work_tool("save it again", action="save_design", markdown=design)["step"], "2.6")
            before = self.info.read_bytes()
            answer, asked = self.call("overlord-work", "overlord_work", "Go on", action="approve_design")
            self.assertIn("approve design", answer["error"])
            self.assertEqual("edit overlord/docs/roadmap.md" in asked, approval == "auto")  # it notes there that the user has not seen the look
            self.assertEqual(work_tool("approve design", action="approve_design")["step"], "2.7")
            accepted = self.root / "overlord/docs/scope-and-acceptance.md"
            accepted.write_text(accepted.read_text(encoding="utf-8").replace("FR-1=", "FR-1=0"), encoding="utf-8")
            self.info.write_bytes(before)

    def test_the_validation_that_the_plugin_saves_is_asked_for(self):
        self.fill(level="prototype")
        intake._atomic_write(*intake._accept(self.info))
        self.modules(" | covers: FR-1, NFR-1 | gate: x | signoff: 2026-12-01")
        (self.root / "try.py").write_text("print(1)", encoding="utf-8")
        set_cursor(self.info, "4.3", "overlord/4_finalization/3_validate_against_scope/skills.md", "Validate.")
        check = work.work("check", path=self.info, command=["python3", "try.py"], files=["try.py"], kind="behavior")["check_id"]
        told = f"check_id: {check}\n- FR-1: observed working, two seats were booked\n- NFR-1: observed, the list opens"
        receipt = json.dumps({"step": "4.3", "passed": True, "exit_code": 0, "check_id": check})
        said = [{"type": "text", "text": told}, {"type": "tool", "name": "overlord_check", "state": {"status": "completed", "content": [{"type": "text", "text": receipt}]}}]
        (self.root / "run.mjs").write_text(self.RUN.replace('[{ type: "text", text: "Done." }]', json.dumps(said)), encoding="utf-8")
        self.assertIn("edit overlord/docs/status.html", self.call("overlord-continue", "", "finish the approved plan")[1])
        self.assertEqual(intake.resume(self.info)["step"], "5.1")
        set_cursor(self.info, "5.3", "", "", status="Complete")
        roadmap = self.root / "overlord/docs/roadmap.md"
        roadmap.write_text(roadmap.read_text(encoding="utf-8").replace("Version: 0.0.0.0", "Version: 0.1.0.0"), encoding="utf-8")
        spec.add_source(self.root, spec.SPEC, "overlord/docs/design-record.md")
        answer = self.call("overlord-work", "overlord_work", action="next_release")[0]
        self.assertEqual((answer.get("error"), answer["step"]), (None, "1.3"))

    def test_opencode_goes_on_beside_a_question_that_was_recorded(self):
        self.fill(level="prototype")
        intake._atomic_write(*intake._accept(self.info))
        self.modules(" | covers: FR-1, NFR-1")
        board = self.root / "overlord/docs/roadmap.md"
        board.write_text(board.read_text(encoding="utf-8").replace("\n## Backlog", "\n### [ ] M2 Print | depends: none\n\n## Backlog"), encoding="utf-8")
        set_cursor(self.info, "3.1", "overlord/3_development_loop/1_finalize_module_plan/skills.md", "Plan.")
        def told(*commands):
            said = [{"type": "text", "text": "M1 needs an address. Which one?"}, *({"type": "tool", "name": "shell", "state": {"status": "completed", "input": {"command": one}, "content": []}} for one in commands)]
            (self.root / "run.mjs").write_text(self.RUN.replace('[{ type: "text", text: "Done." }]', json.dumps(said)).replace("synthetic: async () => {}", "synthetic: async ({ text }) => { asked.push(text) }"), encoding="utf-8")
            return " ".join(one for one in self.call("overlord-continue", "", "finish the approved plan")[1] if one.startswith("Saved step"))
        wait = 'python3 overlord/tooling/work.py wait --id M1 --markdown "Which address?"'
        self.assertEqual(told(), "")
        self.assertNotIn("error", work.work("wait", path=self.info, item="M1", markdown="Which address?"))
        self.assertIn("Act: Plan module M2", told(wait))
        self.assertEqual(told(wait, "python3 overlord/tooling/work.py handoff --from opencode"), "")  # the next step belongs to another session
        self.assertTrue(work.work("wait", path=self.info, item="M2", markdown="Needed?")["blocked"])
        self.assertEqual(told(wait), "")

    def test_a_picture_goes_where_the_style_guide_is(self):
        (self.root / "look.html").write_text("<p>Seats</p>", encoding="utf-8")
        guide = self.root / "docs/style-guide.md"
        guide.parent.mkdir(exist_ok=True)
        guide.write_text("# Our colors\n", encoding="utf-8")  # the project's own
        for step, status in (("2.7", "Active"), ("2.5", "Blocked")):
            set_cursor(self.info, step, "overlord/2_architecture_and_planning/5_ui_and_ux/skills.md", "Draw it.", status=status)
            answer, asked = self.call("overlord-work", "overlord_ui_preview", path="look.html")
            self.assertIn("while Step 2 design is active", str(answer))
            self.assertEqual(asked, {"read overlord/tooling/info.md", "read look.html"})
        set_cursor(self.info, "2.5", "overlord/2_architecture_and_planning/5_ui_and_ux/skills.md", "Draw it.")
        for narrow, old, new in ((False, "ui-ux-preview.png", "style-guide.png"), (True, "ui-ux-preview-narrow.png", "style-guide-narrow.png")):
            asked = self.call("overlord-work", "overlord_ui_preview", path="look.html", narrow=narrow)[1]
            self.assertIn(f"edit overlord/docs/{old}", asked)
            self.assertTrue([one for one in asked if one.startswith("shell ") and "ui_preview.py" in one])
            guide.rename(self.root / "own.md")
            self.spec("style", level="prototype")
            self.assertIn(f"edit docs/{new}", self.call("overlord-work", "overlord_ui_preview", path="look.html", narrow=narrow)[1])
            if not narrow:
                guide.unlink()
                (self.root / "own.md").rename(guide)
        asked = self.call("overlord-work", "overlord_ui_preview", path="look.html", output="look/direction-a.png")[1]
        self.assertIn("edit overlord/docs/look/direction-a.png", asked)
        self.assertTrue([one for one in asked if "--output=look/direction-a.png" in one and "--height" not in one])
        self.assertTrue([one for one in self.call("overlord-work", "overlord_ui_preview", path="look.html", height=900)[1] if "--height=900" in one])
        for wrong in ("../a.png", "/tmp/a.png", "look/a.html", "style-guide.png"):
            self.assertIn("below look/", str(self.call("overlord-work", "overlord_ui_preview", path="look.html", output=wrong)[0]), wrong)
        self.spec(level="prototype")
        for step in ("2.7", "3.4", "4.3"):
            set_cursor(self.info, step, "overlord/3_development_loop/skills.md", "Go on.")
            self.call("overlord-work", "overlord_work", action="resume")
            self.call("overlord-continue", "", "finish the approved plan")

    def test_only_python_knows_the_marks_of_a_document(self):
        for plugin in (self.root / ".opencode/plugins").glob("*/index.ts"):
            for mark in (spec.MADE, spec.REQUIRED):
                self.assertNotIn(mark, plugin.read_text(encoding="utf-8"), plugin.parent.name)


if __name__ == "__main__":
    unittest.main()
