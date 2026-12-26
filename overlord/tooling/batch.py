#!/usr/bin/env python3
"""Test files in batches: each batch a process of its own, and as many at once as the computer has room for at the moment.

    batch.py COMMAND...            runs a test command as a check does, such as: batch.py pytest tests
    batch.py --aside COMMAND...    runs what somebody tries beside the work, such as a script for all cases: after everything else, and on at
                                   most a quarter of the processor. On macOS only a program that heeds OVERLORD_JOBS keeps to the quarter.

Every few seconds each run looks at the processor, the memory and the disk. With room it starts one more batch, on a full computer it keeps
the number, and while something is short it starts none until some have ended. One always runs, and none is stopped to make room. All runs of
the user on this computer share it, whatever project they belong to.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import functools
import hashlib
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # no __pycache__ in the project

import affected  # noqa: E402
import apart  # noqa: E402
import durable  # noqa: E402
import links  # noqa: E402
import project_files  # noqa: E402

LOOK, TICK = 3, 0.1  # seconds between two looks at the computer, and between two at the batches
LEAST, MOST = 5, 120  # seconds that a batch should take: starting a process costs time too, and a long one cannot make room
AGAIN = 10  # files that failed beside others and run once more alone; with more of them the project's tests share something, or are broken
NEED = 300  # MB that one more batch may take, until the runs of the project say it
WORKER = 1024  # MB for each worker of a command that is not split: a compiler or a browser takes about that
FREE_CPU = apart.FREE_CPU
ROOM, FULL, TIGHT, BLIND = "room", "full", "tight", "blind"
LATER = "one more at a time"


# What the computer is doing.

@dataclass
class Load:
    busy: float | None  # the share of the processor that is in use, by whomever
    free: float | None  # MB that programs can still get
    total: float = 0
    cores: int = 1
    processor_waits: float = 0  # % of the last 10 seconds in which something waited for the processor, and for memory (Linux)
    memory_waits: float = 0
    disk: float = 0  # milliseconds that one access to a disk takes (Linux). The share of waiting says little: one test that saves its data waits all the time


def _reserve(load):
    """MB that stay free for the person at the computer: 15 %, at least 2 GB or a quarter of a small memory."""
    return max(load.total * 0.15, min(2048, load.total / 4))


def judge(load, need):
    """(whether there is room for one more batch, what is short), with a part of the processor and of the memory kept for the person at the computer."""
    if load.busy is None or load.free is None:
        return BLIND, "nobody can say here how busy the computer is"
    reserve = _reserve(load)
    short = (("the processor is busy", load.busy >= 0.95, load.busy + 1 / load.cores > 1 - FREE_CPU or load.processor_waits >= 40),
             ("memory is short", load.free < reserve or load.memory_waits >= 10, load.free - need < reserve or load.memory_waits >= 2),
             ("the disk is busy", load.disk >= 200, load.disk >= 50))
    for state, at in ((TIGHT, 1), (FULL, 2)):
        if why := next((one[0] for one in short if one[at]), ""):
            return state, why
    return ROOM, ""


def workers(load, others):
    """How many workers a command may start that does not run in batches. It hears that once, for its whole time: what is free now, but no more
    than an equal share beside the other runs. `others`: how many each of them has. Two also on a busy processor, or it would never end."""
    least = min(2, load.cores)
    if load.busy is None or load.free is None:
        return least
    ours = load.cores * (1 - FREE_CPU)
    idle = ours - max(load.cores * load.busy, sum(others))
    fit = 0 if load.memory_waits >= 10 else (load.free - _reserve(load)) / WORKER
    return max(1, int(min(max(least, idle), max(least, ours / (len(others) + 1)), fit) + 1e-6))


def _times():
    """(what the processor did since the computer started, what it could have done)"""
    if os.name == "nt":
        import ctypes
        idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
        if not ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, (idle, kernel, user))):
            raise OSError
        return kernel.value + user.value - idle.value, kernel.value + user.value  # idle is a part of kernel
    spent = [int(n) for n in Path("/proc/stat").read_text(encoding="ascii").split(maxsplit=9)[1:9]]
    return sum(spent) - spent[3] - spent[4], sum(spent)


def _memory():
    """(MB that programs can still get, all)"""
    if os.name == "nt":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), *((name, ctypes.c_uint64) for name in (
                "total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended"))]
        status = Status(size=ctypes.sizeof(Status))
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            raise OSError
        return status.free / 2**20, status.total / 2**20
    if sys.platform == "darwin":
        import ctypes

        def ask(name, value):
            size = ctypes.c_size_t(ctypes.sizeof(value))
            if ctypes.CDLL(None).sysctlbyname(name, ctypes.byref(value), ctypes.byref(size), None, 0):
                raise OSError
            return value.value
        total = ask(b"hw.memsize", ctypes.c_uint64()) / 2**20
        return total * ask(b"kern.memorystatus_level", ctypes.c_uint32()) / 100, total
    found = dict(re.findall(r"^(\w+):\s+(\d+) kB$", Path("/proc/meminfo").read_text(encoding="ascii"), re.M))
    return int(found["MemAvailable"]) / 1024, int(found["MemTotal"]) / 1024


def _pressure(name):
    try:
        return float(re.match(r"some avg10=([\d.]+)", Path(f"/proc/pressure/{name}").read_text(encoding="ascii"))[1])
    except (OSError, ValueError, TypeError):
        return 0


def _disk():
    """(accesses to the disks since the computer started, milliseconds that they took)"""
    done = spent = 0
    for line in Path("/proc/diskstats").read_text(encoding="ascii").splitlines():
        words = line.split()
        if Path(f"/sys/block/{words[2]}/device").exists():  # a real disk, no part of one and nothing in memory
            done, spent = done + int(words[3]) + int(words[7]), spent + int(words[6]) + int(words[10])
    return done, spent


def _asked(ask):
    """What a system says, or None where it does not."""
    try:
        return ask()
    except (OSError, ValueError, KeyError, IndexError, AttributeError):
        return None


class Meter:
    """Measures what happened since the last look."""

    def __init__(self):
        self.times, self.disk, self.busy = _asked(_times), _asked(_disk), None

    def look(self):
        cores = os.cpu_count() or 1
        times, disk = _asked(_times), _asked(_disk)
        if times and self.times and times[1] > self.times[1]:
            self.busy = min(1, max(0, (times[0] - self.times[0]) / (times[1] - self.times[1])))
        elif not times and sys.platform == "darwin":
            self.busy = min(1, os.getloadavg()[0] / cores)
        slow = (disk[1] - self.disk[1]) / (disk[0] - self.disk[0]) if disk and self.disk and disk[0] > self.disk[0] else 0
        self.times, self.disk = times, disk
        free, total = _asked(_memory) or (None, 0)
        return Load(self.busy, free, total, cores, _pressure("cpu"), _pressure("memory"), slow)


# How many at once.

class Pace:
    """How many batches a run has at once. It only decides: what it knows is handed in."""

    def __init__(self, most=None):
        self.level, self.state, self.why, self.cores, self.most = 1, FULL, LATER, os.cpu_count() or 1, most

    def looked(self, load, need, running):
        self.state, self.why = judge(load, need)
        self.cores = load.cores
        if self.state == TIGHT:
            self.level = max(1, running)

    def why_not(self, running, others, step):
        """Why no further batch starts now, or "" when one does. `others`: (batches at once, whether files wait) of each other run on this
        computer. `step()`: whether this run may be the one that takes one more now; it is asked last."""
        if not running:
            return ""
        if self.most and running >= self.most:
            return "that is all that it may start"
        if any(waits and have < running for have, waits in others):
            self.level = running
            return "another run comes first"
        if running + sum(have for have, _ in others) >= self.cores and self.state != BLIND:
            return "as many as the processor has threads"
        if self.state == TIGHT:
            return self.why
        if running < self.level:
            return ""  # in the place of one that ended
        if self.state == FULL or self.state == BLIND and running >= 2:
            return self.why
        if self.state == ROOM and not step():
            return LATER
        self.level = running + 1
        return ""


def _given():
    """How many workers the run may start in which this one happens, or None."""
    text = os.environ.get(apart.JOBS, "")
    return max(1, int(text)) if text.isdecimal() else None


class Shared:
    """What the runs of the user on this computer know of each other. A run counts as long as its process holds its lock."""

    def __init__(self):
        self.folder, self.inside = apart.home(), _given()
        self.number, self.lock = apart.number(self.folder, "run")
        self.told = None
        self.tell(0, True)

    def tell(self, running, waits):
        if self.inside:
            running, waits = 0, False  # the run around it counts already
        if self.told != (running, waits):
            self.told = running, waits
            (self.folder / f"run-{self.number}.json").write_text(json.dumps([running, waits]), encoding="ascii")

    def others(self):
        found = []
        for file in self.folder.glob("run-*.lock"):
            if file.stem == f"run-{self.number}":
                continue
            try:
                with file.open("a+b") as handle:
                    if apart.try_lock(handle):
                        continue  # nobody has it any more
                running, waits = json.loads(file.with_suffix(".json").read_text(encoding="ascii"))
                found.append((running, waits))
            except (OSError, ValueError, TypeError):
                found.append((1, False))  # it is just writing it
        return found

    def step(self):
        """Whether this run may take one more. One run at a time, and not before the others can see what the last step did."""
        file = self.folder / "step.lock"
        new = not file.exists()
        with file.open("a+b") as handle:
            if not apart.try_lock(handle):
                return False
            if not new and 0 <= time.time() - file.stat().st_mtime < LOOK:
                return False
            os.utime(file)
            return True

    def leave(self):
        self.tell(0, False)
        self.lock.close()


@contextmanager
def room(root):
    """The number of workers for a command that does not run in batches, at most `cores` of the project. The other runs see it as taken until the end."""
    most = project_files.share(root)[0]
    if given := _given():
        yield min(given, most or given)
        return
    shared, meter = Shared(), Meter()
    try:
        time.sleep(3 * TICK)
        jobs = workers(meter.look(), [have for have, _ in shared.others()])
        jobs = min(jobs, most or jobs)
        shared.tell(jobs, False)
        yield jobs
    finally:
        shared.leave()


# Which commands, and which files together.

FREE = re.compile(r"--test|-[bfqvx]+|--?[\w-]+=.*|--no-[\w-]+")  # an option after which a file is not its value
# These need the whole run in one process: they sum up at its end, write one file, remember the last run, or say themselves how many workers there are.
WHOLE = re.compile(r"--(?:cov|coverage|experimental-test-coverage|junit-?xml|output|basetemp|lf|ff|nf|sw|last-failed|failed-first|new-first|stepwise|numprocesses|dist|collect-only|co"
                   r"|workers|maxWorkers|runInBand|test-concurrency|(?:no-)?file-?[pP]arallelism)(?![a-z])"
                   r"|-n(?:\d+|auto|logical)?$")
TAKES = {"-k", "-m", "-c", "-p", "-o", "-W", "-r", "--tb", "--maxfail", "--ignore", "--ignore-glob", "--deselect", "--rootdir", "--confcutdir", "--import-mode", "--durations", "--color"}
VALUES = TAKES | {"--import", "--require", "--loader", "--project", "--config", "--grep", "--testNamePattern"}
MANY = re.compile(r"--(?:projects?|selectProjects|ignoreProjects|reporters|\w+Patterns?)")  # these take all words up to the next option
FLAGS = re.compile(r"-[lqsvx]+|-r\w+|--?[\w-]+=.*|--(?:no|disable|strict)-[\w-]+|--(?:showlocals|exitfirst|quiet|verbose|strict|runxfail)")


# What gives a runner that is parallel by itself one worker: how many run at once, the batches alone decide. Playwright empties its folder when it begins.
ONE = {"playwright": ("--workers=1", "--output={}/results"), "vitest": ("--no-file-parallelism",), "jest": ("--maxWorkers=1",)}


def one_worker(head, folder):
    """The command of a batch that has this folder."""
    if affected.runner(head) == "node":
        return [*head, "--test-concurrency=1"]
    name = next((stem for word in head if (stem := Path(word).stem) in ONE), "")
    return [*head, *(word.format(folder) for word in ONE.get(name, ()))]


def settings(root):
    """{pattern: why} of the test files that run with nothing beside them, or None when the project wants no batches."""
    found = project_files.check_settings(root).get("batch", {})
    if found is False:
        return None
    alone = found.get("alone", {}) if isinstance(found, dict) and set(found) <= {"alone"} else None
    if not isinstance(alone, dict) or not all(isinstance(why, str) and why.strip() for why in alone.values()):
        raise ValueError(f'“batch” in {project_files.CHECK_CONFIG} is false, or {{"alone": {{"tests/timing/*": "why these run by themselves"}}}}.')
    return alone


def _pytest(command):
    """Where pytest stands in a command such as `python3 -m pytest` or `uv run pytest`, or None."""
    for n, word in enumerate(command):
        if Path(word).name.lower() in ("pytest", "pytest.exe"):
            return n if n == 0 or command[n - 1] == "-m" or command[1:2] == ["run"] else None
    return None


def split(root, directory, command, listed=(), silent=None, starts=list):
    """(the command without its test files, those files) when it can run in batches, else None. That takes at least two files, and a runner
    that affected.py or the project's settings know. `listed`: tests that `affected` wrote down, at the end of the command. pytest itself
    says which files its folders hold. `starts` makes a command one that this system can start."""
    if settings(root) is None or any(WHOLE.match(word) for word in command):
        return None
    if listed:
        head, files = list(command[:-len(listed)]), list(listed)
    elif (at := _pytest(command)) is not None:
        head, files = _of_pytest(list(command), at, directory, silent, starts)
    else:
        n = len(command)
        while n and (directory / command[n - 1]).is_file():
            n -= 1
        head, files = list(command[:n]), list(command[n:])
        if len(files) < 2:
            return None
        known = affected.runner(head) or any(own and head[:len(own)] == own for own in affected.runners(root, links.settings(root)[0]).values())
        if not known or head[-1].startswith("-") and not FREE.fullmatch(head[-1]):
            return None
    files = list(dict.fromkeys(files))
    return (head, files) if len(files) > 1 else None


def known_runner(head):
    """The runner of a command that runs the files behind it and no others, else "". A script of a package, make or tox can add some of its own, and
    a word that is neither an option nor its value can name more."""
    head = affected.plain(head)
    words = [re.sub(r"\.(?:exe|cmd)$", "", Path(word).name.lower()) for word in head[:1]] + list(head[1:])
    if start := next((s for s in (["npx"], ["bunx"], ["pnpm", "exec"], ["uv", "run"], ["poetry", "run"]) if words[:len(s)] == s), None):
        words = list(itertools.dropwhile(lambda word: word.startswith("-"), words[len(start):]))
    name, *rest = words or [""]
    if re.fullmatch(r"python(?:3(?:\.\d+)?)?|py", name):
        rest = affected.plain(["python", *rest])[1:]  # behind `uv run`
        name, rest = (rest[1], rest[2:]) if rest[:1] == ["-m"] and rest[1:2] in (["pytest"], ["unittest"]) else ("", rest)
    elif name in ("vitest", "playwright") and rest[:1] == [{"vitest": "run", "playwright": "test"}[name]]:
        rest = rest[1:]
    known = name in ("pytest", "unittest", "vitest", "jest", "playwright") or name == "node" and "--test" in rest
    return name if known and all(word.startswith("-") or before in VALUES for before, word in zip(["", *rest], rest)) else ""


def each(directory, command, tests):
    """(the command without its test files, those files) when a known runner runs exactly these, and all are among `tests`, else None. Each of them
    can run by itself then, and the exit of its own process says whether it failed."""
    n = len(command)
    while n and (directory / command[n - 1]).is_file():
        n -= 1
    head, files = list(command[:n]), list(dict.fromkeys(command[n:]))
    if not files or not (runner := known_runner(head)) or head[-1].startswith("-") and head[-1] != "--" and not FREE.fullmatch(head[-1]):
        return None
    if not all((directory / file).resolve() in tests for file in files):
        return None
    if runner in ("vitest", "jest", "playwright"):  # for these the name of a file is a pattern
        named = {Path(file).as_posix(): re.compile(re.escape(Path(file).as_posix()).replace(r"\.", "."), re.I) for file in files}
        if any(sum(bool(name.search(other)) for name in named.values()) > (other in named) for other in project_files.project_files(directory)):
            return None
    return head, files


def to_first(command):
    """The command of tests that have to fail. Playwright's ends at the first failure: each of the others would wait half a minute for the page that is not there.
    Those of other runners fail at once, and all that they say is of use."""
    browser = any(known_runner(command[:n]) == "playwright" and command[n] == "test" for n in range(1, len(command)))
    return [*command, "--max-failures=1"] if browser and not any(STOPS.fullmatch(word) for word in command) else list(command)


def cut(text):
    """What Playwright says of the tests that did not come to their turn, as a sentence, or ""."""
    found = re.search(r"^\s*(\d+) did not run$", re.sub(r"\x1b\[[\d;]*m", "", text), re.M)
    return f" The run ended there: {found[1]} more test{'s' * (found[1] != '1')} of the file did not run." if found else ""


# Options that choose among the tests of a file.
PICKS = re.compile(r"-(?:[kgt]|run(?:=.*)?)|--(?:grep|deselect|test-?name-?pattern|lf|last-failed|only-changed|shard)(?:=.*)?", re.I)


def _picks(command):
    """Whether a command runs only some of the tests that it names."""
    return any(PICKS.fullmatch(word) or word == "-m" and after not in ("pytest", "unittest") for word, after in zip(command, [*command[1:], ""]))


def names_all(command, cwd, tests):
    """Whether a typed command names each of these tests, or gives a runner that is known the folder in which it lies."""
    go = list(command[:2]) == ["go", "test"]
    known = 2 if go else next((n for n in range(len(command), 0, -1) if known_runner(command[:n])), 0)
    words = [word.replace("\\", "/") for word in command[known:] if not word.startswith("-")]
    place = lambda word: posixpath.normpath(posixpath.join(cwd, word))  # noqa: E731
    files = {place(one) for word in words for one in (word, word.replace(".", "/") + ".py")}
    folders = {place(word.removesuffix("...") or ".") for word in words if known and (not go or word.endswith("..."))}
    packages = {place(word) for word in words if go}
    return not _picks(command) and all(test in files or links.NAMED.search(test) and (
        (posixpath.dirname(test) or ".") in packages or any(folder == "." or test.startswith(f"{folder}/") for folder in folders)) for test in tests)


def _playwright(root, test):
    """The folder from which Playwright runs this test, or "" when it is none of Playwright's."""
    if not re.search(r"\.[cm]?[jt]sx?$", test):
        return ""
    says = lambda file, words: re.search(words, file.read_text(encoding="utf-8", errors="replace"))  # noqa: E731
    known = says(root / test, r"[\"']@playwright/(?:test|experimental-ct-[\w-]+)[\"']")
    for folder in PurePosixPath(test).parents:
        if config := next((root / folder).glob("playwright.config.*"), None):
            tests = says(config, r"\btestDir\s*:\s*[\"'`]([^\"'`]+)")
            return folder.as_posix() if known or tests and PurePosixPath(test).is_relative_to(posixpath.normpath(folder / tests[1])) else ""
    return "." if known else ""


def ways(root, tests, every, runs, whole, failed=(), taught=None):
    """[(folder, command, its test files, whether these can run in batches, the tests that it stands for, from the root)] that together run these tests: each as it was run before,
    else as its ending says. `runs`: (folder, command) of earlier checks that passed, `failed` of the others. `whole`: {test: (folder, command)} for commands that name no file,
    `taught` the same for the files of other typed checks."""
    own = links.settings(root)[0]
    usual = affected.runners(root, {**({".py": affected.UNITTEST} if project_files.is_overlord(root) else {}), **own})
    browser = functools.lru_cache(maxsize=None)(lambda file: _playwright(root, file) if (root / file).is_file() else "")
    ending = lambda file: posixpath.splitext(file)[1] + f" {browser(file)}".rstrip()  # noqa: E731
    seen, endings, several = ({}, {}), ({}, {}), set()

    def file_of(cwd, word, command):
        words = [word, *([word.replace(".", "/") + ".py"] if "unittest" in command else [])]
        return next((file for one in words if (file := posixpath.normpath(posixpath.join(cwd, one))) in every), "")
    for worse, (cwd, command) in [*((0, one) for one in runs), *((1, one) for one in failed)]:
        files = [file_of(cwd, word, command) for word in command]
        head = tuple(command[:next((n for n, file in enumerate(files) if file), 0)])
        if not any(files) or _picks(head):
            continue  # it names no test, or runs a part of its files
        if any("/" in w and not w.startswith("-") and posixpath.splitext(w)[1] and not (root / cwd / w).exists() for w in head):
            continue  # its script is gone
        way = (cwd, head)
        endings[worse].setdefault(way, set()).update(ending(f) for f in files if f)
        several.update([way] if len(head) > 1 and sum(map(bool, files)) > 1 else [])
        for file in filter(None, files):
            seen[worse].setdefault(file, []).append(way)

    def known(test):
        near = ([way for way, ends in some.items() if ending(test) in ends and (way[0] == "." or test.startswith(way[0] + "/"))] for some in endings)
        command = ["npx", "playwright", "test"] if browser(test) else usual.get(ending(test), [])
        fits = command and (command not in (["pytest"], affected.UNITTEST) or re.search(r"(?:^|/)test_[^/]+\.py$|_test\.py$", test))
        return seen[0].get(test) or seen[1].get(test) or next(filter(None, near), None) or ([] if test in whole or not fits else [(browser(test) or ".", tuple(command))])

    def alike(test):
        """How somebody ran this test, or else a test of its kind with a command that names none, also not by a part of its name, and so runs the new ones too."""
        name = lambda one: re.sub(r"[_.-]?tests?[_.-]?|[_.-]?spec[_.-]?", "", PurePosixPath(one).stem, flags=re.I) or PurePosixPath(one).stem  # noqa: E731
        near = [way for one, way in whole.items() if ending(one) == ending(test) and (way[0] == "." or test.startswith(way[0] + "/"))
                and not _picks(way[1]) and name(one).lower() not in " ".join(way[1]).lower()]
        return next((way for way in [*([taught[test]] if test in (taught or {}) else []), *near] if not any(file_of(way[0], word, way[1]) for word in way[1])), (".", []))
    left, found = {test: known(test) for test in tests}, []
    while ways_left := [way for some in left.values() for way in some]:
        cwd, head = best = max(dict.fromkeys(ways_left), key=lambda way: sum(way in some for some in left.values()))  # as few runs as possible
        files = {posixpath.relpath(test, cwd): test for test, some in left.items() if best in some}
        left = {test: some for test, some in left.items() if best not in some}
        runner = bool(known_runner(list(head))) or any(list(head[:len(one)]) == one for one in own.values())
        found += [(cwd, [*head, *files], [*files], runner, [*files.values()])] if runner or best in several else [(cwd, [*head, file], [file], False, [test]) for file, test in files.items()]
    unknown, unnamed = [], {}
    for test in left:
        crate = next((folder for folder in PurePosixPath(test).parents if (root / folder / "Cargo.toml").is_file()), None) if test.endswith(".rs") else None
        cwd, command = whole[test] if test in whole else (".", ["go", "test", f"./{posixpath.dirname(test)}"]) if test.endswith(".go") else (
            ".", ["cargo", "test", "--manifest-path", (crate / "Cargo.toml").as_posix(), *(["--test", PurePosixPath(test).stem] if PurePosixPath(test).parent == crate / "tests" else [])]) if crate else alike(test)
        unknown += [] if command else [test]
        unnamed.setdefault((cwd, tuple(command)), []).append(test)
    if unknown:
        raise ValueError(f"Nothing shows how to run {', '.join(unknown[:5])}. Run it once with --command and --file, or name its runner in {links.CONFIG}: from then on Overlord knows it.")
    return found + [(cwd, [*command], [], False, tests) for (cwd, command), tests in unnamed.items()]


def _of_pytest(command, at, directory, silent, starts):
    """(the command without its files and folders, the test files that it runs), or no files when that is not clear."""
    head, given, value, unsure = command[:at + 1], [], False, False
    for word in command[at + 1:]:
        if value or word.startswith("-"):
            unsure = not value and word not in TAKES and not FLAGS.fullmatch(word)
            value = not value and word in TAKES
            head.append(word)
        elif unsure or not (directory / word).exists():
            return head, []
        else:
            given.append(word)
    if given and all((directory / one).is_file() for one in given):
        return head, given
    ask = [*command[:at + 1], *(word for word in command[at + 1:] if not re.fullmatch(r"-[qv]+|--quiet|--verbose", word)), "--collect-only", "-q", "-rs"]
    with tempfile.TemporaryFile(dir=apart.parent()) as output:
        if project_files.run(starts(ask), directory, None, output, silent):
            return head, []  # the run itself says what is wrong
        output.seek(0)
        text = output.read().decode("utf-8", errors="replace").replace("\r\n", "\n")
    skipped = [m[1] for m in re.finditer(r"^SKIPPED \[\d+\] (\S.*?):\d+: ", text, re.M)]  # files that skip themselves have no tests to list
    text = re.sub(r"^SKIPPED .*$", "", text, flags=re.M)
    tests = re.findall(r"^(\S.*?)::", text, re.M)
    told = re.search(r"^\D*(\d+)(?:/\d+)? tests? collected", text, re.M)
    files = tests if told and int(told[1]) == len(tests) else [] if tests else re.findall(r"^(\S.*?): \d+$", text, re.M)
    return head, [*files, *skipped] if files and all((directory / one).is_file() for one in (*files, *skipped)) else []


def take(waiting, known, level, most):
    """The files of the next batch. The longest first, and each batch about as long as half of what is left for each of those that run at
    once: the last ones are short, and nobody waits for one long batch at the end. `most`: how many without a known time."""
    usual = statistics.mean(known.values()) if known else 1
    left = sorted(waiting, key=lambda file: (file in known, -known.get(file, 0)))
    aim = min(MOST, max(LEAST, sum(known.get(file, usual) for file in left) / (2 * max(2, level))))
    chosen, new, spent = [], 0, 0
    for file in left:
        time_of = known.get(file, usual)
        if chosen and spent + time_of > aim or file not in known and new >= most:
            continue
        chosen.append(file)
        new, spent = new + (file not in known), spent + time_of
    return chosen


# The run.

@dataclass
class Outcome:
    code: int  # 0 only when every file ran and none failed
    beside: list = field(default_factory=list)  # files that failed beside others and passed alone: the run fails all the same
    again: bool = False  # what failed ran once more alone already
    only_beside: bool = False  # nothing failed but these
    at_once: int = 1
    whys: dict = field(default_factory=dict)  # {file: why it failed} of those that ran each by itself
    none: list = field(default_factory=list)  # files in which no test ran
    failed: list = field(default_factory=list)  # files that failed, or of which nobody can say that they passed


class Batch:
    def __init__(self, files, again, beside, directory):
        self.files, self.again, self.beside = files, again, beside
        self.place, self.output = apart.Place(1, directory), None
        self.begun, self.size, self.quiet = time.monotonic(), 0, 0

    def leave(self, keep=False):
        self.place.leave(keep)
        if self.output:
            self.output.close()


def _counts(kind, text):
    """(tests that ran, tests that were skipped) by what a known runner says at its end."""
    number = lambda pattern: sum(int(n) for n in re.findall(pattern, text, re.M))  # noqa: E731
    if kind == "pytest":
        text = next((line for line in reversed(text.splitlines()) if re.search(r"\d+ \w+.* in [\d.]+s", line)), "")
        return number(r"(\d+) (?:passed|failed|xfailed|xpassed)"), number(r"(\d+) skipped")
    every, skipped = ((r"^Ran (\d+) tests?", r"\bskipped=(\d+)") if kind == "unittest" else (r"^\W+tests (\d+)$", r"^\W+skipped (\d+)$"))
    return number(every) - number(skipped), number(skipped)


# How a line begins that names what failed: pytest, unittest, jest and vitest, then node and Playwright.
FAILED = re.compile(r"^\W*(?:FAIL(?:ED)?|ERROR)\b|^\s*(?:✖|✘|\d+\) |not ok\b|test at\b|location:)")


def named(text, files):
    """Those of these files that a line about a failure names, by path, as a module or by the name alone. All of them when none is named."""
    lines = "\n".join(line.partition(" - ")[0] for line in text.splitlines() if FAILED.match(line))
    for names in (lambda f: (f, re.sub(r"\.py$", "", f).replace("/", ".")), lambda f: (os.path.basename(f), re.sub(r"\.py$", "", os.path.basename(f)))):
        if found := [f for f in files if any(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", lines) for name in names(f))]:
            return found
    return files


# A run that sums up its failures came to its end, unless it says or was told that it stops before.
SUMMED = re.compile(r"^(?:=+ )?(?:\d+ \w+, )*\d+ (?:failed|errors?)\b.* in [\d.]+s.*$|^\s+\d+ failed$|^\W*fail [1-9]\d*$", re.M)
STOPS = re.compile(r"-[a-z]*[xf]|--(?:exitfirst|maxfail|failfast|bail|max-failures|test-force-exit)(?:=.*)?")
EARLY = re.compile(r"^!+ (?:stopping after|Interrupted)|Testing stopped early", re.M)


def unproven(command, text, files):
    """Those of these files that have to run again after a failure: what failed, and all of them when nobody can say that the others came to their turn."""
    whole = SUMMED.search(text) or "unittest" in command and re.search(r"^FAILED \(", text, re.M)
    return named(text, files) if whole and not EARLY.search(text) and not any(STOPS.fullmatch(word) for word in command) else list(files)


NO_TEST = re.compile(r"error: Failed to spawn|(?:Error: )?No tests? (?:suite |files? )?found|Your test suite must contain at least one test")
# The line that says why a test failed: pytest's begins with E, the others name an error or what they expected.
WHY = re.compile(rf"^(?:E[ \t]+(\S.*)|[^\w\n]*((?!ImportError(?:: Failed to import| while importing) test module)(?:[\w.]*(?:Error|Exception)\b|error: |expect\(|Cannot find module|{NO_TEST.pattern}).*))$", re.M)


def why(text):
    """What a runner's output says first about why a test failed, or its last line."""
    if not (found := WHY.search(text)):
        return next((line.strip()[:200] for line in reversed(text.splitlines()) if line.strip()), "")
    if re.fullmatch(r"error: [|>][-+]?", said := (found[1] or found[2]).strip()):  # node writes YAML: the text stands below, further in
        margin = re.match(r"\s*", found[0])[0]
        said = " ".join(re.match(rf"(?:\n(?:{margin}[ \t]+\S.*|[ \t]*$))*", text[found.end():], re.M)[0].split())
    return said[:200]


def no_test(text):
    """Whether a runner failed without a test that did: the file holds none, or the runner is missing. Playwright says that a file holds none also when it could not load it, after the reason."""
    return bool(NO_TEST.match(why(text))) or not WHY.search(text) and not any(map(FAILED.match, text.splitlines()))


def passed_over(text, files):
    """Those of these files that vitest or jest left out though they passed: both sum up how many files ran, and say nothing about one that their settings exclude."""
    text = re.sub(r"\x1b\[[\d;]*m", "", text)
    ran = [int(one or other) for one, other in re.findall(r"^\s*(?:Test Files\s.*\((\d+)\)|Test Suites:.* (\d+) total)\s*$", text, re.M)]
    return ([f for f in files if f not in text] or list(files)) if ran and sum(ran) < len(set(files)) else []


class Batches:
    def __init__(self, root, directory, head, files, output, seconds, silent, say, each=False):
        self.root, self.directory, self.head, self.files, self.output = root, directory, head, files, output
        self.seconds, self.silent, self.say = seconds, silent, say
        self.kind = "pytest" if _pytest(head) is not None else affected.runner(head)
        own = [project_files.pattern(one) for one in settings(root) or ()]
        self.each, self.whys = each, {}
        self.alone = [f for f in files if each or any(p.match(self._name(f)) for p in own)]
        self.waiting = [f for f in files if f not in self.alone]
        self.running, self.failures, self.suspects, self.ran = [], [], [], set()
        self.passed, self.failed, self.beside, self.none, self.untold, self.unsure, self.proven = [], [], [], [], [], [], set()
        self.count, self.at_once, self.most, self.code, self.whole = 0, 0, 1, 0, None
        self.tests = [0, 0]
        self.why, self.told, self.told_at = "", "", 0

    def _name(self, file):
        place = self.directory / file
        return place.relative_to(self.root).as_posix() if place.is_relative_to(self.root) else place.as_posix()

    # What earlier runs of the project on this computer say.

    def _read(self):
        kept = project_files.git(self.root, "rev-parse", "--git-common-dir")  # the worktrees of a project learn together
        project = (self.root / kept.strip()).resolve() if kept else self.root
        self.notes = self.shared.folder / f"known-{hashlib.sha256(os.fsencode(project)).hexdigest()[:16]}.json"
        saved = self._saved()
        self.known = {f: saved["files"][self._name(f)] for f in self.files if self._name(f) in saved["files"]}
        self.need, self.free, self.took = saved["memory"], None, []

    def _saved(self):
        try:
            found = json.loads(self.notes.read_text(encoding="utf-8"))
            return {"files": {str(f): float(s) for f, s in found["files"].items()}, "memory": float(found["memory"])}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {"files": {}, "memory": NEED}

    def _learn(self, batch):
        usual = statistics.mean(self.known.values()) if self.known else 1
        guess = {f: max(0.01, self.known.get(f, usual)) for f in batch.files}
        for file, before in guess.items():
            now = batch.seconds * before / sum(guess.values())
            self.known[file] = round((self.known[file] + now) / 2 if file in self.known else now, 2)
        self.most = max(self.most, 2 * len(batch.files))

    def _save(self):
        saved = self._saved()  # another run may have written meanwhile
        files = {**saved["files"], **{self._name(f): s for f, s in self.known.items()}}
        if len(self.took) > 2:
            saved["memory"] = (saved["memory"] + min(4096, max(100, statistics.median(self.took)))) / 2
        durable.write(self.notes, json.dumps({"files": {f: s for f, s in files.items() if (self.root / f).is_file()}, "memory": round(saved["memory"])}))

    # The batches.

    def begin(self, files, again=False):
        batch = Batch(files, again, bool(self.running), self.directory)
        try:
            batch.output = tempfile.TemporaryFile(dir=apart.parent())
            batch.process = project_files.start([*(self.head if self.each else one_worker(self.head, batch.place.folder)), *files], self.directory, batch.output, batch.place)
        except BaseException:
            if hasattr(batch, "process"):
                project_files.stop(batch.process)
            batch.leave()
            raise
        for other in self.running:
            other.beside = True
        self.running.append(batch)
        self.ran.update(files)
        self.count, self.at_once = self.count + 1, max(self.at_once, len(self.running))

    def _ended(self, batch):
        self.running.remove(batch)
        batch.code, batch.seconds = batch.process.returncode, time.monotonic() - batch.begun
        batch.output.seek(0)
        text = batch.output.read().decode("utf-8", errors="replace").replace("\r\n", "\n")
        if not batch.again:
            self.tests = [a + b for a, b in zip(self.tests, _counts(self.kind, text))]
        if len(batch.files) == len(self.files):
            self.whole = text  # nothing was split: the output of the command itself
        if batch.code == 0:
            self._learn(batch)
            left = passed_over(text, batch.files)
            (self.beside if batch.again else self.passed).extend(f for f in batch.files if f not in left)
            if left:
                self.code = self.code or 1
                self.none += left
                self.failures.append((batch, text))
        elif batch.code == 5 and self.kind in ("pytest", "unittest") and not batch.again:
            self.none += batch.files  # beside other files, a file without a test is no failure for these either
            self.proven.update(batch.files)
        elif self.each and (no_test(text) or batch.code == 4 and self.kind == "pytest") or NO_TEST.match(why(text)):  # pytest did not get as far as the tests
            self.code = self.code or batch.code
            self.none += batch.files
            self.whys.update(dict.fromkeys(batch.files, why(text)))
            self.failures.append((batch, text))
        elif batch.again:
            self.failed += batch.files
        else:
            self.code = self.code or batch.code
            bad = named(text, batch.files)
            self.whys.update(dict.fromkeys(batch.files, why(text) + cut(text)) if self.each else {})
            self.unsure += [f for f in batch.files if f not in bad]  # it may have stopped at the first failure
            self.proven |= {*batch.files} - {*unproven(self.head, text, batch.files)}
            self.failures.append((batch, text))
            if batch.beside:
                self.suspects += bad
            else:
                self.failed += bad
        batch.leave(keep=batch.code != 0 and batch.files[0] not in self.none)

    def _fill(self, step):
        """Start what can start now."""
        self.why = ""
        while self.waiting:
            if why := self.pace.why_not(len(self.running), self.shared.others(), step):
                self.why = f", not more: {why}" if why != LATER else ""
                break
            files = take(self.waiting, self.known, self.pace.level, self.most)
            self.waiting = [f for f in self.waiting if f not in files]
            self.begin(files)
        self.shared.tell(len(self.running), bool(self.waiting))
        if self.running or self.waiting:
            return
        if self.alone:
            size = 1 if self.each else len(self.alone)
            self.why, files, self.alone = ", with nothing beside it", self.alone[:size], self.alone[size:]
            self.begin(files)
        elif self.suspects:
            self.again = True
            if len(self.suspects) > AGAIN:
                self.suspects, self.untold = self.suspects[:AGAIN], self.suspects[AGAIN:]
            self.why = ", what failed runs once more alone"
            self.begin([self.suspects.pop(0)], again=True)

    def _tell(self, now):
        done = len(self.files) - len(self.waiting) - len(self.alone) - sum(len(b.files) for b in self.running if not b.again)
        text = f"{done} of {len(self.files)} test files, {len(self.running)} at once{self.why}"
        if self.say and (text != self.told or now - self.told_at >= 60):
            self.told, self.told_at = text, now
            self.say(text)

    def go(self):
        self.shared, self.again = Shared(), False
        self.pace = Pace(min(filter(None, (self.shared.inside, project_files.share(self.root)[0])), default=None))
        started = looked = time.monotonic()
        try:
            self._read()
            meter, wait = Meter(), LOOK
            self._fill(lambda: False)
            while self.running:
                time.sleep(TICK)
                now = time.monotonic()
                ended = [batch for batch in self.running if batch.process.poll() is not None]
                for batch in ended:
                    self._ended(batch)
                self._watch(now - started)
                if look := now - looked >= wait:
                    load, looked, wait = meter.look(), now, LOOK * random.uniform(0.8, 1.2)  # several runs do not look at the same moment
                    self._looked(load, now)
                if ended or look:
                    self._fill(self.shared.step if look else lambda: False)
                    self._tell(now)
            self._save()
            return self._report(time.monotonic() - started)
        except BaseException as why:
            project_files.stop(*(batch.process for batch in self.running if hasattr(batch, "process")), gently=project_files.ended(why))
            for batch in self.running:
                batch.leave()
            raise
        finally:
            self.shared.leave()

    def _looked(self, load, now):
        if load.free is not None:
            self.free = load.free if self.free is None else self.free
            if self.running:
                self.took.append((self.free - load.free) / len(self.running))
        young = sum(now - batch.begun < 10 for batch in self.running)  # they have not taken their memory yet
        self.pace.looked(load, self.need * (1 + young), len(self.running))

    def _watch(self, spent):
        """Stop a run that is too long for the caller, or a batch of which wrote nothing for a long time."""
        for batch in self.running:
            before, batch.size = batch.size, os.fstat(batch.output.fileno()).st_size
            batch.quiet = 0 if batch.size != before else batch.quiet + TICK  # counted and not measured, as in project_files.run
        hangs = next((batch for batch in self.running if self.silent and batch.quiet >= self.silent), None)
        if hangs or self.seconds is not None and spent >= self.seconds:
            for batch in [hangs] if hangs else self.running:
                batch.output.seek(0)
                self._write(f"Still running: {', '.join(batch.files)}\n" + batch.output.read().decode("utf-8", errors="replace"))
            command = [*self.head, *self.files]
            raise project_files.Silent(command, self.silent, spent) if hangs else subprocess.TimeoutExpired(command, self.seconds)

    def _write(self, text):
        self.output.write(f"{text.rstrip()}\n".encode())

    def _report(self, seconds):
        never = [f for f in self.files if f not in self.ran]
        self.failed += self.untold
        if not self.code and not self.passed and not self.failed:
            self.code = 5
        none = f"No test ran in: {', '.join(self.none)}" if self.none else ""
        if self.whole is not None and self.count == 1:
            self._write("\n".join(filter(None, (self.whole.rstrip("\n"), none))))
            return Outcome(self.code, whys=self.whys, none=self.none, failed=[f for f in self.files if self.code and f not in {*self.passed, *self.proven}])
        kinds = (("passed", self.passed), ("failed", self.failed), ("passed only alone", self.beside), ("in a batch with a failure", self.unsure), ("without a test", self.none))
        ran, skipped = self.tests
        self._write(f"{len(self.files)} test files in {self.count} batches, up to {self.at_once} at once, in {project_files.span(seconds)}: "
                    + ", ".join(f"{len(files)} {kind}" for kind, files in kinds if files) + "."
                    + (f" {ran} tests ran{f', {skipped} were skipped' if skipped else ''}." if ran or skipped else ""))
        if none:
            self._write(none)
        for batch, text in self.failures:
            self._write(f"\n--- {', '.join(batch.files)}: exit {batch.code} after {project_files.span(batch.seconds)}, files in {batch.place.folder}\n{text}")
        self._write("") if self.failures else None
        if self.failed:
            self._write(f"Failed: {', '.join(self.failed)}" + (f". The last {len(self.untold)} did not run again alone: too many failed." if self.untold else ""))
        if never:
            self.code = self.code or 1
            self._write(f"Never ran: {', '.join(never)}")
        if self.beside:
            self._write(f"Failed beside other tests and passed alone: {', '.join(self.beside)}. That is a failure: they share something with the others, such as a "
                        "database, a port, a folder or a name. Give each run its own: OVERLORD_BATCH is a number that no other run on this computer has at that time, TMPDIR a folder "
                        f'of its own. What cannot run beside others goes into {project_files.CHECK_CONFIG}, with the reason: "batch": {{"alone": {{"{self.beside[0]}": "why"}}}}. When most of them cannot: "batch": false.')
        return Outcome(self.code, self.beside, self.again, bool(self.beside) and not self.failed and not never, self.at_once, self.whys, self.none, [f for f in self.files if f not in {*self.passed, *self.proven}])


def run(root, directory, head, files, output, seconds=None, silent=None, say=None, each=False):
    """Run each of these files once behind the command `head`, and write what came of it into `output`. Raises like project_files.run.
    `each`: one after the other, in a process of its own."""
    return Batches(Path(root), Path(directory), list(head), list(files), output, seconds, silent, say, each).go()


def printer():
    """For a run that a person or another check watches: its progress on stderr, every ten seconds at most and every minute at least."""
    last = [0]

    def say(text):
        if time.monotonic() - last[0] >= 10 or re.search(r"\b(\d+) of \1 ", text):
            last[0] = time.monotonic()
            print(text, file=sys.stderr, flush=True)
    return say


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    root, here = Path(__file__).resolve().parents[2], Path.cwd()
    project_files.end_with_me()
    if argv[0] == "--aside":
        import work  # it imports this file too
        argv, most = argv[1:], apart.aside()
        os.environ[apart.JOBS] = str(min(most, _given() or most))
        if not argv or (why := work.not_now(argv, here)):
            print(why if argv else __doc__.strip(), file=sys.stderr)
            return 1
    with tempfile.TemporaryFile(dir=apart.parent()) as output:
        try:
            silent = project_files.silence(root)
            if found := split(root, here, argv, silent=silent):
                code = run(root, here, *found, output, silent=silent, say=printer()).code
            else:
                with room(root) as jobs:
                    code = project_files.run(argv, here, None, output, silent, jobs=jobs)
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            code = 1
            print(f"Stopped: it {error}." if isinstance(error, project_files.Silent) else error, file=sys.stderr)
        output.seek(0)
        sys.stdout.buffer.write(output.read())
        sys.stdout.flush()
    return code if 0 <= code < 256 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
