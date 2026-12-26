"""Overlord's tests. Most make a stand-in test pass by rewriting it, which real work may not: they turn the lock off.
TamperProof in test_v12 turns it on again. All that they put into the temporary folder, also what the programs they
start leave, goes into a folder of their own, which is removed at the end, also after failures."""
import atexit
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

_OWN = tempfile.mkdtemp(prefix="overlord-tests-")
tempfile.tempdir = _OWN
for _name in ("TEMP", "TMP", "TMPDIR"):
    os.environ[_name] = _OWN


def _writable(function, name, _error):
    os.chmod(name, stat.S_IWRITE)  # git keeps its objects read-only, which Windows does not delete
    function(name)


def remove(folder):
    """Remove a folder, also git's read-only files in it."""
    shutil.rmtree(folder, **({"onexc": _writable} if sys.version_info >= (3, 12) else {"onerror": _writable}))


atexit.register(remove, _OWN)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import roadmap  # noqa: E402

roadmap.LOCK_TESTS = False
roadmap.ASK_DEVIATIONS = False  # nor do they say of each module whether it leaves the design; test_deviation turns it on
os.environ["OVERLORD_LESSONS"] = str(Path(__file__).resolve().parent / "no-lessons.md")  # never the user's own lessons
os.environ["OVERLORD_RUNS"] = str(Path(_OWN) / "runs")  # nor what their runs share
os.environ["OVERLORD_SCRATCH"] = _OWN  # nor what a module tried
os.environ["OVERLORD_JOBS"] = "1"  # and none looks at the computer first; test_batch takes it away
