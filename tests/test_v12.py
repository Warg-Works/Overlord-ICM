"""What v0.12 adds: hunts and reviews stop at serious problems, and the user decides after two failed hunts."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import work  # noqa: E402
import test_v09  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
STEP = REPO / "overlord/3_development_loop/6_validate_module"


class Serious(unittest.TestCase):
    def test_only_serious_problems_fail_a_hunt_or_a_review(self):
        for name in ("skills.md", "hunt/skills.md", "review/skills.md"):
            text = " ".join((STEP / name).read_text(encoding="utf-8").split())
            for words in ("lost data", "a skipped or wrong approval", "a crash", "breaks in normal use", "test code", "rare input", "- Backlog: "):
                with self.subTest(name, words=words):
                    self.assertIn(words, text)


if __name__ == "__main__":
    unittest.main()
