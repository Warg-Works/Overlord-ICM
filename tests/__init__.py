"""Overlord's tests. Most make a stand-in test pass by rewriting it, which real work may not: they turn the lock off.
TamperProof in test_v12 turns it on again."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import roadmap  # noqa: E402

roadmap.LOCK_TESTS = False
roadmap.ASK_DEVIATIONS = False  # nor do they say of each module whether it leaves the design; test_deviation turns it on
os.environ["OVERLORD_LESSONS"] = str(Path(__file__).resolve().parent / "no-lessons.md")  # never the user's own lessons
