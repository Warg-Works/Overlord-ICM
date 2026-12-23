"""What keeps the test runs on a computer apart: a number and a temporary folder for each, and the folder that all runs of the user share."""
import itertools
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time

DISK = f"/var/tmp/overlord-{os.getuid()}" if hasattr(os, "getuid") else ""  # short: the address of a Unix socket has about 100 characters
NAMES = ("TMPDIR", "TEMP", "TMP")
JOBS = "OVERLORD_JOBS"  # the variable that says how many workers a run may start
KEPT = 86400  # seconds that the folder of a run that failed stays


def try_lock(handle):
    """Lock an open file, or say that somebody else has it. The system frees it when the process ends, however it ends."""
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _private(folder):
    """Make a folder that only the user can read. False when it cannot be made, or is somebody else's."""
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        found = folder.lstat()
        with tempfile.TemporaryFile(dir=folder):
            return stat.S_ISDIR(found.st_mode) and (os.name == "nt" or found.st_uid == os.getuid() and not found.st_mode & 0o077)
    except OSError:
        return False


def home():
    """The folder that all runs of the user on this computer share, of every project. A sandbox may only let them write to the temporary folder."""
    places = (Path(os.environ.get("OVERLORD_RUNS") or Path.home() / ".overlord" / "runs"), Path(tempfile.gettempdir()) / f"overlord-runs-{Path(DISK).name[9:]}")
    return next((place for place in places if _private(place)), None) or Path(tempfile.mkdtemp(prefix="overlord-runs-"))


def number(folder, name):
    """(the lowest number from 1 that no living process has, its lock file). It is free again when that file is closed."""
    for n in itertools.count(1):
        handle = (folder / f"{name}-{n}.lock").open("a+b")
        if try_lock(handle):
            return n, handle
        handle.close()


def _in_memory(folder):
    """Whether what is written to this folder stays in memory. Only Linux says so."""
    try:
        mounts = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    place, found = os.path.realpath(folder), ("", "")
    for before, _, after in (line.partition(" - ") for line in mounts):
        point = before.split()[4].replace("\\040", " ")
        if f"{place}/".startswith(f"{point.rstrip('/')}/") and len(point) >= len(found[0]):
            found = point, after.split()[0]
    return found[1] in ("tmpfs", "ramfs")


def parent():
    """Where the temporary folders of tests go: where the user set it, else on the disk."""
    usual = Path(tempfile.gettempdir())
    if not DISK or any(os.environ.get(name) for name in NAMES) or not _in_memory(usual):
        return usual
    return Path(DISK) if _private(Path(DISK)) and not _in_memory(Path(DISK)) else usual


def _remove(folder):
    """Remove a folder with what a test left in it, as far as it can be: files of a container may belong to somebody else."""
    def writable(function, name, _):
        try:
            for one in (os.path.dirname(name), name):
                os.chmod(one, stat.S_IRWXU)  # such as the objects of git
            function(name)
        except OSError:
            pass
    shutil.rmtree(folder, **{"onexc" if sys.version_info >= (3, 12) else "onerror": writable})


class Place:
    """The place of one run of tests: `number` is unique among all that run on this computer now. `env` tells the run about it, and how many
    workers it may start: `jobs`. Cargo and pytest-xdist hear that in their own words, unless the user says it."""

    def __init__(self, jobs=1):
        self.number, self.lock = number(home(), "batch")
        try:
            above = parent()
            begin = "" if str(above) == DISK else "overlord-"
            for old in above.glob(f"{begin}[0-9]*-*"):
                try:
                    if old.lstat().st_mtime < time.time() - KEPT and old.is_dir() and not old.is_symlink():
                        _remove(old)
                except OSError:
                    pass
            self.folder = Path(tempfile.mkdtemp(prefix=f"{begin}{self.number}-", dir=above))
        except BaseException:
            self.lock.close()
            raise
        self.env = {"PYTHONUNBUFFERED": "1", "CARGO_BUILD_JOBS": str(jobs), "PYTEST_XDIST_AUTO_NUM_WORKERS": str(jobs), **os.environ,
                    "OVERLORD_BATCH": str(self.number), JOBS: str(jobs), **dict.fromkeys(NAMES, str(self.folder))}

    def leave(self, keep=False):
        """Give the number back. With `keep` the folder stays for a day, to look into after a failure."""
        if not keep:
            _remove(self.folder)
        self.lock.close()
