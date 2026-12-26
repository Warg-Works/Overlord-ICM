"""What keeps the test runs on a computer apart: a number and a temporary folder for each, and the folder that all runs of the user share."""
import contextlib
import hashlib
import itertools
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time

DISK = f"/var/tmp/overlord-{os.getuid()}" if hasattr(os, "getuid") else ""  # short: the address of a Unix socket has about 100 characters
NAMES = ("TMPDIR", "TEMP", "TMP")
JOBS = "OVERLORD_JOBS"  # the variable that says how many workers a run may start
SHARED = [Path(f"{place}/overlord-runs-{os.getuid()}") for place in ("/var/tmp", "/tmp")] if hasattr(os, "getuid") else []  # the same for every session
LAST = 15  # how far side work steps back: behind the checks too
FREE_CPU = 0.15  # the share of the processor that stays free for the person at the computer
CARGO_JOBS = re.compile(r"(?m)^\s*(?:build\s*\.\s*jobs\s*=|build\s*=\s*\{[^}]*\bjobs\s*=|\[build\](?:.*\n(?!\s*\[))*?\s*jobs\s*=)")
KEPT = 86400  # seconds that the folder of a run that failed stays


def _lock(handle):
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):  # Windows says the second one
        return False
    return True


def try_lock(handle):
    """Lock an open file, or say that somebody else has it. The system frees it when the process ends, however it ends. Some network drives cannot lock
    files: `handle` then leads to a file in one place for all sessions of the user, which stands for this one."""
    try:
        return _lock(handle)
    except OSError as error:
        why = f"Overlord cannot lock files here, and without that two commands could write at once: {error.strerror}."
    place = next(filter(make, (*SHARED, Path.home() / ".overlord" / "runs")), None)
    if place is None:
        raise OSError(why)
    with (place / f"for-{hashlib.sha256(os.fsencode(os.path.realpath(handle.name))).hexdigest()[:16]}.lock").open("a+b") as other:
        os.dup2(other.fileno(), handle.fileno(), inheritable=False)
    try:
        return _lock(handle)
    except OSError:
        raise OSError(why) from None


def mine(folder):
    """Whether this is a folder, and no link, that nobody but the user can read."""
    try:
        found = folder.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(found.st_mode) and (os.name == "nt" or found.st_uid == os.getuid() and not found.st_mode & 0o077)


def make(folder):
    """Make a folder that only the user can read. False when it cannot be made, or is somebody else's."""
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            return mine(folder)
    except OSError:
        return False


def home():
    """The folder that all runs of the user on this computer share, of every project. A sandbox may not let them write to the home folder, and the
    temporary folder can be one of the session's own: it comes last."""
    places = (Path(os.environ.get("OVERLORD_RUNS") or Path.home() / ".overlord" / "runs"), *SHARED, Path(tempfile.gettempdir()) / "overlord-runs")
    return next((place for place in places if make(place)), None) or Path(tempfile.mkdtemp(prefix="overlord-runs-"))


def number(folder, name):
    """(the lowest number from 1 that no living process has, its lock file). It is free again when that file is closed."""
    for n in itertools.count(1):
        handle = (folder / f"{name}-{n}.lock").open("a+b")
        if try_lock(handle):
            return n, handle
        handle.close()


def mounts():
    """[(folder, kind of disk)] for all that is mounted. Only Linux says so."""
    try:
        lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [(before.split()[4].replace("\\040", " "), after.split()[0]) for before, _, after in (line.partition(" - ") for line in lines)]


def _in_memory(folder):
    """Whether what is written to this folder stays in memory. Only Linux says so."""
    place, found = os.path.realpath(folder), ("", "")
    for point, kind in mounts():
        if f"{place}/".startswith(f"{point.rstrip('/')}/") and len(point) >= len(found[0]):
            found = point, kind
    return found[1] in ("tmpfs", "ramfs")


def parent():
    """Where the temporary folders of tests go: where the user set it, else on the disk."""
    usual = Path(tempfile.gettempdir())
    if not DISK or any(os.environ.get(name) for name in NAMES) or not _in_memory(usual):
        return usual
    return Path(DISK) if make(Path(DISK)) and not _in_memory(Path(DISK)) else usual


def link(place):
    """Whether this is a link, or a junction of Windows, and not the folder itself."""
    return os.path.islink(place) or bool(getattr(os.lstat(place), "st_reparse_tag", 0))


def remove(folder):
    """Remove a folder with what is in it, as far as it can be: files of a container may belong to somebody else. Links go, and what they lead to stays."""
    shutil.rmtree(folder, ignore_errors=True)
    if not os.path.lexists(folder) or link(folder):
        return

    def open_up(place):
        try:
            os.chmod(place, stat.S_IRWXU)
        except OSError:
            pass
    open_up(folder)
    for at, folders, files in os.walk(folder):  # some tools make read-only folders, and Windows deletes no read-only file, such as the objects of git
        folders[:] = [name for name in folders if not link(os.path.join(at, name))]
        for name in folders + (files if os.name == "nt" else []):
            open_up(os.path.join(at, name))
    shutil.rmtree(folder, ignore_errors=True)


def _keep_to(most):
    """From now on this process, and what it starts, uses the last so many threads of the processor. Returns what undoes it. macOS cannot do that."""
    if os.name == "nt":
        import ctypes
        kernel, me, mine, every = ctypes.WinDLL("kernel32"), ctypes.c_void_p(-1), ctypes.c_size_t(), ctypes.c_size_t()
        if kernel.GetProcessAffinityMask(me, ctypes.byref(mine), ctypes.byref(every)):
            kernel.SetProcessAffinityMask(me, ctypes.c_size_t(sum([1 << n for n in range(64) if mine.value >> n & 1][-most:])))
            return lambda: kernel.SetProcessAffinityMask(me, mine)
    elif hasattr(os, "sched_setaffinity"):
        before = os.sched_getaffinity(0)
        os.sched_setaffinity(0, sorted(before)[-most:])
        return lambda: os.sched_setaffinity(0, before)
    return lambda: None


@contextlib.contextmanager
def only(most):
    """What starts in here keeps to so many threads of the processor, with all that it starts itself. None: it may use every one."""
    undo = lambda: None  # noqa: E731
    try:
        undo = _keep_to(most) if most else undo
    except OSError:
        pass  # a system that allows less: OVERLORD_JOBS still says how many
    try:
        yield
    finally:
        undo()


def aside():
    """From now on this process and all that it starts come last, and get at most a quarter of the processor. Returns how many threads of it that is."""
    most = max(1, (os.cpu_count() or 1) // 4)
    try:
        if os.name != "nt":  # a check starts what it runs with a low priority there
            os.setpriority(os.PRIO_PROCESS, 0, max(LAST, os.getpriority(os.PRIO_PROCESS, 0)))
        _keep_to(most)
    except OSError:
        pass  # as in `only`
    return most


def _cargo_knows(cwd):
    """Whether a settings file of cargo that holds in this folder says how many jobs it may start. The variable would overrule it."""
    here = Path(cwd).resolve()
    for place in (*(folder / ".cargo" for folder in (here, *here.parents)), Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")):
        for name in ("config.toml", "config"):
            try:
                if CARGO_JOBS.search((place / name).read_text(encoding="utf-8", errors="replace")):
                    return True
            except OSError:
                pass
    return False


def limits(jobs, cwd):
    """The variables that tell a build tool how many workers it may start. What the user set stays. A test may start a build that no check knows of."""
    found = {"CARGO_BUILD_JOBS": str(jobs), "CMAKE_BUILD_PARALLEL_LEVEL": str(jobs), "PYTEST_XDIST_AUTO_NUM_WORKERS": str(jobs)}
    if sys.platform in ("linux", "darwin"):
        # Not -j: `make` alone would run in parallel then, which not every Makefile bears, and `make -j` would not heed it. With -l it starts nothing more on a full computer.
        found["MAKEFLAGS"] = f"-l{max(1, int((os.cpu_count() or 1) * (1 - FREE_CPU)))}"
    if "CARGO_BUILD_JOBS" not in os.environ and _cargo_knows(cwd):
        del found["CARGO_BUILD_JOBS"]
    return {**found, **{name: os.environ[name] for name in found if name in os.environ}}


class Place:
    """The place of one run of tests: `number` is unique among all that run on this computer now. `env` tells the run about it, and how many
    workers it may start: `jobs`. Build tools and pytest-xdist hear that in their own words, see `limits`. `cwd`: where it runs."""

    def __init__(self, jobs=1, cwd="."):
        self.number, self.lock = number(home(), "batch")
        try:
            above = parent()
            begin = "" if str(above) == DISK else "overlord-"
            for old in above.glob(f"{begin}[0-9]*-*"):
                try:
                    if old.lstat().st_mtime < time.time() - KEPT and old.is_dir() and not old.is_symlink():
                        remove(old)
                except OSError:
                    pass
            self.folder = Path(tempfile.mkdtemp(prefix=f"{begin}{self.number}-", dir=above))
        except BaseException:
            self.lock.close()
            raise
        self.env = {"PYTHONUNBUFFERED": "1", **limits(jobs, cwd), **os.environ,
                    "OVERLORD_BATCH": str(self.number), JOBS: str(jobs), **dict.fromkeys(NAMES, str(self.folder))}

    def leave(self, keep=False):
        """Give the number back. With `keep` the folder stays for a day, to look into after a failure."""
        if not keep:
            remove(self.folder)
        self.lock.close()
