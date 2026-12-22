"""How often work may fail before the fixer or the user takes over: settings of each project in overlord/_config/limits.json."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import limits  # noqa: E402
import roadmap  # noqa: E402
from roadmap import GateError, Roadmap  # noqa: E402
import status  # noqa: E402
import work  # noqa: E402
from test_v04 import V04  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


class Settings(unittest.TestCase):
    def test_defaults_keep_what_overlord_did_before(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(limits.read(folder), {"builder_tries": 2, "fixer_patches": 3, "fixer_rounds": 2, "failed_hunts": 2, "max_hunts": 3})
        self.assertEqual(json.loads((REPO / limits.FILE).read_text(encoding="utf-8")), limits.DEFAULTS)  # what a new project gets

    def test_a_project_sets_what_it_wants_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / limits.FILE
            file.parent.mkdir(parents=True)
            file.write_text('{"fixer_rounds": 4}', encoding="utf-8")
            self.assertEqual(limits.read(folder)["fixer_rounds"], 4)
            self.assertEqual(limits.read(folder)["builder_tries"], 2)
            for text, said in (('{"fixer_rounds": 0}', "fixer_rounds in overlord/_config/limits.json is 0. It is the number of failed rounds of the fixer on a task before the user decides: a whole number from 1 to 10."),
                               ('{"fixer_rounds": 2.5}', "whole number"), ('{"fixer_rounds": "2"}', "whole number"), ('{"fixer_rounds": true}', "whole number"),
                               ('{"fixer_rounds": 11}', "from 1 to 10"), ('{"retries": 2}', "retries, which is no limit"), ("[2]", "one object"), ('{"fixer_rounds": ', "no valid JSON")):
                with self.subTest(text):
                    file.write_text(text, encoding="utf-8")
                    with self.assertRaises(ValueError) as caught:
                        limits.read(folder)
                    self.assertIn(said, str(caught.exception))


class Hunts(unittest.TestCase):
    BOARD = "# Roadmap\n\nVersion: 0.0.0\n\n### [ ] M1 A | depends: none{path}\n- [x] M1.1 F X | gate: g\n  - [x] M1.1.1 T Y | test: t.py | red: a | green: b\n## Backlog\n"

    def failing(self, rm, times, approved=False):
        for _ in range(times):
            roadmap.hunt(rm, "M1", "failed", today="2026-12-20", approved=approved)

    def test_the_user_decides_after_the_set_number_of_failed_hunts(self):
        for path, chosen, cap in (("", 2, 2), ("", 3, 3), (" | path: light", 2, 1), (" | path: light", 3, 2), (" | path: light", 1, 1)):
            with self.subTest(path=path, chosen=chosen):
                rm = Roadmap.parse(self.BOARD.format(path=path))
                rm.limits = {**limits.DEFAULTS, "failed_hunts": chosen, "max_hunts": 10}  # the last hunt is test_leftovers
                self.failing(rm, cap)
                with self.assertRaisesRegex(GateError, f"hunts of module M1 failed {cap} times: ask the user"):
                    self.failing(rm, 1)
                said = roadmap._unfixed(rm, rm.items["M1"])[2]
                self.assertIn(f"Hunts of module M1 failed {cap} times, and from {cap} on (failed_hunts in overlord/_config/limits.json", said)
                self.assertIn("each failed hunt waits for the user", said)
                self.failing(rm, 1, approved=True)  # the user's answer: hunt again
                with self.assertRaises(GateError):
                    self.failing(rm, 1)  # and the next failure waits for them again


class Tries(V04):
    """The builder's tries, the fixer's patches and rounds come from the settings."""

    def set(self, **chosen):
        (self.root / limits.FILE).write_text(json.dumps(chosen), encoding="utf-8")

    def failing(self, times):
        for _ in range(times):
            self.assertFalse(self.check("M1.1.1")["passed"])
        return work.work("resume", path=self.info)["next_action"]

    def test_the_fixer_takes_over_after_the_builders_tries(self):
        self.assertIn("Write least code", self.failing(2))  # the first failure is the red run, then one try
        said = self.failing(1)
        self.assertIn("Fix M1.1.1: 2 tries to make its test pass failed", said)
        self.assertIn("try up to 3 candidate patches", said)
        self.set(builder_tries=4, fixer_patches=2)
        self.assertIn("Write least code", self.failing(1))
        self.assertIn("try up to 2 candidate patches", self.failing(1))

    def test_the_user_decides_after_the_fixers_rounds(self):
        self.set(builder_tries=1, fixer_patches=2, fixer_rounds=1)
        self.assertIn("Fix M1.1.1", self.failing(2))  # red run and one try
        self.assertIn("Fix M1.1.1", self.failing(1))
        said = self.failing(1)  # two patches of one round failed
        self.assertIn("Ask the user, and stop until they answer: the fixer failed 1 round on M1.1.1", said)  # 3.4-fix waits for the user by default
        self.assertIn("gate --id M1.1.1 --approved", said)
        self.assertIn("Ask the user", self.gate("M1.1.1")["error"])
        done = self.gate("M1.1.1", approved=True)  # the user lets the fixer go on
        self.assertEqual((done.get("error"), done["step"], done["item"]), (None, "3.4", "M1.1.1"), done)
        self.assertIn("Fix M1.1.1", done["next_action"])
        self.assertIn("Fix M1.1.1", self.failing(1))
        self.assertIn("Ask the user", self.failing(1))  # one more round, then the user again

    def test_status_shows_them(self):
        self.set(fixer_rounds=3)
        shown = status.collect(self.info, {}, None, "x")["limits"]
        self.assertEqual(shown, {**limits.DEFAULTS, "fixer_rounds": 3})
        self.set(fixer_rounds=0)
        self.assertIn("from 1 to 10", status.collect(self.info, {}, None, "x")["limits"]["error"])
        with self.assertRaisesRegex(ValueError, "fixer_rounds in overlord/_config/limits.json is 0"):
            work.work("resume", path=self.info)


if __name__ == "__main__":
    unittest.main()
