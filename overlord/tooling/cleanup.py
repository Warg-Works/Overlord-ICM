"""Removes what finished modules leave behind: merged branches, their worktrees and scratch folders, and builds that nobody used for a while.

When it is not sure, it keeps the thing and says why. A folder is first moved aside in one step and then deleted, so a run that is cut off
leaves no half folder: the next run deletes the rest. What goes is written into cleaned.md, a branch with its last commit before it goes.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import errno
import filecmp
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

import apart
import durable
import private
from project_files import WORKFLOW_ROOTS, git
import roadmap
import unsaved

FILE, LOG = "overlord/_config/cleanup.json", "overlord/docs/cleaned.md"
DEFAULTS = {"finished_modules": "auto", "builds": "ask", "unused_days": 14, "container_label": ""}
COMMAND = "python3 overlord/tooling/work.py cleanup"
HEAD = ("# Cleaned up\n\nWhat Overlord removed, newest last. `git branch <name> <commit>` brings a branch back. When git no longer has the commit of a pull request, "
        "`git fetch origin pull/<number>/head` gets it first.\n")
# Folders that a project can make again, and the files beside them of which one says how. Tools fill the last ones by themselves.
PYTHON = ("pyproject.toml", "setup.py", "requirements*.txt", "Pipfile")
OUTPUT = ("package.json", "Cargo.toml", *PYTHON, "CMakeLists.txt", "Makefile", "go.mod", "build.gradle*", "pom.xml")
BUILDS = {"target": ("Cargo.toml", "pom.xml"), "dist": OUTPUT, "build": OUTPUT, ".next": ("package.json",), "node_modules": ("package.json",), ".venv": PYTHON, "venv": PYTHON,
          **dict.fromkeys(("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis", ".tox", ".nox", ".gradle", ".turbo", "test-results"), ())}
AGAIN = re.compile(r"(?:.*/)?(?:[^/]+\.(?:pyc|tsbuildinfo)|\.coverage|\.DS_Store)")
SMALL = 10_000_000  # bytes: a smaller build is not worth a question
DAY, MOST = 86400, 1000  # seconds; pull requests to ask for
WORDS = {"branch": ("branch", "branches"), "worktree": ("worktree", "worktrees"), "scratch": ("scratch folder", "scratch folders"), "build": ("build", "builds"),
         "image": ("container image", "container images"), "volume": ("container volume", "container volumes")}


@dataclass
class Thing:
    kind: str  # one of WORDS
    name: str
    why: str  # it may go, or it stays
    mode: str = ""  # auto or ask, "" for what stays
    size: int = 0
    place: Path | None = None
    commit: str = ""  # of a branch, and what the server has
    server: str = ""
    needs: str = ""  # of a branch the worktree that has to go first, of a worktree its branch
    stuck: bool = False  # it stays although its module is finished
    notes: list = field(default_factory=list)  # what stays of a scratch folder
    inner: list = field(default_factory=list)  # worktrees in it
    tool: str = ""

    def shown(self):
        return {"kind": self.kind, "name": self.name, "why": self.why, **({"size": amount(self.size)} if self.size else {})}


def amount(size):
    """A number of bytes in words: 4.4 GB."""
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB" if size >= 1e6 else "under 1 MB"


def read(root):
    """The settings of a project. What the file does not say has its default."""
    file = Path(root) / FILE
    try:
        found = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    except ValueError as error:
        raise ValueError(f"{FILE} is no valid JSON: {error}.") from None
    if not isinstance(found, dict) or set(found) - set(DEFAULTS):
        raise ValueError(f"{FILE} holds one object with {', '.join(DEFAULTS)}, such as {json.dumps(DEFAULTS)}.")
    found = {**DEFAULTS, **found}
    if any(found[name] not in ("auto", "ask", "off") for name in ("finished_modules", "builds")):
        raise ValueError(f'finished_modules and builds in {FILE} are "auto", "ask" or "off".')
    if type(found["unused_days"]) is not int or found["unused_days"] < 1:
        raise ValueError(f"unused_days in {FILE} is a whole number from 1.")
    if not isinstance(found["container_label"], str) or not re.fullmatch(r"(?:[\w./-]+(?:=[\w./:-]+)?)?", found["container_label"]):
        raise ValueError(f'container_label in {FILE} is a label such as "my-project.tests=1", or "".')
    return found


def _run(root, *command, said=b"", seconds=60):
    """What a command prints, or None when it fails, takes too long or is missing. It never asks for a password."""
    try:
        done = subprocess.run(command, cwd=root, input=said, capture_output=True, timeout=seconds, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode("utf-8", errors="replace") if done.returncode == 0 else None


# Where things are.

def _shared(root):
    """The folder that all worktrees of the project share, git's own, or None without git."""
    found = git(root, "rev-parse", "--git-common-dir")
    return (Path(root) / found.strip()).resolve() if found else None


def _name(root):
    """A name for the project that no other one on this computer has. Its worktrees have the same."""
    place = _shared(root) or Path(root).resolve()
    words = re.sub(r"[^a-z0-9]+", "-", (place.parent if place.name == ".git" else place).name.lower())[:16].strip("-") or "project"
    return f"{words}-{hashlib.sha256(os.fsencode(place)).hexdigest()[:8]}"


def _notebook(root):
    """The path of this tool's lock and notes, without an ending. They belong to this computer."""
    shared = _shared(root)
    return shared / "overlord-cleanup" if shared else apart.home() / f"cleanup-{_name(root)}"


def _noted(root):
    try:
        found = json.loads(_notebook(root).with_suffix(".json").read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _home(root):
    """The project's own folder, when this one is the worktree of a module, or ""."""
    places = (git(root, "rev-parse", "--git-dir", "--git-common-dir") or "").splitlines()
    return str(next(iter(_worktrees(root)))) if len({(root / place).resolve() for place in places}) > 1 else ""


@contextmanager
def _alone(root):
    """Only one session cleans a project at a time."""
    with _notebook(root).with_suffix(".lock").open("a+b") as handle:
        if not apart.try_lock(handle):
            raise BlockingIOError("Another session is cleaning up this project. Go on; nothing is left for you to do.")
        yield


def scratch(root, module):
    """The folder for what is made to try something while a module is built. It goes after the merge. "" where none can be made."""
    usual = Path(tempfile.gettempdir()) / "opencode"  # the only one outside of the project that OpenCode opens to its agents without a question
    above = usual if os.environ.get("OPENCODE") and usual.is_dir() else apart.parent()
    folder = above / f"overlord-scratch-{_name(root)}" / module.lower()
    return str(folder) if apart.make(folder.parent) and apart.make(folder) else ""


def _scratches(root):
    """The scratch folders of the project's modules. Where they are depends on the temporary folder that a session got."""
    name, usual, disk = f"overlord-scratch-{_name(root)}", Path(tempfile.gettempdir()), Path(apart.DISK or tempfile.gettempdir())
    above = {usual / name, usual / "opencode" / name, disk / name, disk / "opencode" / name, *disk.glob(f"*/{name}"), *disk.glob(f"*/opencode/{name}")}
    return sorted(one for place in above if apart.mine(place) for one in place.iterdir() if re.fullmatch(r"m\d+", one.name) and apart.mine(one))


# What a folder holds.

def _short(root, place):
    """The name of a worktree, as git's commands take it."""
    return f"../{Path(place).name}" if Path(place).parent == root.parent else str(place)


def _measure(folder, *, ours=True):
    """(its bytes, when something in it was last used, why it has to stay or ""). `ours`: nothing in it may be a repository, or belong to another user."""
    size, used, todo, top = 0, folder.lstat().st_mtime, [folder], os.path.realpath(folder)
    if mounted := next((point for point, _ in apart.mounts() if point.startswith(f"{top}/")), ""):
        return size, used, f"something is mounted in it: {mounted}"
    while todo:
        try:
            with os.scandir(todo.pop()) as entries:
                for one in entries:
                    found = one.stat(follow_symlinks=False)
                    if one.is_dir(follow_symlinks=False) and not getattr(found, "st_reparse_tag", 0):  # a junction of Windows is a link
                        todo.append(one.path)
                    else:
                        size += found.st_size // max(1, found.st_nlink)  # what has other names too gives no space
                        used = max(used, found.st_atime)
                    used = max(used, found.st_mtime, found.st_ctime)
                    if ours and one.name == ".git" and Path(one.path).parent != folder:
                        return size, used, f"it holds a repository of its own: {one.path}"
                    if ours and os.name != "nt" and found.st_uid != os.getuid():
                        return size, used, f"it holds files of another user: {one.path}"
        except OSError as error:
            return size, used, f"it cannot be read: {error.strerror}"
    return size, used, ""


def _reads_noted(folder):
    """Whether this disk notes when a file was last read. Where it does not, a folder in daily use looks forgotten."""
    then = time.time() - 2 * DAY
    with tempfile.TemporaryFile(dir=folder, buffering=0) as probe:
        probe.write(b"x")
        os.utime(probe.fileno() if os.utime in os.supports_fd else probe.name, (then, then))
        probe.seek(0)
        probe.read()
        return abs(os.fstat(probe.fileno()).st_atime - then) > 1


def _made_again(folder, name):
    """Whether this folder is one that the project can make again."""
    beside = BUILDS.get(Path(name).name)
    return beside is not None and (not beside or any(True for one in beside for _ in (folder / name).parent.glob(one)))


def _unrecorded(root, folder):
    """The reports and notes in a scratch folder whose words are nowhere else: neither in git nor in the records."""
    found = []
    for at, folders, files in os.walk(folder):
        if "CACHEDIR.TAG" in files:  # a tool filled it
            folders.clear()
            continue
        folders[:] = [one for one in folders if one not in (".git", "node_modules", ".venv", "venv")]
        found += [file for one in files if one.lower().endswith((".md", ".txt") if Path(at) == folder else ".md")
                  and not (file := Path(at, one)).is_symlink() and "\n" not in str(file) and not unsaved.MADE.search(file.as_posix())]
    ids = found and _run(root, "git", "hash-object", "--stdin-paths", said=os.fsencode("\n".join(map(str, found))))
    held = (_run(root, "git", "cat-file", "--batch-check", said=ids.encode()) or "").splitlines() if ids else []
    if len(held) == len(found):
        found = [file for file, line in zip(found, held) if line.endswith(" missing")]
    lines = lambda text: [" ".join(line.split()) for line in private.clean(text).splitlines() if line.strip()]  # noqa: E731
    known = "\n".join(line for file in (root / "overlord/docs").rglob("*.md") for line in lines(file.read_text(encoding="utf-8", errors="replace"))) if found else ""
    return [file for file in found if any(line not in known for line in lines(file.read_text(encoding="utf-8", errors="replace")))]


def _bytes_of(file):
    try:
        return file.read_bytes()
    except OSError:
        return b""


def _used(places):
    """Which of these folders running programs name: where they work, what they have open or loaded, their words and variables. None where
    nobody can say. Windows needs no look: it does not move a folder that is in use."""
    if not places or os.name == "nt":
        return set()
    said = []
    if sys.platform == "linux":
        for one in Path("/proc").glob("[0-9]*"):
            try:
                at, words = os.readlink(one / "cwd"), (one / "cmdline").read_bytes()
                said += [at, os.readlink(one / "exe"), *(os.readlink(link) for link in (one / "fd").iterdir())]
            except OSError:  # it ended, or is not this user's
                continue
            if b"cleanup" not in words:  # the command that runs this names what it cleans
                said += [os.path.normpath(os.path.join(at, os.fsdecode(word))) for word in words.split(b"\0") if word] + [os.fsdecode(words)]
                said += [os.fsdecode(word) for word in _bytes_of(one / "environ").split(b"\0") if not word.startswith(b"OLDPWD=")]
            said.append(os.fsdecode(_bytes_of(one / "maps")))
    else:
        if (listed := _run("/", "lsof", "-nPw", "-Fn")) is None:
            return None
        said = [listed]
    text = "\n".join(said).replace("\0", "\n")
    return {place for place in places for name in {str(place), os.path.realpath(place)} if name in text and re.search(rf"{re.escape(name)}(?![\w.+-])", text)}


# What may go, and what stays.

def _unfinished(rm, module):
    """Why nothing of a module goes yet, or ""."""
    if module is None:
        return "the roadmap has no such module"
    if "signoff" not in module.fields or any(not one.done for one in rm.descendants(module.id)):
        return f"{module.id} is not finished"
    return f"the tidying up after {module.id} is still due" if roadmap.tidying(module) else ""


def mark(root, module):
    """Remember that Overlord built this module on the branch in use, whatever its name. Git forgets it with the branch."""
    now = (git(root, "branch", "--show-current") or "").strip()
    if module and re.match(rf"{module}(?!\d)", now, re.I):
        git(root, "config", f"branch.{now}.overlord", module)


def _whose(rm, name):
    """(the module that a branch is named after or None, whether Overlord gives such a name)."""
    number = re.match(r"m(\d+)(?!\d)", name, re.I)
    module = rm.items.get(f"M{number[1]}") if number else None
    return module, bool(module and re.fullmatch(rf"(?:{re.escape(roadmap.branch_name(module))}|{module.id.lower()}-(?:fix|tidy))(?:-\d+)?", name))


def _own_branches(root, rm):
    """[(name, last commit, the folder where it is checked out, its module or None, whether Overlord made it)] of the branches on this computer."""
    marks = dict(re.findall(r"^branch\.(.+)\.overlord (M\d+)$", git(root, "config", "--get-regexp", r"^branch\..*\.overlord$") or "", re.M))
    found = []
    for line in (git(root, "for-each-ref", "--format=%(refname:short)%00%(objectname)%00%(worktreepath)", "refs/heads") or "").splitlines():
        name, commit, place = line.split("\0")
        module, made = _whose(rm, name)
        found.append((name, commit, place, module, made or bool(module) and marks.get(name) == module.id))
    return found


def _server(root, dev):
    """({branch: its last commit} on the server, why nobody knows). Fetches its dev. Without a server there is nothing to know."""
    if git(root, "remote", "get-url", "origin") is None:
        return {}, ""
    listed = _run(root, "git", "ls-remote", "--heads", "origin")
    heads = {name: commit for commit, name in re.findall(r"^(\w+)\trefs/heads/(.+)$", listed or "", re.M)}
    if listed is None or dev in heads and _run(root, "git", "fetch", "--quiet", "origin", dev) is None:
        return {}, "the server does not answer"
    return heads, ""


def _pulls(root, gh, *which):
    """(pull requests on GitHub, why nobody knows). A server that is a folder has none."""
    url = (git(root, "remote", "get-url", "origin") or "").strip()
    if not url or url.startswith("file://") or (Path(root) / url).exists():
        return [], ""
    if "github.com" not in url:
        return [], "only GitHub can be asked whether a pull request is open"
    try:
        found = gh(root, "pr", "list", "--limit", str(MOST), "--json", "number,headRefName,baseRefName,headRefOid", *which)
    except ConnectionError as error:
        return [], f"nobody knows whether a pull request is open: {error}"
    if found is None:
        return [], "nobody knows whether a pull request is open: gh is missing or not logged in"
    return json.loads(found), "" if found.count('"number"') < MOST else "GitHub has more pull requests than can be looked through"


def _branches(root, rm, lines, gh, mode, itself):
    """(the branches and worktrees, the modules that have work which is not in dev)."""
    now, main, dev, local, _ = lines
    every, things, waiting = [one for one in _own_branches(root, rm) if one[0] not in (main, dev)], [], set()
    heads, unknown = _server(root, dev) if any(not _unfinished(rm, module) for module in rm.modules()) else ({}, "")
    every += [(f"origin/{name}", heads[name], "", *_whose(rm, name)) for name in sorted(heads.keys() - local - {main, dev}) if _whose(rm, name)[0]]
    into = heads.get(dev) or next((f"refs/heads/{one}" for one in (dev, main) if one in local), "")
    merged = opened = None
    for name, commit, place, module, made in every:
        there, by = heads.get(name.removeprefix("origin/"), ""), ""
        why = unknown or f"{dev} is not on the server" * bool(there and dev not in heads)
        if missing := [one for one in {commit, there or commit} if git(root, "merge-base", "--is-ancestor", one, into) is None]:
            if made and merged is None:  # squashed or rebased: GitHub knows the last commit of each branch that it merged
                merged = {pull["headRefOid"]: pull["number"] for pull in _pulls(root, gh, "--state", "merged", "--base", dev)[0]}
            by = f" by pull request {merged[missing[0]]}, as other commits" if all(one in (merged or {}) for one in missing) else ""
            where = " on the server" if dev in heads else ""
            why = why or ("" if by else f"its commits are not in {dev}{where}, and nothing proves that they were squashed or rebased")
        if why and module:
            waiting.add(module.id)
        early = _unfinished(rm, module) if made else "nothing shows that Overlord made it"
        why = early or why
        if not why:
            opened = opened or _pulls(root, gh, "--state", "open")
            number = next((pull["number"] for pull in opened[0] if name.removeprefix("origin/") in (pull["headRefName"], pull["baseRefName"])), "")
            why = f"pull request {number} is open" if number else opened[1] if there else ""  # a pull request needs the branch on the server
        if not why and name == now:
            why = "it is the branch in use"
        elif not why and place:
            size, reason = _worktree(root, name, Path(place))
            things.append(Thing("worktree", _short(root, place), reason or f"{module.id} is merged into {dev}, and nothing in it is unsaved",
                                "" if reason else mode, size, Path(place), needs=name, stuck=bool(reason)))
            why = f"it is open in {_short(root, place)}" if reason else ""
        # What others see goes by itself only where the user lets Overlord merge by itself, and a branch that is not on this computer never does.
        allowed = "ask" if there and not (itself and name in local) else mode
        where = "" if not there else ", also on the server" if name in local else ", only on the server"
        things.append(Thing("branch", name, why or f"merged into {dev}{by}{where}", "" if why else allowed, commit=commit, server=there, needs=place, stuck=bool(why and not early)))
    return things, waiting


def _worktrees(root):
    """{folder: what git says of it} for the worktrees of the project."""
    return {Path(block.splitlines()[0][9:]): block for block in (git(root, "worktree", "list", "--porcelain") or "").strip().split("\n\n") if block}


def _worktree(root, name, place):
    """(bytes, why the folder of a finished module stays or "")."""
    if place != root.parent / f"{root.name}-{name}" or place.is_symlink():
        return 0, "Overlord did not make this folder"
    if re.search(r"^locked", _worktrees(root).get(place, "locked"), re.M):
        return 0, "it is locked"
    if not place.exists():
        return 0, ""  # a run was cut off after it moved the folder
    if (place / ".gitmodules").exists():
        return 0, "it has submodules, whose commits may be nowhere else"
    listed = git(place, "status", "--porcelain", "-z", "--no-renames", "--ignored", "--untracked-files=normal")
    if listed is None:
        return 0, "git cannot read it"
    rest = [entry for entry in listed.split("\0") if entry and not unsaved.by_itself(place, entry[3:] + "all" * entry.endswith("/"))]
    if changed := [entry[3:] for entry in rest if not entry.startswith("!!")]:
        return 0, f"not committed: {', '.join(changed[:3])}"
    if own := [one for one in (entry[3:] for entry in rest) if not (AGAIN.fullmatch(one) or one.endswith("/") and _made_again(place, one) or _same(place / one, root / one))]:
        return 0, f"files of its own that git ignores: {', '.join(own[:3])}"
    size, _, why = _measure(place)
    return size, why


def _same(one, other):
    """Whether two files hold the same, such as a copied .env."""
    try:
        return one.is_file() and other.is_file() and not one.is_symlink() and filecmp.cmp(one, other, shallow=False)
    except OSError:
        return False


def _scratch_things(root, rm, mode, waiting):
    things, places = [], _worktrees(root)
    for folder in _scratches(root):
        module = rm.items.get(folder.name.upper())
        inner = [place for place in places if place.is_relative_to(folder.resolve())]
        early = _unfinished(rm, module) or (f"{module.id} is not merged yet" if module.id in waiting else "")
        why = early
        if not why and any("\ndetached" in places[one] and not git(root, "for-each-ref", "--count=1", "--contains", re.search(r"^HEAD (\w+)", places[one], re.M)[1]) for one in inner):
            why = "a worktree in it has commits that no branch has"
        size, _, wrong = (0, 0, "") if why else _measure(folder, ours=False)
        notes = [] if why or wrong else _unrecorded(root, folder)
        if notes and size == sum(note.lstat().st_size for note in notes):
            why = f"only words that are nowhere else are left: {', '.join(note.name for note in notes[:3])}"
        why = why or wrong
        words = f"made while {folder.name.upper()} was built" + (f". What is written nowhere else stays: {', '.join(note.name for note in notes[:3])}" if notes else "")
        things.append(Thing("scratch", str(folder), why or words, "" if why else mode, size, folder, notes=notes, inner=inner, stuck=bool(why and not early)))
    return things


def _builds(root, mode, days, busy):
    """Folders that git ignores and the project can make again."""
    things, reads = [], None
    for name in (_run(root, "git", "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z") or "").split("\0"):
        folder = root / name
        if not name.endswith("/") or name.split("/")[0] in WORKFLOW_ROOTS or not _made_again(root, name) or folder.is_symlink():
            continue
        size, used, why = _measure(folder)
        if size < SMALL:
            continue
        if reads is None:
            reads = _reads_noted(_shared(root))
        since = max(0, int((time.time() - used) / DAY))
        why = why or busy or ("" if since >= days else "used today" if not since else f"used {since} day{'s' * (since > 1)} ago")
        words = f"last used {since} days ago" if reads else f"last changed {since} days ago; this disk does not note when it was last read"
        things.append(Thing("build", name.rstrip("/"), why or f"the project can make it again, {words}", "" if why else mode if reads else "ask", size, folder))
    return things


def _bytes(text):
    """1.11 GB, as Docker and Podman say it, as a number."""
    found = re.match(r"([\d.]+) ?([kKMGT]?)i?B", text)
    return int(float(found[1]) * 1000 ** " KMGT".index(found[2].upper() or " ")) if found else 0


def _containers(root, mode, days, label):
    """Container images and volumes with the label of this project's own tests. All others are only counted."""
    if not label and not any(True for one in ("Dockerfile*", "Containerfile*", "*compose*.y*ml") for _ in root.glob(one)):
        return []
    things, seen, others = [], set(), set()
    for tool in filter(shutil.which, ("docker", "podman")):
        for kind, asked, shape in (("image", ("images", "--no-trunc"), "{{.ID}}\t{{.Size}}"), ("volume", ("volume", "ls"), "{{.Name}}\t")):
            every = (_run(root, tool, *asked, "--format", shape, seconds=20) or "").splitlines()
            ours = (_run(root, tool, *asked, "--filter", f"label={label}", "--format", shape, seconds=20) or "").splitlines() if label else []
            others |= set(every) - set(ours)
            for name, size in (line.split("\t") for line in dict.fromkeys(ours)):
                if name in seen:  # `docker` may be another name of podman
                    continue
                seen.add(name)
                said = _run(root, tool, kind, "inspect", "--format", "{{.Created}}" if kind == "image" else "{{.CreatedAt}}", name, seconds=20) or ""
                made = re.match(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)", said)
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(f"{made[1]}T{made[2]}+00:00")).days if made else 0
                old = age > days  # one day more: the time zone is not always said
                things.append(Thing(kind, name, f"made by this project's tests {age} days ago" if old else f"made {age} days ago" if made else "nobody knows how old it is",
                                    mode if old else "", _bytes(size), tool=tool))
    if others:
        why = f"{len(others)} without the label of this project's tests" if label else f"{len(others)}, and container_label in {FILE} names no label of this project's tests"
        things.append(Thing("image", "other images and volumes", why))
    return things


def look(root, rm, lines, gh, *, itself=False, busy=""):
    """Everything that could be cleaned, with why it may go or why it stays."""
    config, things = read(root), []
    modules, builds = config["finished_modules"], config["builds"]
    if modules != "off":
        things, waiting = _branches(root, rm, lines, gh, modules, itself) if lines else ([], set())
        things += _scratch_things(root, rm, modules, waiting)
    if builds != "off":
        things += _builds(root, builds, config["unused_days"], busy) if lines else []
        things += _containers(root, builds, config["unused_days"], config["container_label"])
    return things


# Remove it.

def _aside(place, shared):
    """Move a folder out of the way in one step. Returns why that is not possible, or ""."""
    try:
        (shared / "overlord-gone").mkdir(exist_ok=True)
        os.rename(place, shared / "overlord-gone" / f"{place.name}-{time.time_ns()}")
    except OSError as error:
        return "it is on another disk than the project's .git" if error.errno == errno.EXDEV else f"a program uses it, or it cannot be moved ({error.strerror})"
    return ""


def _empty(shared):
    """Delete what was moved aside, also by a run that was cut off."""
    gone = shared / "overlord-gone" if shared else None
    if gone and gone.is_dir() and not gone.is_symlink():
        apart.remove(gone)


def _clear(folder, kept):
    """Delete a folder except for these files. Links are removed, never followed."""
    for one in list(folder.iterdir()) if kept else ():
        if one in kept:
            continue
        if one.is_symlink() or not one.is_dir():
            try:
                one.unlink()
            except OSError:
                pass
        else:
            _clear(one, [file for file in kept if file.is_relative_to(one)])
    if not kept:
        apart.remove(folder)


def _take(root, thing, shared):
    """Remove one thing. Returns why it stays after all, or ""."""
    if thing.kind == "worktree":
        if thing.place.exists() and (why := _worktree(root, thing.needs, thing.place)[1] or _aside(thing.place, shared)):  # it may have changed since the look
            return why
        return "" if _run(root, "git", "worktree", "remove", str(thing.place)) is not None else "git refuses"
    if thing.kind == "branch":
        ref, here = f"refs/heads/{thing.name.removeprefix('origin/')}", not thing.name.startswith("origin/")
        if thing.needs and Path(thing.needs) in _worktrees(root):
            return f"it is open in {_short(root, thing.needs)}"
        if here and (git(root, "rev-parse", "--verify", "--quiet", ref) or "").strip() != thing.commit:
            return "it got new commits"
        if thing.server and _run(root, "git", "push", "--quiet", f"--force-with-lease={ref}:{thing.server}", "origin", f":{ref}") is None:
            return "the server did not take it"
        return "" if not here or _run(root, "git", "branch", "--quiet", "-D", thing.name) is not None else "git refuses"
    if thing.kind == "scratch":
        _clear(thing.place, thing.notes)
        for place in thing.inner:
            if not place.exists():
                git(root, "worktree", "remove", str(place))
        return "" if thing.notes or not thing.place.exists() else "files in use or of another user are left"
    if thing.kind == "build":
        return _aside(thing.place, shared)
    return "" if _run(root, thing.tool, thing.kind, "rm", thing.name) is not None else "a container uses it"


def _log(root, thing, stays=""):
    """Write down what goes, so that a branch can be made again."""
    file = root / LOG
    what = f"{thing.name} · {thing.commit} · {thing.why}" if thing.commit else f"{thing.name}{f' · {amount(thing.size)}' if thing.size else ''}"
    durable.append(file, ("" if file.is_file() else f"{HEAD}\n") + private.clean(f"- {datetime.now():%Y-%m-%d %H:%M} · {WORDS[thing.kind][0]} {what}{f' · stays: {stays}' if stays else ''}\n"))


def _said(gone):
    """One line for the user: what went, and how much space that gave."""
    counts = [(sum(one.kind == kind for one in gone), words) for kind, words in WORDS.items()]
    parts = [f"{count} {words[count > 1]}" for count, words in counts if count]
    size = sum(one.size for one in gone)
    return f"Removed {' and '.join(filter(None, [', '.join(parts[:-1]), parts[-1]]))}{f': {amount(size)}' if size else ''}. The list is in {LOG}." if parts else "Nothing to remove."


def run(root, rm, lines, gh, *, itself=False, busy="", building="", dry=False, approved=False, only=()):
    """Clean up as far as the settings and the user allow it. `itself`: the user lets Overlord merge into dev by itself. `busy`: why builds stay.
    `building`: the module that is being built in this folder. `only`: the names that the user agreed to."""
    shared, config = _shared(root), read(root)
    if home := _home(root):
        return {"next_action": f"This is the worktree of one module. Run it in the project's own folder: {home}"}
    off = {"off": names} if (names := [name for name in ("finished_modules", "builds") if config[name] == "off"]) else {}
    if dry:
        things = look(root, rm, lines, gh, itself=itself, busy=busy)
        return {"status": "Preview", **{key: [one.shown() for one in things if one.mode == mode] for key, mode in (("goes", "auto"), ("asks", "ask"), ("stays", ""))}, **off}
    if building and not approved:
        return {"next_action": f"{building} is being built here. Clean up after its merge, or now with --approved when the user asks for it."}
    with _alone(root):
        _empty(shared)
        things = look(root, rm, lines, gh, itself=itself, busy=busy)
        if unknown := sorted(set(only) - {one.name for one in things}):
            raise ValueError(f"There is no {unknown[0]} to clean up. {COMMAND} --dry-run lists the names.")
        chosen = [one for one in things if one.mode == "auto" and (not only or one.name in only) or one.mode == "ask" and approved and one.name in only]
        used, gone = _used([one.place for one in chosen if one.place]), []
        for one in sorted(chosen, key=lambda one: one.kind != "worktree"):  # a branch is free when its folder is gone
            if one.place and (used is None or one.place in used):
                stays = "a program uses it" if used else "nobody can say here whether a program uses it"
            else:
                if one.commit:
                    _log(root, one)
                if (stays := _take(root, one, shared)) and one.commit:
                    _log(root, one, stays)
            if stays:
                one.mode, one.why, one.stuck = "", stays, True
            else:
                gone.append(one)
                if not one.commit:
                    _log(root, one)
        _empty(shared)
        before, now = _noted(root), datetime.now().replace(microsecond=0)
        asked = {name: at for name, at in (before.get("asked") or {}).items() if now - datetime.fromisoformat(at) < timedelta(days=config["unused_days"])}
        rest = [one for one in things if one not in gone]
        asks, said = [one for one in rest if one.mode == "ask" and (approved or one.name not in asked)], _said(gone)
        durable.write(_notebook(root).with_suffix(".json"), json.dumps({
            "at": now.isoformat(), "said": said if gone else before.get("said") or "", "kept": {one.name: one.why for one in rest if one.stuck},
            "asked": {**asked, **{one.name: now.isoformat() for one in asks}}, "builds": [one.shown() for one in rest if one.mode and one.kind in ("build", "image", "volume")]}))
    names = " ".join(f"--file {shlex.quote(one.name)}" for one in asks)
    return {"cleaned": said, **({"removed": [one.shown() for one in gone]} if gone else {}), **({"stays": stuck} if (stuck := [one.shown() for one in rest if one.stuck]) else {}), **off,
            **({"asks": [one.shown() for one in asks], "next_action": f"Ask the user which of `asks` may go, whatever is on auto, and run it with those names: {COMMAND} --approved {names}. "
                "Without an answer they stay, and you go on."} if asks else {})}


def brief(root, rm, lines):
    """What could be cleaned, without a look into any folder: [{kind, name}], with `size` and why it stayed from the last run."""
    try:
        config = read(root)
    except ValueError as error:
        return {"error": str(error), "things": []}
    noted, things = _noted(root), []
    if config["finished_modules"] != "off":
        if lines:
            now, main, dev, *_ = lines
            into = next((ref for one in (dev, main) for ref in (f"refs/remotes/origin/{one}", f"refs/heads/{one}") if git(root, "rev-parse", "--verify", "--quiet", ref) is not None), "HEAD")
            merged = set((git(root, "for-each-ref", "--format=%(refname:short)", f"--merged={into}", "refs/heads") or "").split()) - {now, main, dev}
            for name, _, place, module, made in _own_branches(root, rm):
                if name in merged and made and not _unfinished(rm, module):
                    things += [{"kind": "worktree", "name": _short(root, place)}] * bool(place) + [{"kind": "branch", "name": name}]
        things += [{"kind": "scratch", "name": str(one)} for one in _scratches(root) if not _unfinished(rm, rm.items.get(one.name.upper()))]
    kept = noted.get("kept") or {}
    things = [{**one, **({"stays": kept[one["name"]]} if one["name"] in kept else {})} for one in things]
    if config["builds"] != "off":
        things += [{key: one[key] for key in ("kind", "name", "size") if key in one} for one in noted.get("builds") or []]
    return {"finished_modules": config["finished_modules"], "builds": config["builds"], "things": things, **({"last": {"at": noted["at"], "said": noted.get("said", "")}} if "at" in noted else {})}


def due(root, rm, lines):
    """What an agent hears between two modules, or "". What stayed at the last run, or was asked about, comes up again after a day."""
    if _home(root):
        return ""
    found, noted = brief(root, rm, lines)["things"], _noted(root)
    if "at" in noted and datetime.now() - datetime.fromisoformat(noted["at"]) < timedelta(days=1):
        found = [one for one in found if "stays" not in one and one["name"] not in noted.get("asked", {})]
    names = [one["name"] for one in found if one["kind"] in ("branch", "worktree", "scratch")]
    return f"Finished modules left {names[0]}{f' and {len(names) - 1} more' if names[1:] else ''}. Run {COMMAND}." if names else ""
