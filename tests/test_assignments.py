from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assignments  # noqa: E402
import work  # noqa: E402
import workspace  # noqa: E402

TABLE = """# Assignments

| Key | Steps | Harness | Model |
|---|---|---|---|
| `2` | Architecture | claude-code | opus |
| `3.4-test` | Write test | Claude-Code | |
| `3.4-code` | Least code | codex | gpt-5 |
| `4` | Finalization | | |
"""


class Assignments(unittest.TestCase):
    def test_parse_reads_rows_and_lowercases_harness(self):
        rows = assignments.parse(TABLE)
        self.assertEqual(rows["2"], {"harness": "claude-code", "model": "opus"})
        self.assertEqual(rows["3.4-test"], {"harness": "claude-code", "model": ""})
        self.assertEqual(rows["4"], {"harness": "any", "model": ""})
        self.assertNotIn("Key", rows)

    def test_parse_refuses_unknown_key_and_bad_harness(self):
        with self.assertRaisesRegex(ValueError, "3.9"):
            assignments.parse("| `3.9` | x | any | |\n")
        with self.assertRaisesRegex(ValueError, "codex gpt"):
            assignments.parse("| `4` | x | codex gpt | |\n")

    def test_parse_refuses_misshaped_rows_and_strips_backticks(self):
        with self.assertRaisesRegex(ValueError, "Notes"):
            assignments.parse("| Key | Steps | Harness | Model | Notes |\n")
        self.assertEqual(assignments.parse("| `4` | x | `codex` | `gpt-5` |\n")["4"], {"harness": "codex", "model": "gpt-5"})

    def test_attach_falls_back_to_any_on_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "_config"; cfg.mkdir()
            (cfg / "assignments.md").write_text("| `4` | x | codex gpt | |\n", encoding="utf-8")
            r = assignments.attach({"step": "4.1"}, Path(d) / "tooling" / "info.md")["assigned"]
        self.assertEqual((r["key"], r["harness"]), ("4", "any"))
        self.assertIn("one word", r["error"])

    def test_key_for_steps(self):
        cases = {("1.3", ""): "1", ("2.7", ""): "2", ("3.1", ""): "3-plan", ("3.3", ""): "3-plan",
                 ("3.4", "Write a failing test for 0.1.1.1"): "3.4-test",
                 ("3.4", "Write least code to make 0.1.1.1 pass"): "3.4-code",
                 ("3.5", ""): "3-validate", ("3.6", ""): "3-validate", ("3.7", ""): "3.7",
                 ("4.2", ""): "4", ("5.1", ""): "5"}
        for (step, action), key in cases.items():
            self.assertEqual(assignments.key_for(step, action), key, step)
        self.assertIsNone(assignments.key_for(None, ""))

    def test_lookup_defaults_to_any(self):
        rows = assignments.parse(TABLE)
        self.assertEqual(assignments.lookup(rows, "3.4-code"), {"key": "3.4-code", "harness": "codex", "model": "gpt-5"})
        self.assertEqual(assignments.lookup(rows, "5"), {"key": "5", "harness": "any", "model": ""})

    def test_shipped_template_is_all_any(self):
        text = (Path(__file__).resolve().parents[1] / "overlord" / "_config" / "assignments.md").read_text(encoding="utf-8")
        rows = assignments.parse(text)
        self.assertEqual(set(rows), set(assignments.KEYS))
        self.assertTrue(all(r == {"harness": "any", "model": ""} for r in rows.values()))



class PassingOn(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.info = workspace.make_workspace(Path(tmp.name))
        self.table = self.info.parent.parent / "_config" / "assignments.md"
        self.log = self.info.parent.parent / "docs" / "handoff-log.md"
        (self.log.parent / "roadmap.md").write_text("# Roadmap\n\nVersion: 0.0.0.0\n\n### [ ] 0.1 M1 A | depends: none\n- [ ] 0.1.1 F B\n"
                                                    "  - [ ] 0.1.1.1 T C | test: tests/test_c.py\n", encoding="utf-8")
        self.cursor("3.4", "Go.")

    def cursor(self, step, action, **more):
        workspace.set_cursor(self.info, step, "overlord/3_development_loop/4_build_task/skills.md", action, **more)

    def run_(self, action, **options):
        return work.work(action, path=self.info, **options)

    def rows(self):
        return [line for line in self.log.read_text(encoding="utf-8").splitlines() if line.startswith("| 2")]

    def test_assign_changes_only_the_named_rows(self):
        before = self.table.read_text(encoding="utf-8")
        result = self.run_("assign", owners=["3-plan=Claude-Code", "3.4-code=codex"])
        self.assertEqual((result["assignments"]["3-plan"], result["assignments"]["3.4-code"], result["assignments"]["4"]), ("claude-code", "codex", "any"))
        changed = [a for a, b in zip(before.splitlines(), self.table.read_text(encoding="utf-8").splitlines()) if a != b]
        self.assertEqual(len(changed), 2)
        self.assertEqual(self.run_("assign")["assignments"], result["assignments"])

    def test_assign_refuses_and_changes_nothing(self):
        before = self.table.read_bytes()
        for bad in (["9=codex"], ["2=two words"], ["2"], ["2="], ["2=co|dex"], ["2=codex", "x=codex"]):
            with self.subTest(bad):
                self.assertIn("error", self.run_("assign", owners=bad))
                self.assertEqual(self.table.read_bytes(), before)

    def test_a_model_goes_with_its_harness(self):
        self.assertIn("| codex | gpt-5 |", assignments.assign(TABLE, {"3.4-code": "codex"}))
        self.assertNotIn("gpt-5", assignments.assign(TABLE, {"3.4-code": "opencode"}))
        windows = TABLE.replace("\n", "\r\n")
        self.assertEqual(assignments.assign(windows, {"2": "codex"}).count("\r\n"), windows.count("\r\n"))

    def test_handoff_goes_to_the_owner_and_writes_one_row(self):
        self.run_("assign", owners=["3.4-test=codex"])
        result = self.run_("handoff", sender="claude-code", notes=("Planned | 0.1\nin one go", "", "Mind x"))
        self.assertEqual(result["handed_to"], "codex")
        self.assertIn("3.4 → codex", result["user_reply"])
        self.assertEqual([c.strip() for c in self.rows()[-1].split("|")[2:8]],
                         ["claude-code", "codex", "3.4", "Planned / 0.1 in one go", "Write a failing test for 0.1.1.1 at tests/test_c.py and run check.", "Mind x"])

    def test_handing_to_someone_else_gives_them_the_step(self):
        self.run_("assign", owners=["3.4-test=codex", "3.4-code=codex"])
        owned = self.run_("handoff", sender="codex", receiver="claude-code")["assignments"]
        self.assertEqual((owned["3.4-test"], owned["3.4-code"], owned["3-plan"]), ("claude-code", "claude-code", "any"))

    def test_a_step_that_anyone_may_do_stays_open(self):
        self.assertEqual(self.run_("handoff", sender="codex", receiver="opencode")["assignments"]["3.4-test"], "any")

    def test_handoff_refuses_and_writes_nothing(self):
        before = self.table.read_bytes(), self.log.read_bytes()
        for options in ({}, {"sender": "codex"}, {"receiver": "codex"}, {"sender": "codex", "receiver": "codex"},
                        {"sender": "codex", "receiver": "a b"}, {"sender": "a|b", "receiver": "codex"}):
            with self.subTest(options):
                self.assertIn("error", self.run_("handoff", **options))
                self.assertEqual((self.table.read_bytes(), self.log.read_bytes()), before)
        self.cursor("3.4", "Go.", status="Complete")
        self.assertIn("error", self.run_("handoff", sender="codex", receiver="claude-code"))
        self.assertEqual(self.log.read_bytes(), before[1])


if __name__ == "__main__":
    unittest.main()
