from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import assignments  # noqa: E402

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
        import tempfile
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


if __name__ == "__main__":
    unittest.main()
