"""Removes what finished modules leave behind, where it is sure that nothing is lost: merged branches, their worktrees, their containers and old scratch folders.
Builds that nobody used for a while go when the user says so.

Git removes branches and worktrees itself, without force, so that it refuses what this file overlooks. Each thing is looked at right before
it goes, and one that cannot be judged stays. What goes is written into cleaned.md first, a branch with its last commit.
"""
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta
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
DEFAULTS = {"finished_modules": "auto", "server_branches": "ask", "builds": "ask", "unused_days": 14}
ALLOWED = {"finished_modules": ("auto", "ask", "off"), "server_branches": ("auto", "ask", "off"), "builds": ("ask", "off")}
SERVER, COMMAND = "server_branches", "python3 overlord/tooling/work.py cleanup"
HEAD = ("# Cleaned up\n\nWhat Overlord removed, newest last. `git branch <name> <commit>` brings a branch back. When its pull request was squashed and git no longer has the commit, "
        "`git fetch origin pull/<number>/head` gets it first.\n\n")
# Folders that a project makes again, and the files beside them of which one says how. Tools make the last ones by themselves.
PYTHON = ("pyproject.toml", "setup.py", "requirements*.txt")
BUILDS = {"target": ("Cargo.toml", "pom.xml"), "dist": ("package.json", *PYTHON), "build": ("package.json", "CMakeLists.txt", "build.gradle*", *PYTHON), ".next": ("package.json",),
          "node_modules": ("package.json",), ".venv": PYTHON, "venv": PYTHON, "__pycache__": (), ".pytest_cache": (), ".mypy_cache": (), ".ruff_cache": ()}
AGAIN = re.compile(r"(?:.*/)?(?:[^/]+\.(?:pyc|tsbuildinfo)|\.coverage|\.DS_Store)")
PERSONAL = re.compile(r"\.env(?!\.(?:example|sample|template)$)(?:\..+)?|(?!cache\.db$).+\.(?:db3?|sqlite3?|duckdb|mdb)", re.I)  # the cache.db is mypy's
NOTES, TOOLS = (".md", ".txt", ".rst", ".org", ".adoc"), {"node_modules", ".venv", ".pytest_cache"}  # nobody's own notes are in the last ones
SMALL, DAY = 10_000_000, 86400  # bytes: a smaller build is not worth a question; seconds

COMPOSE = "com.docker.compose.project.working_dir"  # Compose writes on a container where its file lies
NAMELESS = re.compile("[0-9a-f]{64}")  # a volume that nobody named goes with its container
ELSE = "another project"
LOST = "it may hold work that is nowhere else"

MAY = {"container": "it was started for a module that is finished", "pod": "it was started for a module that is finished", "branch": "it is merged into dev, and its module is finished", "worktree": "its branch is merged, and nothing in it is only there", "server branch": "it is merged, and went here already",
       "scratch folder": "its module is finished, and it holds no notes, repository or link", "build": "the project makes it again, and nobody used it lately"}


@dataclass
class Thing:
    kind: str  # one of MAY
    name: str
    why: str  # it stays, or ""
    size: int = 0
    place: Path | None = None
    mode: str = "ask"  # or auto
    early: bool = False  # nobody expects it to go yet: only a dry run lists it
    commit: str = ""
    squashed: bool = False
    away: tuple = ()  # the commands that remove a container
    holds: str = ""  # what the user has to know before it goes
    state: str = ""  # and all that was in it then, as one number

    def shown(self):
        return {"kind": self.kind, "name": self.name, "why": self.why or self.holds or MAY[self.kind], **({"size": amount(self.size)} if self.size else {})}


def amount(size):
    """A number of bytes in words: 4.4 GB."""
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB" if size >= 1e6 else "under 1 MB"


def read(root):
    """The settings of a project. What the file does not say has its default."""
    file = Path(root) / FILE
    try:
        found = {**DEFAULTS, **(json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {})}
    except (TypeError, ValueError) as error:
        raise ValueError(f"{FILE} is no valid JSON object, such as {json.dumps(DEFAULTS)}: {error}.") from None
    for name, value in found.items():
        if value not in ALLOWED.get(name, ()) and not (name == "unused_days" and type(value) is int and value > 0):
            raise ValueError(f"{name} in {FILE} is {json.dumps(value)}, not {' or '.join({**ALLOWED, 'unused_days': ['a number from 1']}.get(name, ['one of its settings']))}.")
    return found


def _run(root, *command, said=b"", seconds=60):
    """(what a command prints, or None when it fails, and why). It never asks for a password."""
    try:
        done = subprocess.run(command, cwd=root, input=said, capture_output=True, timeout=seconds, env={**os.environ, "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, "it takes too long" if isinstance(error, subprocess.TimeoutExpired) else str(error)
    words = done.stderr.decode("utf-8", errors="replace").strip()
    return None if done.returncode else done.stdout.decode("utf-8", errors="replace"), private.clean((re.search(r"^(?:fatal|error): (.+)", words, re.M) or [words, words])[1])


def _ask(root, *args, **more):
    """What git answers. OSError when it does not."""
    found, why = _run(root, "git", *args, **more)
    if found is None:
        raise OSError(f"git says: {why}")
    return found


def _judge(look, *args):
    """What a look says. What cannot be judged stays, and does not keep the rest."""
    try:
        return look(*args)
    except Exception as error:  # noqa: BLE001: whatever goes wrong, nothing may go because of it
        return f"it cannot be judged: {private.clean(str(error))}", 0


# Where things are.

def _shared(root):
    """The folder that all worktrees of the project share, git's own, or None without git."""
    found = git(root, "rev-parse", "--git-common-dir")
    return (Path(root) / found.strip()).resolve() if found else None


def _name(root):
    """A name that no other project on this computer has, also not one in the same repository. Its worktrees have the same."""
    place = (_shared(root) or Path(root).resolve()) / (git(root, "rev-parse", "--show-prefix") or "").strip()
    words = re.sub(r"[^a-z0-9]+", "-", (place.parent if place.name == ".git" else place).name.lower())[:16].strip("-")
    return f"{words or 'project'}-{hashlib.sha256(os.fsencode(place)).hexdigest()[:8]}"


def _noted(root):
    """What the last run left in git's folder: it belongs to this computer."""
    try:
        return dict(json.loads((_shared(root) / "overlord-cleanup.json").read_text(encoding="utf-8")))
    except (OSError, TypeError, ValueError):
        return {}


def _home(root):
    """The project's own folder, when this one is the worktree of a module, or ""."""
    places = (git(root, "rev-parse", "--git-dir", "--git-common-dir") or "").splitlines()
    listed = git(root, "worktree", "list", "--porcelain") if len({(root / place).resolve() for place in places}) > 1 else ""
    return listed.splitlines()[0][9:] if listed else ""


@contextmanager
def _alone(root):
    """Only one session cleans a project at a time."""
    with (_shared(root) / "overlord-cleanup.lock").open("a+b") as handle:
        if not apart.try_lock(handle):
            raise BlockingIOError("Another session is cleaning up this project. Go on; nothing is left for you to do.")
        yield


def _above():
    """The folders in which the scratch folders of projects can lie. The first is on the disk, and the same in every session whatever its TMPDIR says;
    the last is the temporary folder of this session, which another one may not know."""
    now = Path(tempfile.gettempdir())
    return list(dict.fromkeys([Path(os.environ.get("OVERLORD_SCRATCH") or apart.DISK or now), *([Path("/tmp/opencode"), Path("/tmp")] if apart.DISK else []), now / "opencode", now]))


def scratch(root, module):
    """The folder for what is made to try something while a module is built. It goes later. "" where none can be made.
    A module has one: that which is there already, whoever made it, and else the first that can be made."""
    name, above, own = Path(f"overlord-scratch-{_name(root)}") / module.lower(), _above(), Path(tempfile.gettempdir()) / "opencode"
    there = [place for place in above if apart.mine((place / name).parent) and apart.mine(place / name)]
    new = [*[own] * bool(os.environ.get("OPENCODE") and own.is_dir()), above[0], above[-1]]  # OpenCode opens only this one outside of the project without a question
    for folder in (place / name for place in [*there, *new]):
        if str(folder.parents[1]) == apart.DISK:
            apart.make(folder.parents[1])
        if apart.make(folder.parent) and apart.make(folder):
            return str(folder)
    return ""


def _scratches(root):
    """The scratch folders of the project's modules, also what sessions before v0.26.0 made in a temporary folder of their own."""
    name, above = f"overlord-scratch-{_name(root)}", _above()
    places = {*(place / name for place in above), above[0] / "opencode" / name, *above[0].glob(f"*/{name}"), *above[0].glob(f"*/opencode/{name}")}
    return sorted(one for place in places if apart.mine(place) for one in place.iterdir() if re.fullmatch(r"m\d+", one.name) and apart.mine(one))


def _local(root, *which):
    """[(name, last commit, the folder where it is open)] of the branches on this computer."""
    return [line.split("\0") for line in (git(root, "for-each-ref", "--format=%(refname:short)%00%(objectname)%00%(worktreepath)", *which, "refs/heads") or "").splitlines()]


def _short(root, place):
    return f"../{Path(place).name}" if Path(place).parent == root.parent else str(place)


# What a module started.

def engines():
    """Podman and Docker, as far as they are on this computer."""
    return [name for name in ("podman", "docker") if shutil.which(name)]


def labels(root, module):
    """What a container or a pod gets that is started for a module, so that it goes with it. "" where there are none."""
    return f"--label overlord.project={_name(root)} --label overlord.module={module}" if engines() else ""


def _listed(root, *kind):
    """Each container, or pod, of an engine as it describes it. Nothing where it does not run; one that goes meanwhile is left out."""
    ids = (_run(root, *kind, "ps", *["-a"] * (len(kind) == 1), "-q", "--no-trunc")[0] or "").split()
    look = [*kind, "inspect", *["--type", "container"] * (len(kind) == 1)]
    whole = _run(root, *look, *ids)[0] if ids and len(kind) == 1 else None  # not every podman describes several pods at once
    for text in [whole] if whole else [_run(root, *look, one)[0] for one in ids]:
        found = json.loads(text or "[]")
        yield from found if isinstance(found, list) else [found]


def _connected(pid):
    """Whether somebody is connected to a program, over its network or through a socket file. None when nobody can say."""
    try:
        said = {name: [line.split() for line in Path(f"/proc/{pid}/net/{name}").read_text(encoding="utf-8", errors="replace").splitlines()[1:]]
                for name in ("tcp", "tcp6", "unix") if name == "tcp" or Path(f"/proc/{pid}/net/{name}").exists()}
    except OSError:
        return None
    return any(line[3:4] == ["01"] for name in ("tcp", "tcp6") for line in said.get(name, [])) or any(line[5:6] == ["03"] and len(line) > 7 for line in said.get("unix", []))


def _started(root, rm, one):
    """The module from whose folder or scratch folder a container was started, or "". Compose writes that down, and what looks after a container of podman still works there."""
    at = ((one.get("Config") or {}).get("Labels") or {}).get(COMPOSE) or sys.platform == "linux" and _quiet(os.readlink, f"/proc/{one['State'].get('ConmonPid') or '-'}/cwd").removesuffix(" (deleted)")
    for folder in (Path(at), *Path(at).parents) if at else ():
        if folder.parent.name == f"overlord-scratch-{_name(root)}":
            return folder.name.upper()
        if folder.parent == root.parent and folder.name.startswith(f"{root.name}-") and (module := _whose(rm, folder.name[len(root.name) + 1:])):
            return module.id
    return ""


def _in_use(some, labelled):
    """Why these containers of one module stay, or "". Without its label only those go that nobody can miss."""
    if any(one.get("ExecIDs") for one in some):
        return "a command that somebody started runs in it"
    if labelled:
        return ""
    named = [one["Name"] for box in some for one in box.get("Mounts") or [] if one.get("Type") == "volume" and not NAMELESS.fullmatch(one.get("Name", ""))]
    talks = [_connected(box["State"].get("Pid")) for box in some if box["State"].get("Running")]
    why = f"keeps the volume {named[0]}" if named else "somebody is connected to it" if True in talks else "nobody can say here whether somebody is connected to it" if None in talks else ""
    return why and f"it has no label of its module, and {why}"


def _containers(root, rm):
    """[(container or pod, its name, its module, why it stays or "", the commands that remove it)] of all that was started for a module of this project.
    A pod goes as a whole, and only when all that is in it belongs to the same module."""
    project, seen, found = _name(root), set(), []

    def says(labels):
        """The module on the labels, ELSE when they name another project, or "" without any."""
        labels = {name: value for name, value in (labels or {}).items() if name in ("overlord.project", "overlord.module")}
        return (labels.get("overlord.module", "") if labels.get("overlord.project") == project else ELSE) if labels else ""
    for engine in engines():
        pods, units = {one["Id"]: one for one in _listed(root, engine, "pod")} if engine == "podman" else {}, {}
        for one in _listed(root, engine):
            if one["Id"] not in seen:  # `docker` can be another name of podman
                seen.add(one["Id"])
                if not one.get("Pod") or one["Pod"] in pods:  # else nobody can say what is beside it
                    units.setdefault(one.get("Pod") or one["Id"], []).append(one)
        for name, some in units.items():
            pod = pods.get(name)
            whole, label = (pod or some[0])["Name"].lstrip("/"), says((pod or some[0]["Config"]).get("Labels"))
            whose = {whole: label} if label else {}
            for one in some:  # the first container of a pod stands for the pod itself
                whose.setdefault(whole if one.get("IsInfra") else one["Name"].lstrip("/"), says(one["Config"].get("Labels")) or _started(root, rm, one))
            if not (ours := sorted(set(whose.values()) - {"", ELSE})):
                continue
            module = next((one for one in ours if _unfinished(rm, rm.items.get(one))), whose[whole] if whose.get(whole) in ours else ours[0])
            other = next((box for box, owner in whose.items() if owner != module), "")
            why = ("something in it cannot be looked at" if pod and {one["Id"] for one in pod.get("Containers") or []} - {one["Id"] for one in some} else
                   _in_use(some, bool(label)) if not other else f"{other} belongs to {whose[other]}" if whose[other] else f"nobody knows whose {other} is")
            found.append(("pod" if pod else "container", whole, module, why, (*((engine, "rm", "--force", "--volumes", one["Id"]) for one in some if not one.get("IsInfra")),
                                                                               *[(engine, "pod", "rm", "--force", name)] * bool(pod))))
    return found


def _joined(root, engine, pod):
    """Whether something is in a pod whose own containers are gone, or nobody can say."""
    try:
        said = json.loads(_run(root, engine, "pod", "inspect", pod)[0] or "")
        said = said[0] if isinstance(said, list) else said
        return any(one["Id"] != said.get("InfraContainerID") for one in said.get("Containers") or [])
    except (ValueError, LookupError, TypeError, AttributeError):
        return True


def _still(root, module, lines, gh, merged):
    """A branch on which somebody may still work for this module, such as its repair, or ""."""
    return next((name for name, commit, place in _local(root) if re.match(rf"{module}(?!\d)", name, re.I)
                 and (_judge(_branch, root, name, commit, lines, gh, merged)[0] or os.path.isdir(place) and _run(place, "git", "status", "--porcelain")[0] != "")), "")


# What a folder holds.

def _inside(place, home):
    return Path(os.path.realpath(place)).is_relative_to(os.path.realpath(home))


def _look(folder, home=None, repositories=None, known=(), unread=()):
    """(why a folder stays or "", its bytes, when something in it was last read or changed, its notes). No link may lead out of `home`;
    without `home` it may hold none at all. OSError when something in it cannot be read. `repositories`: a list that gets those in it, which then
    are no reason to stay. `known`: files that a commit has, so that nothing of them can be lost. `unread`: folders in which only a change counts as use,
    since Overlord itself read files there."""
    if mounted := next((point for point, _ in apart.mounts() if point.startswith(f"{os.path.realpath(folder)}/")), ""):
        raise OSError(f"{mounted} is mounted in it")
    why, size, used, notes, todo = "", 0, 0, [], [folder]
    while todo:
        with os.scandir(todo.pop()) as entries:
            for one in entries:
                place, found, leads = Path(one.path), one.stat(follow_symlinks=False), apart.link(one.path)
                if one.is_dir(follow_symlinks=False) and not leads:
                    todo.append(place)
                else:
                    size += found.st_size // max(1, found.st_nlink)  # what has other names too gives no space
                    used = max(used, 0 if any(one in place.parents for one in unread) else found.st_atime)
                used = max(used, found.st_mtime, found.st_ctime)
                if place in known:
                    continue
                python = re.fullmatch(r"python[\d.]*", one.name) and (place.parents[1] / "pyvenv.cfg").is_file()  # the only link out of a virtual environment
                repository = one.name.lower() == ".git" or one.name == "objects" and (place.parent / "HEAD").exists()
                if repository and repositories is not None:
                    repositories += [place.parent] * (".git" not in place.parent.relative_to(folder).parts)
                elif repository:
                    why = why or f"it holds a git repository: {place.relative_to(folder).as_posix()}"
                elif leads and not (home and (python or _inside(place, home))):
                    why = why or f"it holds a link: {place.relative_to(folder).as_posix()}"
                elif PERSONAL.fullmatch(one.name):
                    why = why or f"it holds {place.relative_to(folder).as_posix()}"
                elif os.name != "nt" and found.st_uid != os.getuid():
                    why = why or f"it holds files of another user: {place.relative_to(folder).as_posix()}"
                if one.name.lower().endswith(NOTES) and not TOOLS.intersection(place.relative_to(folder).parts):
                    notes.append(place)
    return why, size, used, notes


def _made_again(folder, name):
    """Whether git's name for an ignored folder is one that the project makes again."""
    beside = BUILDS.get(Path(name).name) if name.endswith("/") else None
    return beside is not None and (not beside or any(True for one in beside for _ in (folder / name).parent.glob(one)))


def _leads_into(root, place):
    """A link in the project that leads into this folder, or ""."""
    for at, folders, files in os.walk(root):
        for name in folders + files:
            if apart.link(os.path.join(at, name)) and _inside(os.path.join(at, name), place):
                return Path(at, name).relative_to(root).as_posix()
        folders[:] = [name for name in folders if name != ".git" and name not in BUILDS]
    return ""


def _quiet(read, *args):
    """What this reads, or "" when it is gone or not this user's."""
    try:
        return read(*args)
    except OSError:
        return ""


def _used(root, folder):
    """Why a running program may need this folder, or "": it works in it, has something of it open or loaded, or names it, or a container has
    it. Windows itself refuses to remove what is in use."""
    if os.name == "nt":
        return ""
    if sys.platform != "linux" and (listed := _run("/", "lsof", "-nPw", "-Fn")[0]) is None:
        return "nobody can say here whether a program uses it"
    text = [] if sys.platform == "linux" else [listed]
    tail = lambda place: f"/{place.parent.name}/{place.name}/"  # noqa: E731: the rest of the path can have another name in there
    words = lambda file: _quiet(lambda: file.read_text(encoding="utf-8", errors="replace"))  # noqa: E731
    sources = lambda one: {line.split()[3].replace("\\040", " ") + "/" for line in words(one / "mountinfo").splitlines()}  # noqa: E731
    for one in Path("/proc").glob("[0-9]*"):
        if any(tail(folder) in source or folder.is_relative_to(root) and source.endswith(tail(root)) for source in sources(one) - sources(Path("/proc/self"))):
            return "a container uses it"
        at, said = _quiet(os.readlink, one / "cwd"), words(one / "cmdline").split("\0")
        text += [at, _quiet(os.readlink, one / "exe"), words(one / "maps"), *(_quiet(os.readlink, one / "fd" / name) for name in _quiet(os.listdir, one / "fd"))]
        if at and "work.py cleanup" not in " ".join(said):  # that names what it cleans
            text += [*said, *(os.path.normpath(os.path.join(at, word)) for word in said if word)]
    return "a program uses it" if any(re.search(rf"{re.escape(name)}(?![\w.+-])", "\n".join(text)) for name in {str(folder), os.path.realpath(folder)}) else ""


# Whether it may go: (why it stays or "", something more about it).

def _unfinished(rm, module):
    if module is None:
        return "the roadmap has no such module"
    if "signoff" not in module.fields or any(not one.done for one in rm.descendants(module.id)):
        return f"{module.id} is not finished"
    return f"the tidying up after {module.id} is still due" if roadmap.tidying(module) else ""


def _whose(rm, name):
    """The module of a branch, when Overlord gives such a name, or None."""
    number = re.match(r"m(\d+)-", name)
    module = rm.items.get(f"M{number[1]}") if number else None
    return module if module and re.fullmatch(rf"(?:{re.escape(roadmap.branch_name(module))}|m{number[1]}-(?:fix|tidy))(?:-\d+)?", name) else None


def _folder(root, rm, name):
    """The worktree of this branch's module, when the branch is the module's own and another one is open there, or ""."""
    module = None if re.match(r"m\d+-(?:fix|tidy)\b", name) else _whose(rm, name)
    for entry in (git(root, "worktree", "list", "--porcelain") or "").strip().split("\n\n")[1:] if module else ():
        place, now = entry.splitlines()[0][9:], re.search(r"(?m)^branch refs/heads/(.+)$", entry)
        if (not now or now[1] != name) and Path(place).is_dir() and module in (now and _whose(rm, now[1]), _whose(rm, Path(place).name.removeprefix(f"{root.name}-"))):
            return place
    return ""


def _contains(root, ref, commit):
    return git(root, "merge-base", "--is-ancestor", commit, ref) is not None


def _begun(root, dev, commit):
    """Whether a branch that ends in this commit has none of its own: dev itself went through it."""
    line = git(root, "rev-list", "--first-parent", "--ignore-missing", f"refs/heads/{dev}", f"refs/remotes/origin/{dev}")
    return not line or commit in line.split()


def _pull(root, gh, name):
    """Why an open pull request may need this branch, or ""."""
    url = _ask(root, "remote", "get-url", "origin").strip()
    if url.startswith("file://") or (root / url).exists():
        return ""
    if "github.com" not in url:
        return "only GitHub can be asked whether a pull request is open"
    found = [gh(root, "pr", "list", "--state", "open", side, name, "--json", "number") for side in ("--head", "--base")]
    if None in found:
        return "nobody knows whether a pull request is open: gh is missing or not logged in"
    return next((f"pull request {pull['number']} is open" for some in found for pull in json.loads(some)), "")


def _copy(root, name):
    return git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}") is not None


def _branch(root, name, commit, lines, gh, merged):
    """The second value: whether GitHub squashed it."""
    now, _, dev, *_ = lines
    squashed = not _contains(root, f"refs/heads/{dev}", commit)
    if name == now:
        return "it is the branch in use", False
    if squashed and not merged(name, commit):
        return f"its commits are not in {dev}, and no pull request is known that squashed them", False
    if _begun(root, dev, commit):
        return "it has no commit of its own, or was merged without a merge commit", False
    return _pull(root, gh, name) if _copy(root, name) else "", squashed


def _served(root, name, commit, dev, gh, merged):
    if not _contains(root, f"refs/remotes/origin/{dev}", commit) and not merged(name, commit):
        return f"its commits are not in {dev} on the server", 0
    return _pull(root, gh, name), 0


def _worktree(root, rm, name, place):
    """The second value: the bytes of the builds in it."""
    if place.parent != root.parent or not place.name.startswith(f"{root.name}-") or _whose(rm, place.name[len(root.name) + 1:]) is not _whose(rm, name):
        return "Overlord did not make this folder", 0
    if not place.is_dir() or place.is_symlink() or _shared(place) != _shared(root):
        return "git's worktree is not there any more", 0
    if (Path(_ask(place, "rev-parse", "--absolute-git-dir").strip()) / "locked").exists():
        return "it is locked", 0
    if hidden := [line[2:] for line in _ask(place, "ls-files", "-v").splitlines() if line[0] != "H"]:
        return f"git does not say whether {hidden[0]} changed (update-index)", 0
    if inner := next((at for at, folders, files in os.walk(place) if ".git" in folders + files and Path(at) != place), ""):  # git does not list one without other files
        return f"it holds a git repository: {Path(inner).relative_to(place).as_posix()}", 0
    size = 0
    for entry in _ask(place, "status", "--porcelain", "-z", "--no-renames", "--ignored", "--untracked-files=normal", "--ignore-submodules=none").split("\0"):
        file = entry[3:]
        if entry and not entry.startswith("!!"):
            return f"not committed: {file}", 0
        if not entry or AGAIN.fullmatch(file) or unsaved.MADE.fullmatch(file + "all" * file.endswith("/")):
            continue
        if not _made_again(place, file):
            return f"git ignores {file}, which may be nowhere else", 0
        why, more, *_ = _look(place / file, place)
        if why:
            return f"{file} stays: {why}", 0
        size += more
    if link := _leads_into(root, place):
        return f"{link} leads into it", 0
    return _used(root, place), size


def _known(root, dev):
    """What the commits in dev hold, by the names that git gives to contents."""
    return {line.split(" ")[0] for line in _ask(root, "rev-list", "--objects", f"refs/heads/{dev}").splitlines()}


def _unknown(root, dev, files):
    """Those of these files of which no commit in dev has the content."""
    if not files:
        return []
    ids, known = _ask(root, "hash-object", "--stdin-paths", said=os.fsencode("\n".join(map(str, files)))).split(), _known(root, dev)
    return [file for file, one in zip(files, ids, strict=True) if one not in known]


FAR = re.compile(r"(?!file:)[a-z][a-z0-9+.-]+://|[\w.-]+@[\w.-]+:", re.I)  # the address of a repository on another computer


def _state(place):
    """What git says of a repository: ({its files that the last commit has as they are now}, [its files that it has not]). Nothing is written there.
    OSError when git does not take this folder for one, as when it is broken."""
    names = lambda *args: [name for name in _ask(place, "--no-optional-locks", "-c", "core.fsmonitor=false", *args, "-z").split("\0") if name]  # noqa: E731
    bare = _ask(place, "rev-parse", "--is-bare-repository").strip() == "true"
    if Path(_ask(place, "rev-parse", "--absolute-git-dir" if bare else "--show-toplevel").strip()).resolve() != place.resolve():
        raise OSError("git found another repository further up")
    if bare:
        return set(), []
    listed = [(line[0], line[2:]) for line in names("ls-files", "-v")]  # not H: git was told not to look whether it changed
    changed = {*(line[3:] for line in names("status", "--porcelain", "--no-renames", "--untracked-files=all", "--ignore-submodules=none")), *(name for tag, name in listed if tag != "H")}
    there = [place / name for name in sorted(changed) if os.path.isfile(place / name) or os.path.islink(place / name)]
    return {place / name for _, name in listed if name not in changed}, [file for file in there if not AGAIN.fullmatch(file.relative_to(place).as_posix())]


def _staged(place):
    """{file: the content that git was told to commit next}, where the last commit has another one. The file itself can be gone or say something else."""
    if git(place, "rev-parse", "--verify", "--quiet", "HEAD") is None:
        rows = [line.partition("\t") for line in _ask(place, "ls-files", "--stage", "-z").split("\0") if line]
        return {place / name: about.split()[1] for about, _, name in rows}
    rows = _ask(place, "--no-optional-locks", "diff-index", "--cached", "--raw", "--no-renames", "--no-abbrev", "-z", "HEAD").split("\0")
    return {place / name: about.split()[3] for about, name in zip(rows[::2], rows[1::2]) if about.split()[4] != "D" and about.split()[1] != "160000"}  # a submodule is looked at itself


def _address(url):
    """An address as git writes it down in its logs: without a name, a password and the ending."""
    return re.sub(r"^([a-z][a-z0-9+.-]*://)?[^/@]*@", r"\1", url.strip()).rstrip("/").removesuffix(".git")


def _came_from(store):
    """The addresses from which this repository was cloned and last fetched, as git noted it. They can differ from what a remote names today."""
    read = lambda name: _quiet((store / name).read_text, "utf-8", "replace")  # noqa: E731
    cloned = re.findall(r"\tclone: from (.+)", read("logs/HEAD"))
    return {_address(url) for url in cloned or re.findall(r"(?m)^[0-9a-f]{40,}\t.* of (\S+)$", read("FETCH_HEAD"))}


def _commits(root, *at, store=None):
    """How many commits of a repository neither the project has nor a server gave, also those that only a log of git still names. `at`: how git finds it.
    `store`: the folder with its commits, or None for a worktree, whose commits are in the folder of another one: then only its own HEAD counts."""
    place, *way = at
    head = ["HEAD"] * (git(place, *way, "rev-parse", "--verify", "--quiet", "HEAD") is not None)
    if store is None:
        own = [*_ask(place, *way, "rev-list", *head).split(), *_ask(place, *way, "rev-list", "--walk-reflogs", *head).split()] if head else []
    else:
        came = _came_from(store)
        far = [name for name in _ask(place, *way, "remote").split() if FAR.match(url := _ask(place, *way, "remote", "get-url", name).strip()) and _address(url) in came]
        own = _ask(place, *way, "rev-list", *head, "--glob=refs/*", "--reflog", "--not", *(f"--remotes={name}" for name in far)).split()
    return len({*own} - {*_ask(root, "rev-list", "--glob=refs/*").split()})


def _stores(place):
    """(the folder where git keeps what belongs to this repository, whether it is the worktree of another one)"""
    own, shared = (Path(line) if os.path.isabs(line) else place / line for line in _ask(place, "rev-parse", "--git-dir", "--git-common-dir").splitlines())
    return own.resolve(), own.resolve() != shared.resolve()


def _modules(store):
    """The repositories of submodules that git keeps in this one. They stay there when a submodule is taken out."""
    return [Path(at) for at, folders, files in os.walk(store / "modules") if "HEAD" in files and "objects" in folders]


def _outside(folder, places):
    """A folder elsewhere that works with a repository in this one, or "": it would lose its commits."""
    for place in places:
        if not _stores(place)[1]:
            for line in _ask(place, "worktree", "list", "--porcelain").splitlines():
                if line.startswith("worktree ") and not Path(line[9:]).resolve().is_relative_to(folder.resolve()) and _stores(place)[0].is_relative_to(folder.resolve()):
                    return line[9:]
    return ""


def _holds(root, dev, folder, found, notes):
    """What the user has to know of the repositories in a scratch folder before it goes. `found`: {place of one: what `_state` says}, `notes`: other files to look at."""
    own, said, known = {}, [], _known(root, dev)
    for place, (_, files) in found.items():
        links = {file for file in files if os.path.islink(file)}
        own[place] = links | {*_unknown(root, dev, [file for file in files if file not in links])} | {file for file, one in _staged(place).items() if one not in known}
    rest = [note for note in _unknown(root, dev, notes) if not any(note in files for files in own.values())]
    stores = {place: _stores(place) for place in found}
    counts = {place: _commits(root, place, store=None if other else store) for place, (store, other) in stores.items()}
    for store, _ in stores.values():
        for one in _modules(store):
            if one.resolve() not in {at for at, _ in stores.values()}:
                own[one], counts[one] = set(), _commits(root, folder, f"--git-dir={one}", f"--work-tree={folder}", store=one)
    for place, files in [*own.items(), (folder, rest)]:
        count = counts.get(place, 0) if files is not rest else 0
        names = [file.relative_to(place).as_posix() for file in sorted(files)]
        if parts := [f"{count} commit{'s' * (count > 1)}"] * bool(count) + names[:3] + [f"{len(names) - 3} more files"] * (len(names) > 3):
            where = place.relative_to(folder).as_posix() if place.is_relative_to(folder) else place.name
            said.append(f"{', '.join(parts)}{f' in {where}' if place != folder else ''}")
    if said:
        return f"{LOST}: {'; '.join(said)}"
    many = len(found) > 1
    return (f"it holds {f'{len(found)} git repositories' if many else 'a git repository'}. The project has {'their' if many else 'its'} commits, or they came from a server, "
            "and the other files in it are in a commit too, or git ignores them")


def _all_in(folder, places):
    """One number for all that is in a folder, without a look into the files: another one means that something was made or changed since. A worktree's
    commit and what is staged there lie elsewhere."""
    total = hashlib.sha256()
    for at, folders, files in os.walk(folder, onerror=_raise):
        folders.sort()
        for name in sorted([*files, *folders]):
            found = os.lstat(os.path.join(at, name))
            total.update(os.fsencode(os.path.relpath(os.path.join(at, name), folder)) + f"\0{found.st_mode} {found.st_size} {found.st_mtime_ns}\0".encode())
    for place in places:
        total.update(f"{git(place, 'rev-parse', 'HEAD')}\0{git(place, 'ls-files', '--stage')}".encode("utf-8", "replace"))
    return total.hexdigest()[:16]


def _raise(error):
    raise error


def _scratch(root, rm, dev, folder, left, agreed=False):
    """The second value: its bytes. The third and fourth, when a git repository is in it: what the user has to know before it goes, and its state. `agreed`: the user named this folder."""
    if still := next((name for name in left if re.match(rf"{folder.name}(?!\d)", name, re.I)), ""):
        return f"the branch {still} is still there", 0
    clones, found, quiet = [], {}, (folder,) if agreed else ()
    why, size, used, notes = _look(folder, None, clones, unread=quiet)
    for place in clones:
        try:
            found[place] = _state(place)
        except OSError:
            return f"it holds a git repository: {(place / ('objects' if (place / 'HEAD').exists() else '.git')).relative_to(folder).as_posix()}", size
    if found:
        why, size, used, notes = _look(folder, folder, [], {file for tracked, _ in found.values() for file in tracked}, (*quiet, *found))
    if why or used > time.time() - DAY:
        return why or "something in it was used in the last day", size
    if link := _leads_into(root, folder):
        return f"{link} leads into it", size
    if other := _outside(folder, found):
        return f"{_short(root, other)} is a worktree of a git repository in it", size
    holds = _holds(root, dev, folder, found, notes) if found else ""
    if notes := [] if found else _unknown(root, dev, notes):
        return f"no commit has {', '.join(note.name for note in notes[:3])}", size
    return _used(root, folder), size, holds, _all_in(folder, found) if holds else ""


def _build(root, folder, days, busy):
    """The second value: its bytes."""
    why, size, used, _ = _look(folder, folder)
    return why or busy or (f"used less than {days} days ago" if time.time() - used < days * DAY else "") or _used(root, folder), size


def look(root, rm, lines, config, server, gh, merged, busy, agreed=()):
    """Each thing that could be cleaned, looked at when it is handed out. Whoever takes it writes into `why` when it stays after all.
    `server`: the last commits of the branches that went here, while the server still had them. `agreed`: the names that the user said yes to."""
    dev, mode, left = lines[2], config["finished_modules"], []
    try:
        started = _containers(root, rm) if mode != "off" else []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        started = []  # an engine that says something else than expected
    for kind, name, module, why, away in started:  # first: they hold the folder of their module
        early = _unfinished(rm, rm.items.get(module))
        why = early or ("" if rm.in_dev(module) else f"{module} is not in dev yet") or busy or why
        if not why and (branch := _still(root, module, lines, gh, merged)):
            why = f"the branch {branch} is still there"
        yield Thing(kind, name, why, mode=mode, early=bool(early), away=away)
    for name, commit, place in _local(root) if mode != "off" else ():
        if name in lines[1:3]:
            continue
        module = _whose(rm, name)
        early = _unfinished(rm, module) if module else "nothing shows that Overlord made it"
        why, squashed = (early, False) if early else _judge(_branch, root, name, commit, lines, gh, merged)
        if not why and (other := _folder(root, rm, name)):
            why = f"{_short(root, other)}, the folder of {module.id}, is still there"
        elif not why and place:
            folder = Thing("worktree", _short(root, place), *_judge(_worktree, root, rm, name, Path(place)), Path(place), mode)
            yield folder
            why = f"it is open in {folder.name}" if folder.why else ""
        branch = Thing("branch", name, why, 0, None, mode, bool(early), commit, bool(squashed))
        yield branch
        left += [name] * bool(branch.why)
    for folder in _scratches(root) if mode != "off" else ():
        early = _unfinished(rm, rm.items.get(folder.name.upper()))
        why, size, *holds = (early, 0) if early else _judge(_scratch, root, rm, dev, folder, left, str(folder) in agreed)
        yield Thing("scratch folder", str(folder), why, size, folder, "ask" if any(holds) else mode, bool(early), holds=holds[0] if holds else "", state="".join(holds[1:]))
    if server and config["server_branches"] != "off":
        listed, here = _run(root, "git", "ls-remote", "--heads", "origin")[0], {name for name, *_ in _local(root)}
        heads = {name: commit for commit, name in re.findall(r"^(\w+)\trefs/heads/(.+)$", listed or "", re.M)}
        for name, commit in list(server.items()):
            if listed is not None and (heads.get(name) != commit or name in here):
                del server[name]  # it went, or somebody goes on with it
                continue
            why = "the server does not answer" if listed is None else _judge(_served, root, name, commit, dev, gh, merged)[0]
            yield Thing("server branch", f"origin/{name}", why, 0, None, config["server_branches"], commit=commit)
    for name in (git(root, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z") or "").split("\0") if config["builds"] != "off" else ():
        if _made_again(root, name) and name.split("/")[0] not in WORKFLOW_ROOTS and not apart.link(root / name):
            why, size = _judge(_build, root, root / name, config["unused_days"], busy)
            if size >= SMALL:
                yield Thing("build", name.rstrip("/"), why, size, root / name, early=True)


# Remove it.

def _take(root, one):
    """Remove one thing. The first value: why it stays after all, or ""."""
    for command in one.away:
        if command[1] == "pod" and _joined(root, command[0], command[-1]):
            return "something came into it while it was removed", 0
        found, why = _run(root, *command, seconds=900)
        if found is None:
            return f"{command[0]} refuses: {why}", 0
    if one.away:
        return "", 0
    ref = f"refs/heads/{one.name.removeprefix('origin/')}"
    if one.place and one.kind != "worktree":
        for entry in (git(root, "worktree", "list", "--porcelain") or "").split("\n") if one.holds else ():
            if entry.startswith("worktree ") and one.place.resolve() in Path(entry[9:]).resolve().parents:  # or git would take its branch for one in use
                found, why = _run(root, "git", "worktree", "remove", "--force", entry[9:], seconds=900)
                if found is None:
                    return f"git refuses: {why}", 0
        apart.remove(one.place)
        return "files that are in use or belong to somebody else are left" if one.place.exists() else "", 0
    if one.kind == "branch" and _ask(root, "rev-parse", ref).strip() != one.commit:
        return "it got new commits", 0
    found, why = _run(root, "git", *{
        "worktree": ("-c", "status.showUntrackedFiles=normal", "worktree", "remove", str(one.place)),
        "branch": ("branch", "-D" if one.squashed else "-d", one.name),  # both refuse while a folder uses it, also in the middle of a rebase
        "server branch": ("push", "--quiet", f"--force-with-lease={ref}:{one.commit}", "origin", f":{ref}")}[one.kind], seconds=900)
    return "" if found is not None else f"git refuses: {why}", 0


def _log(root, one, stays=""):
    """Write down what goes, so that a branch can be made again."""
    what = " · ".join(filter(None, (f"{datetime.now():%Y-%m-%d %H:%M}", f"{one.kind} {one.name}", one.commit, one.size and amount(one.size), stays)))
    durable.append(root / LOG, ("" if (root / LOG).is_file() else HEAD) + private.clean(f"- {what}\n"))


def _said(gone):
    """One line for the user: what went, and how much space that gave."""
    counts, size = {kind: sum(one.kind == kind for one in gone) for kind in (one.kind for one in gone)}, sum(one.size for one in gone)
    parts = [f"{count} {kind}{'' if count == 1 else 'es' if kind.endswith('branch') else 's'}" for kind, count in counts.items()]
    return f"Removed {' and '.join(filter(None, [', '.join(parts[:-1]), parts[-1]]))}{f': {amount(size)}' if size else ''}. The list is in {LOG}." if parts else "Nothing to remove."


def run(root, rm, lines, gh, merged, *, busy="", building="", dry=False, approved=False, only=()):
    """Clean up as far as the settings and the user allow it. `merged`: whether GitHub merged a branch with this last commit into dev. `busy`: why
    builds stay. `building`: the module that is being built in this folder. `only`: the names that the user agreed to."""
    config = read(root)
    if not lines:
        return {"next_action": "Without git and a dev branch nobody can say what is safe. Nothing is cleaned up."}
    if home := _home(root):
        return {"next_action": f"This is the worktree of one module. Run it in the project's own folder: {home}"}
    if building and not (dry or approved):
        return {"next_action": f"{building} is being built here. Clean up after its merge, or now with --approved when the user asks for it."}
    gone, asks, stays, other, now = [], [], [], [], datetime.now().replace(microsecond=0)
    with nullcontext() if dry else _alone(root):
        noted = _noted(root)
        server = dict(noted.get("server") or {})
        for one in look(root, rm, lines, config, server, gh, merged, busy, only if approved else ()):
            agreed = one.name in only if one.mode == "ask" else not only or one.name in only
            goes = not one.why and agreed and (one.mode == "auto" or approved)
            if goes and one.holds and (noted.get("states") or {}).get(one.name) != [one.holds, one.state]:
                goes = other.append(one)  # the yes was to something else than what is there now
            if goes and not dry:
                copy = one.kind == "branch" and _copy(root, one.name)
                _log(root, one)
                one.why = _judge(_take, root, one)[0]
                if one.why:
                    _log(root, one, f"stays: {one.why}")
                elif copy:
                    server[one.name] = one.commit
                elif one.kind == "server branch":
                    del server[one.name.removeprefix("origin/")]
            (stays if one.why else gone if goes else asks).append(one)
        if dry:
            return {"status": "Preview", **{key: [one.shown() for one in some] for key, some in (("goes", gone), ("asks", asks), ("stays", stays))}}
        asked = {name: at for name, at in (noted.get("asked") or {}).items()  # a build comes up again, a scratch folder does not
                 if now - datetime.fromisoformat(at) < timedelta(days=config["unused_days"]) or os.path.isabs(name) and os.path.isdir(name)}
        asked = {name: at for name, at in asked.items() if name not in [one.name for one in other]}  # the next run without a yes asks about them
        new = [one for one in asks if one not in other and (approved or (SERVER if one.kind == "server branch" else one.name) not in asked)]
        once, new = [one for one in new if one.kind == "server branch"], [one for one in new if one.kind != "server branch"]
        durable.write(_shared(root) / "overlord-cleanup.json", json.dumps({
            "at": now.isoformat(), "said": _said(gone) if gone else noted.get("said") or "", "kept": {one.name: one.why for one in stays if not one.early}, "server": server,
            "builds": [{"kind": "build", "name": one.name, "size": amount(one.size)} for one in asks if one.kind == "build"],
            "states": {**{name: state for name, state in (noted.get("states") or {}).items() if name in asked}, **{one.name: [one.holds, one.state] for one in new if one.holds}},
            "asked": {**asked, **{name: now.isoformat() for name in [one.name for one in new] + [SERVER] * bool(once)}}}))
    unknown = sorted(set(only) - {one.name for one in gone + stays + asks})
    names, stuck = " ".join(f"--file {shlex.quote(one.name)}" for one in new), [one.shown() for one in stays if not one.early or one.name in only]
    return {key: value for key, value in {
        "cleaned": _said(gone), "removed": [one.shown() for one in gone], "stays": stuck, "asks": [one.shown() for one in new],
        "error": unknown and f"There is no {unknown[0]} to clean up. {COMMAND} --dry-run lists the names.",
        "ask_once": once and f"May Overlord from now on also delete merged branches on the server, such as {once[0].name}? Ask the user, whatever is on auto, and write the answer into "
                             f"{SERVER} in {FILE}: \"auto\" for yes, \"off\" for no. Say that it counts for everybody who uses the project when that file is in git, "
                             "and also for a colleague's merged branch that was once checked out here.",
        "next_action": " ".join(filter(None, (new and f"Ask the user which of `asks` may go, whatever is on auto, and run it with those names: {COMMAND} --approved {names}. Without an answer they stay, and you go on."
                              + " Say of each whose `why` begins with “" + LOST + "” what it is and that nobody can bring it back, and advise to keep it." * any(one.holds.startswith(LOST) for one in new),
                                                      other and f"Kept, although they said yes: {', '.join(one.name for one in other)}. Something in it changed since the question, or nobody asked it yet. "
                                                      f"Run {COMMAND} without --approved: it says what is there now. Ask the user about that, and take only their answer to it for a yes."))),
    }.items() if value}


def brief(root, rm, lines):
    """What could be cleaned, without the server and without a look into any folder: [{kind, name}], with why it stayed at the last run."""
    try:
        config = read(root)
    except ValueError as error:
        return {"error": str(error), "things": []}
    noted, things = _noted(root), []
    if lines and config["finished_modules"] != "off":
        for name, commit, place in _local(root, f"--merged=refs/heads/{lines[2]}"):
            if name not in lines[:3] and (module := _whose(rm, name)) and not _unfinished(rm, module) and not _begun(root, lines[2], commit) and not _folder(root, rm, name):
                things += [{"kind": "worktree", "name": _short(root, place)}] * bool(place) + [{"kind": "branch", "name": name}]
        things += [{"kind": "scratch folder", "name": str(one)} for one in _scratches(root) if not _unfinished(rm, rm.items.get(one.name.upper()))]
    kept = noted.get("kept") or {}
    things = [{**one, **({"stays": kept[one["name"]]} if one["name"] in kept else {})} for one in things] + (noted.get("builds") or []) * (config["builds"] != "off")
    return {**{name: config[name] for name in ALLOWED}, "things": things, **({"last": {"at": noted["at"], "said": noted.get("said", "")}} if "at" in noted else {})}


def due(root, rm, lines):
    """What an agent hears between two modules, or "". What stayed at the last run, or was asked about, comes up again after a day."""
    if _home(root):
        return ""
    found, noted = brief(root, rm, lines)["things"], _noted(root)
    found = [one for one in found if not (os.path.isabs(one["name"]) and one["name"] in noted.get("asked", {}))]  # a scratch folder is asked about once
    if "at" in noted and datetime.now() - datetime.fromisoformat(noted["at"]) < timedelta(days=1):
        found = [one for one in found if "stays" not in one and one["name"] not in noted.get("asked", {})]
    names = [one["name"] for one in found if one["kind"] != "build"]
    return f"Finished modules left {names[0]}{f' and {len(names) - 1} more' if names[1:] else ''}. Run {COMMAND}." if names else ""
