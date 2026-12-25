"""Puts this version of Overlord into a folder, or into a project that has an older one, or takes it out again. Keeps everything that belongs to the project.

The new version does the work: run `python <new Overlord>/overlord/tooling/update.py <project>`, or `work.py update` in the
project, which fetches the new version and runs it. An update commits Overlord's own files and nothing else, and nothing at
all where git leaves Overlord out of the project's commits, as it does unless the user wants it in them.
"""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True  # no __pycache__ in the project

import apart
import assignments
import durable
from intake import LOCAL, _lock, _lock_path
import planted
from project_files import CURSOR, IGNORE, git, ignored, left_out
import spec
from unsaved import MADE, by_itself, last_commit, unsaved

SOURCE = "https://github.com/Warg-Works/overlord-ICM.git"
# Everything below these belongs to Overlord. The cursor and the graph hold the project's own state.
OWNED = re.compile(r"overlord/(?:agent\.md|[1-5]_[^/]+/.+|guides/.+|templates/.+|tooling/(?!info\.md$|graph\.md$).+)")
# Entry points: a project has those of the tools it uses. The skills of OpenCode became overlord/guides in v0.9.
ENTRIES = (".claude/agents/overlord.md", ".agents/skills/overlord/", ".opencode/opencode.jsonc", ".opencode/plugins/", ".opencode/skills/")
# Settings and records: added when they are missing, and never changed.
PROJECT = re.compile(r"overlord/(?:_config|docs)/.+|overlord/tooling/(?:info|graph)\.md")
PRINCIPLES, EXCEPTIONS = "overlord/_config/principles.md", "## Project exceptions"
TOOLS = {"claude-code": (".claude/agents/overlord.md",), "codex": (".agents/skills/overlord/",),
         "opencode": (".opencode/opencode.jsonc", ".opencode/plugins/")}
# Every file that any release of Overlord had, as “<blob ID> <path>”. Each release ships it, made with --shipped.
SHIPPED = "overlord/tooling/shipped.txt"
PLACES = ("overlord", *ENTRIES)
ATTRIBUTES = ".gitattributes"
OUT = ("overlord/", ".claude/agents/overlord.md", ".agents/skills/overlord/", ".opencode/opencode.jsonc", ".opencode/plugins/overlord-*")
# The files of git that name these places: the comment above the lines, and how a line is made of a place.
MARKS = {
    ATTRIBUTES: (b"# Overlord helps to build this project and is no part of it: it stays out of git archive and the source downloads of a release.",
                 lambda place: f"/{place.rstrip('/')} export-ignore".encode()),
    IGNORE: (b"# Overlord helps to build this project and stays out of its commits. To have it in them: python3 overlord/tooling/work.py in_git --on",
             lambda place: f"/{place}".encode()),
}
NO_COPY = "Git leaves Overlord out of this project's commits, so it cannot bring this back."
OLD_WORKFLOW = ".github/workflows/overlord-pipeline.yml"  # that Overlord wrote before v0.14
CHECK, OLD_CHECK = (f"overlord/3_development_loop/6_validate_module/{name}/skills.md" for name in ("quality", "hunt"))  # its name before v0.25
BROWSER = ("overlord/docs/map/index.html", "overlord/docs/status.html")
# The roadmap explains its own lines in a comment. It is the project's record, so an update changes only that comment.
BOARD, EXPLAINED = "overlord/docs/roadmap.md", re.compile(r"<!--\r?\nWork has names:.*?-->", re.S)


def version(root, commit=""):
    """(0, 6, 0) from the greeting in agent.md, as it is now or in a commit."""
    text = (git(root, "show", f"{commit}:./overlord/agent.md") or "") if commit else (root / "overlord/agent.md").read_text(encoding="utf-8")
    found = re.search(r"Overlord v(\d+)\.(\d+)\.(\d+)", text)
    return tuple(map(int, found.groups())) if found else (0,)


def _name(number):
    return "v" + ".".join(map(str, number))


def _listed(root, *places):
    """Files on disk below these places, without caches."""
    found = []
    for place in places:
        start = root / place
        files = [start] if start.is_file() else start.rglob("*") if start.is_dir() else []
        found += [f.relative_to(root).as_posix() for f in files if f.is_file() and "__pycache__" not in f.parts]
    return sorted(found)


def _text(data):
    return data.replace(b"\r\n", b"\n")


def _originals(source, contents):
    """Which of these files ({name: content}) some release of Overlord shipped like this, under this name, and the list itself.
    The content alone does not do: a helper that somebody copied to a name of their own is theirs."""
    pairs = set((source / SHIPPED).read_text(encoding="utf-8").splitlines())
    return {name for name, data in contents.items() if name == SHIPPED or any(f"{_blob(kind)} {name}" in pairs for kind in (data, data.replace(b"\n", b"\r\n")))}


def _with_exceptions(new, old):
    """The new principles with the project's own last section."""
    head, mark, _ = new.partition(EXCEPTIONS)
    _, found, own = old.partition(EXCEPTIONS)
    return head + mark + own if mark and found else new


def plan(source, project):
    """What to write, add, remove and leave, as {path: new bytes} and lists of names."""
    entries = [e for e in ENTRIES if (project / e).exists()]
    offered = _listed(source, "overlord", *entries)
    read = lambda root, name: _text((root / name).read_bytes())  # noqa: E731
    owned = lambda name: bool(OWNED.fullmatch(name)) or any(name == e or name.startswith(e) for e in entries)  # noqa: E731
    write, added, differing = {}, [], {}
    for name in offered:
        if MADE.fullmatch(name) or not (owned(name) or PROJECT.fullmatch(name)):
            continue
        new = read(source, name)
        if not (project / name).exists():
            write[name] = new
            added.append(name)
        elif owned(name) and (old := read(project, name)) != new:
            differing[name] = (old, new)
    if (project / PRINCIPLES).is_file() and (source / PRINCIPLES).is_file():
        new, old = (read(root, PRINCIPLES).decode("utf-8") for root in (source, project))
        merged = _with_exceptions(new, old)
        if merged != old:
            # Compared without the project's section, which is meant to differ.
            differing[PRINCIPLES] = (_with_exceptions(old, new).encode("utf-8"), merged.encode("utf-8"))
    gone = {name: read(project, name) for name in _listed(project, "overlord", *entries) if owned(name) and not (source / name).exists()}
    known = _originals(source, {**{name: old for name, (old, _) in differing.items()}, **gone})
    changed = sorted(set(differing) - known)
    write.update({name: new for name, (_, new) in differing.items() if name not in changed})
    return {"write": write, "added": added, "changed_here": changed, "replacements": {n: differing[n][1] for n in changed},
            "remove": sorted(set(gone) & known), "own_files": sorted(set(gone) - known)}


def install(source, folder, *, tools=(), in_git=False, dry=False):
    """Add Overlord to a folder that has none, with the entry files of these tools (default: all). Never replaces a file.
    Git leaves it out of the project's commits, unless `in_git` or when some branch holds it already."""
    if (folder / "overlord").exists():
        raise ValueError(f"{folder} has a folder named overlord already. Update it instead. If it holds only records, move it away, install, and put them back.")
    unknown = sorted(set(tools) - set(TOOLS))
    if unknown:
        raise ValueError(f"Unknown tool {unknown[0]}. Choose from {', '.join(TOOLS)}.")
    if folder.exists() and not folder.is_dir() or source == folder or source in folder.parents:
        raise ValueError(f"{folder} cannot hold a project.")
    names = [n for n in _listed(source, "overlord", *(e for t in tools or TOOLS for e in TOOLS[t])) if not MADE.fullmatch(n) and "node_modules" not in n]
    taken = [n for n in names if (folder / n).exists() and (folder / n).read_bytes() != (source / n).read_bytes()]
    if taken:
        raise ValueError("These files exist already and are not replaced: " + ", ".join(taken))
    outside = [n for n in names if not (folder / n).resolve().is_relative_to(folder.resolve())]
    if outside:
        raise ValueError(f"{outside[0]} leads out of the project.")
    held = "" if in_git else _held(folder, _places(folder, IGNORE, names))
    writes = _marks(folder.resolve(), {ATTRIBUTES if in_git or held else IGNORE: True}, names)
    if not dry:
        folder.mkdir(parents=True, exist_ok=True)
        for write in writes.values():  # first, so that no commit in between takes a part of it
            write()
        for name in names:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            durable.write(folder / name, (source / name).read_bytes())
    return {"version": _name(version(source)), "added": names, **({"also_changed": [*writes]} if writes else {}), "status": "Preview" if dry else "Installed",
            "overlord_in_git": bool(in_git or held), **({"why_in_git": held} if held else {}),
            "next_action": (f"Commit {IGNORE}. " if IGNORE in writes and git(folder, "rev-parse", "--verify", "--quiet", "HEAD") is not None else "") + "Start an agent in this folder and describe the project."}


def _places(project, file, names=()):
    """Which of Overlord's places a project has, or gets with these names. For .gitignore without settings of OpenCode that do not know Overlord: they are the user's."""
    found = [place for place in OUT if any(project.glob(place.rstrip("/"))) or any(name.startswith(place.rstrip("*")) for name in names)]
    mine = project / ".opencode/opencode.jsonc"
    if file == IGNORE and mine.is_file() and b"overlord" not in mine.read_bytes():
        found.remove(".opencode/opencode.jsonc")
    return found


def _rest(file, data):
    """The lines of .gitattributes or .gitignore that are not Overlord's."""
    comment, line = MARKS[file]
    ours = (comment, *map(line, OUT))
    kept = [one for one in data.splitlines() if one.strip() not in ours]
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def _marks(project, wanted, names=()):
    """{file: a function that writes it} for each of these files, {name: whether it names Overlord's places}, that does not say so yet.
    Everything else in the file stays. `names`: files of Overlord that are not there yet."""
    writes = {}
    for name, there in wanted.items():
        file, (comment, line) = project / name, MARKS[name]
        before = file.read_bytes() if file.is_file() else b""
        end, kept = b"\r\n" if b"\r\n" in before else b"\n", _rest(name, before)
        after = b"".join(one + end for one in ([*kept, *([b""] if kept else []), comment, *map(line, _places(project, name, names))] if there else kept))
        if after != before:
            spec.inside(project, file)
            writes[name] = lambda file=file, after=after: durable.write(file, after) if after else file.unlink()
    return writes


def _wanted(project):
    """What an update brings up to date: the lines for releases, or those that keep Overlord out of git. A rule of the user's own needs none."""
    if not left_out(project):
        return {ATTRIBUTES: True}
    return {} if ignored(project) and not _has_marks(project, IGNORE) else {IGNORE: True}


def _has_marks(project, name):
    file = project / name
    return file.is_file() and MARKS[name][0] in map(bytes.strip, file.read_bytes().splitlines())


def _held(project, places):
    """Why git cannot leave these places out any more, or "". On a branch that holds them git would put its old records in place of those of
    now without a word, and delete them on the way back."""
    tips, holding = {}, []
    for line in (git(project, "for-each-ref", "--format=%(objectname) %(refname:short)", "refs/heads", "refs/remotes") or "").splitlines():
        tip, _, name = line.partition(" ")
        tips.setdefault(tip, []).append(name)
    begins = tuple(place.rstrip("/*") for place in places)
    asked = [".opencode/plugins/" if place.endswith("*") else place.rstrip("/") for place in places]
    for tip, names in tips.items():
        if any(name.startswith(begins) for name in (git(project, "ls-tree", "--name-only", tip, "--", *asked) or "").splitlines()):
            holding += names
    if holding:
        return (f"Overlord is in git on {', '.join(holding[:5])}{' and others' if len(holding) > 5 else ''}. Going to such a branch would put its old records in place "
                "of yours, and coming back would delete them. So Overlord stays in git.")
    if git(project, "ls-files", "--", *places):
        return "Overlord is staged for the next commit. `git rm -r --cached overlord` takes the folder out again and deletes nothing; do the same with its other files."
    return ""


def in_git(project, wanted="", *, dry=False):
    """Whether the project's commits hold Overlord. `on` lets them, `off` leaves it out. Only lines of .gitignore and .gitattributes change: no
    record, and nothing is committed."""
    out = left_out(project)
    if not wanted:
        return {"overlord_in_git": not out}
    if wanted == "off" and not out and (why := _held(project, _places(project, IGNORE))):
        raise ValueError(why)
    away = wanted == "off"
    writes = _marks(project, _wanted(project) if away and out else {ATTRIBUTES: not away, IGNORE: away})
    changed = {"also_changed": sorted(writes)} if writes else {}
    if dry:
        return {"status": "Preview", "overlord_in_git": not away, **changed}
    for write in writes.values():
        write()
    result = {"overlord_in_git": not left_out(project), **changed}
    if result["overlord_in_git"] != away:
        return {**result, "next_action": "Nothing to do: it was so already." if not writes else
                f"Commit {IGNORE}. Tell the user that the roadmap and the records are now on this computer only." if away else
                "There is no git repository yet. Its first commit takes Overlord with it." if git(project, "rev-parse", "--git-dir") is None else
                "The next commit of a gate takes Overlord with it. A branch without that commit has no overlord/ folder: bring it into dev soon."}
    if away:
        why = f"Git does not follow the lines in {IGNORE}. Look at that file."
    elif rule := (git(project, "check-ignore", "--verbose", CURSOR) or "").partition("\t")[0]:
        why = f"Git still leaves overlord/ out, because of {rule}. Take that rule out."
    else:
        why = f"Git still leaves overlord/ out, as the {IGNORE} of another branch says so. Set it on that branch."
    return {**result, "error": why}


def said_in(project):
    """Whether Overlord's lines say that the commits hold it, as `in_git --on` writes them."""
    return _has_marks(project, ATTRIBUTES) and not left_out(project)


def stay_out(project):
    """Before a first commit: the lines that keep Overlord out of it, also where the project wrote its .gitignore anew."""
    if why := _held(project, _places(project, IGNORE)):
        raise ValueError(why)
    for write in _marks(project, {IGNORE: True}).values():
        write()


def switched(project, names):
    """Which of these open files belong to Overlord's coming into git or staying out of it, when that changed since the last commit."""
    if IGNORE not in names or not own_lines(project, IGNORE):
        return []
    begins = tuple(place.rstrip("*") for place in _places(project, IGNORE))
    return [name for name in names if name == IGNORE or name.startswith(begins) or name == ATTRIBUTES and own_lines(project, name)]


def own_lines(project, name, before=None, now=None):
    """Whether .gitattributes or .gitignore differs from an earlier text, or the one of the last commit, only in Overlord's lines. `now`: instead of the file."""
    before, file = last_commit(project, name) if before is None else before, project / name
    data = now.encode("utf-8") if now is not None else file.read_bytes() if file.is_file() else b""
    return _rest(name, _text(data)) == _rest(name, _text((before or "").encode("utf-8")))


def _blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def shipped(root):
    """The lines of the list: every file of Overlord in the history of this copy, and as it is now. The list names no version of itself."""
    log = git(root, "-c", "log.showRoot=true", "log", "-m", "--no-renames", "--no-abbrev", "--raw", "--format=", "-z", "HEAD", "--", *PLACES)
    names = git(root, "ls-files", "-z", "--", *PLACES)  # what git knows: a scratch file ships nowhere
    if log is None or names is None:
        raise ValueError(f"git cannot read the history of {root}.")
    parts = iter(log.replace("\n", "").split("\0"))  # “:<mode> <mode> <id before> <id after> <letter>”, then the name
    pairs = {(change.split()[3], name) for change, name in zip(parts, parts)}
    pairs |= {(_blob(_text((root / name).read_bytes())), name) for name in names.split("\0") if (root / name).is_file()}
    return {f"{blob} {name}" for blob, name in pairs if name != SHIPPED and blob.strip("0")}


def ship(root):
    """Write the list. It keeps the pairs that it had, since a shallow clone knows less history, and nothing else."""
    listed = root / SHIPPED
    lines = shipped(root) | set(re.findall(r"^[0-9a-f]{40} \S.*$", listed.read_text(encoding="utf-8") if listed.is_file() else "", re.M))
    durable.write(listed, "".join(f"{line}\n" for line in sorted(lines, key=lambda line: line.split(" ", 1)[::-1])))
    return {"status": "Written", "lines": len(lines)}


def _delete(project, names):
    """Delete files and the folders that this empties. Returns the files that another program holds. Links are never followed."""
    stuck, folders = [], {folder for entry in ENTRIES if entry.endswith("/") for folder in (project / entry, *(project / entry).parents) if project in folder.parents}
    for name in names:
        try:
            (project / name).unlink()
        except OSError:
            stuck.append(name)
        folders.update(parent for parent in (project / name).parents if project in parent.parents)
    for folder in sorted(folders, key=lambda f: -len(f.parts)):
        for place in (folder / "__pycache__", folder):
            if place.is_dir() and place.resolve() == place:
                for cached in place.glob("*.pyc") if place.name == "__pycache__" else ():
                    cached.unlink()
                if not any(place.iterdir()):
                    place.rmdir()
    return stuck


def uninstall(source, project, *, records=False, force=False, dry=False):
    """Take Overlord out of a project. What the project made with it stays: its code, its documents in docs/, and its records unless `records`.
    No other command of Overlord may write meanwhile, or a record could change between the check and the deletion."""
    info = project / "overlord/tooling/info.md"
    if not info.is_file() and not (project / "overlord/agent.md").is_file():
        raise ValueError(f"There is no Overlord in {project}.")
    if source == project:
        raise ValueError("Run this from another copy of Overlord, not from the project itself.")
    with _lock(info):
        result = _uninstall(source, project, records, force, dry)
    if result["status"] == "Removed":  # last, since Windows deletes no file that is open
        apart.remove(project / LOCAL)
        if (folder := project / "overlord").is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    return result


def _uninstall(source, project, records, force, dry):
    names = [name for name in _listed(project, "overlord", *(e for e in ENTRIES if (project / e).exists())) if not name.startswith(f"{LOCAL}/")]
    contents = {name: _text((project / name).read_bytes()) for name in names if "node_modules" not in name}
    ours = _originals(source, contents) | (set(BROWSER) & set(contents))
    of_project = {name for name in contents if PROJECT.fullmatch(name)} - ours
    rest = set(contents) - ours - of_project
    changed = sorted(name for name in rest if (source / name).is_file())  # a workflow file that somebody changed
    own = sorted(rest - set(changed))  # never Overlord's: only named
    gone = sorted(ours | (of_project if records else set()) | (set(changed) if force else set()))
    for name in gone:
        spec.inside(project, project / name)
    result = {"version": _name(version(project)) if (project / "overlord/agent.md").is_file() else "", "remove": gone,
              **({"records_kept": sorted(of_project)} if of_project and not records else {}), **({"changed_here": changed} if changed and not force else {}),
              **({"own_files": own} if own else {})}
    clean = not any(name.startswith("overlord/") for name in set(contents) - set(gone))  # then git needs no lines about Overlord
    out, writes = left_out(project), _marks(project, dict.fromkeys(MARKS, False)) if clean else {}
    if writes:
        result["also_changed"] = [*writes]
    # What the last commit holds: what is only staged or marked as unchanged does not count.
    saved = {name: entry.split()[2] for line in (git(project, "ls-tree", "-r", "-z", "HEAD", "--", *PLACES) or "").split("\0") if line for entry, name in [line.split("\t", 1)]}
    lost = [name for name in gone if name not in ours and not by_itself(project, name) and not {_blob(_text(data := (project / name).read_bytes())), _blob(data)} & {saved.get(name)}]
    if lost:
        result["no_way_back"] = f"Git has no copy of {', '.join(lost[:20])}{' and others' if len(lost) > 20 else ''}, so nobody could bring this back."
    if dry:
        return {**result, "status": "Preview"}
    if lost and not force:
        return {**result, "status": "Blocked", "error": "Nothing was removed. " + result["no_way_back"] + (" Copy it to another place" if out else " Commit it")
                + " first, or pass --force when the user agrees."}
    last = ["overlord/tooling/info.md", "overlord/agent.md"]  # as long as these are there, it can be tried again
    stuck = _delete(project, [name for name in gone if name not in last])
    if not stuck:
        stuck = _delete(project, [name for name in last if name in gone])
    if stuck:
        return {**result, "status": "Incomplete", "stuck": stuck, "error": "Another program has these files open. Close it, then run the same command again."}
    for write in writes.values():
        write()
    left = sorted(set(contents) - set(gone))
    mentions = git(project, "grep", "-l", "-i", "-I", "overlord", "--", ".", ":!overlord")
    return {**result, "status": "Removed", "left": left, **({"still_mentioned_in": mentions.split("\n")[:20]} if (mentions := (mentions or "").strip()) else {}),
            **({"commit": "Remove Overlord"} if writes or not out else {}),
            "next_action": "Show the user what was removed and what is left. Their code, docs/, branches and tags were not touched. "
                           + (NO_COPY if out else "Commit if they want commits; undoing that commit brings Overlord back.")}


def _run_work(project, *args):
    done = subprocess.run([sys.executable, "-B", "overlord/tooling/work.py", *args], cwd=project, stdin=subprocess.DEVNULL, capture_output=True)
    try:
        return json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        return {"error": done.stderr.decode("utf-8", errors="replace").strip()[-500:] or "no answer"}


def _commit(project, names, gone, message):
    """Commit these files as they are now, and take `gone` out of git, through an index of its own: what the user changed
    or staged stays as it was. Returns the commit, or why there is none."""
    if not names and not gone:
        return None, "nothing changed: the project has this version already"
    if git(project, "rev-parse", "--verify", "--quiet", "HEAD") is None:
        return None, "the project has no git commit yet"
    with tempfile.TemporaryDirectory(prefix="overlord-") as folder:
        own = {**os.environ, "GIT_INDEX_FILE": str(Path(folder) / "index")}
        run = lambda *args, env=own: subprocess.run(["git", *args], cwd=project, env=env, stdin=subprocess.DEVNULL, capture_output=True)  # noqa: E731
        steps = [("read-tree", "HEAD"), *([("add", "-A", "--", *names)] if names else []), *([("rm", "--cached", "--quiet", "--ignore-unmatch", "--", *gone)] if gone else []), ("commit", "--quiet", "-m", message)]
        for args in steps:
            if (done := run(*args)).returncode:
                return None, (done.stderr or done.stdout).decode("utf-8", errors="replace").strip()[-300:]
    run("reset", "--quiet", "--", *names, *gone, env=None)  # the user's index now agrees with the commit for these files
    return (git(project, "rev-parse", "--short", "HEAD") or "").strip(), ""


def _by_overlord(source, project, name):
    """Whether an open change of this file comes from an earlier update or install that nobody committed."""
    if not (project / name).is_file():  # gone: did that update take it away, or the user?
        return not (source / name).exists() and bool(_originals(source, {name: _text((last_commit(project, name) or "").encode("utf-8"))}))
    now, before = _text((project / name).read_bytes()), last_commit(project, name)
    if name in MARKS:
        return own_lines(project, name)
    if name == PRINCIPLES:  # its last section is the project's
        own = lambda text: text.replace("\r\n", "\n").partition(EXCEPTIONS)[2]  # noqa: E731
        shipped = (source / name).read_text(encoding="utf-8")
        return own(now.decode("utf-8")) == own(shipped if before is None else before) and bool(
            _originals(source, {name: _with_exceptions(now.decode("utf-8"), shipped).encode("utf-8")}))
    if PROJECT.fullmatch(name) and before is not None:
        return False
    return bool(_originals(source, {name: now}))


def _explained(source, project):
    """The project's roadmap with the explanation of this version, or None when it has that already or none of its own."""
    try:
        new, old = (EXPLAINED.search((root / BOARD).read_bytes().decode("utf-8")) for root in (source, project))
        text = (project / BOARD).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if not new or not old:
        return None
    lines = "\r\n" if "\r\n" in old[0] else "\n"
    explained = new[0].replace("\r\n", "\n").replace("\n", lines)
    return None if explained == old[0] else (text[:old.start()] + explained + text[old.end():]).encode("utf-8")


@contextmanager
def _older(info):
    """Keep out the commands of an Overlord from before v0.20 too. It has its lock in the temporary folder of its session, so not every one can be found.
    Yields where it noted the bugs that it planted."""
    name, usual, held = f"overlord-intake-{hashlib.sha256(os.fsencode(info)).hexdigest()}.lock", Path(tempfile.gettempdir()), {}
    disk = Path(apart.DISK or usual)
    places = list(dict.fromkeys([usual / name, Path("/tmp") / name, disk / name, *disk.glob(f"*/{name}")]))
    try:
        for lock in places:
            real = lock.resolve()  # an app can link the lock of its session to the one that all others use
            if real in held or lock != places[0] and not real.is_file():
                continue
            held[real] = real.open("a+b" if lock == places[0] else "rb")
            if not apart.try_lock(held[real]):
                what = "works"
                for file in (place.with_suffix(".running.json") for place in places if place.resolve() == real):
                    try:
                        what = f"runs `{json.loads(file.read_text(encoding='utf-8'))['command']}`"
                    except (OSError, ValueError, KeyError):
                        pass
                raise BlockingIOError(f"Overlord from before this update still {what} in this project. Update when that has ended.")
        notes = [place.with_suffix(".planted.json") for place in places]
        yield [note for note in notes if note.is_file() and (os.name == "nt" or note.stat().st_uid == os.getuid())]
    finally:
        for handle in held.values():
            handle.close()


def update(source, project, *, dry=False, replace=False):
    info = project / "overlord/tooling/info.md"
    if not info.is_file() or not (project / "overlord/agent.md").is_file():
        raise ValueError(f"There is no Overlord in {project}. Copy it in as the README says.")
    if source == project:
        raise ValueError("Run the update from the new version, not from the project itself.")
    new, old = version(source), version(project)
    if new < old:
        raise ValueError(f"The project has {_name(old)}, which is newer than {_name(new)}.")
    with _lock(info), _older(info) if old < (0, 20, 0) else nullcontext([]) as notes:
        found, out, writes = plan(source, project), left_out(project), _marks(project, _wanted(project))
        if (board := _explained(source, project)) and not unsaved(project, BOARD, new=False):
            found["write"][BOARD] = board
        if replace:
            found["write"].update(found["replacements"])
        touched = [*found["write"], *found["remove"], *writes]
        result = {"from": _name(old), "to": _name(new), **{k: found[k] for k in ("added", "remove", "own_files") if found[k]},
                  "replaced": sorted(set(found["write"]) - set(found["added"])), **({"also_changed": [*writes]} if writes else {}),
                  **({"overlord_in_git": False, "no_way_back": NO_COPY} if out else {})}
        if (project / OLD_WORKFLOW).is_file():
            result["no_longer_used"] = (f"{OLD_WORKFLOW}: Overlord's checks run on this computer now and wait for no server. Tell the user, and delete it when the user "
                                        "agrees. If GitHub requires its check “pipeline” before a merge, they have to end that rule first.")
        if OLD_CHECK in found["own_files"]:
            result["no_longer_used"] = " ".join(filter(None, (result.get("no_longer_used"), f"{OLD_CHECK}: this project changed it, and its additions belong in {CHECK} now. Tell the user, and delete it when the user agrees.")))
        if dry:
            result.update(_waits(info))
        if found["changed_here"] and not replace:
            return {**result, "status": "Blocked", "changed_here": found["changed_here"],
                    "error": "These workflow files were changed in this project. Nothing was written. Show the user what differs. "
                             "With --replace the new version takes their place; settings and records are kept in any case."
                             + (" Git has no copy of them: keep one of what the user still wants." if out else "")}
        if dry:
            return {**result, "status": "Preview"}
        if restored := [name for note in notes for name in planted.restore(note, project)]:
            result["restored"] = restored  # a run with planted bugs was killed, and the new version looks elsewhere
        left = [name for name in unsaved(project, *PLACES, *MARKS) if _by_overlord(source, project, name)]
        if mine := [name for name in (unsaved(project, *touched, new=False) if touched and not out else []) if name not in left]:
            raise ValueError("Commit these changes first, so that the update can be undone:\n" + "\n".join(mine))
        for name, data in found["write"].items():
            file = project / name
            if not file.resolve().is_relative_to(project):
                raise ValueError(f"{name} leads out of the project.")
            file.parent.mkdir(parents=True, exist_ok=True)
            durable.write(file, data)
        for name in found["remove"]:
            (project / name).unlink()
        for write in writes.values():
            write()
        # Pages for the browser change with every gate, and Python makes a .pyc again. In git they only cause conflicts between branches.
        for name in (*BROWSER, *(n for n in (git(project, "ls-files", "-z", "--", "overlord/tooling") or "").split("\0") if n.endswith(".pyc"))):
            if git(project, "ls-files", "--", name) or last_commit(project, name) is not None:
                git(project, "rm", "--cached", "--quiet", "--", name)
                result.setdefault("out_of_git", []).append(name)
        committed, why = (None, "") if out else _commit(project, list(dict.fromkeys([*touched, *left])), result.get("out_of_git", []), f"Update Overlord to {_name(new)}")
    _lock_path(info).with_suffix(".update.json").unlink(missing_ok=True)  # one that was asked for while a module was built
    made = _run_work(project, "map")
    problems = _run_work(project, "gate", "--verify")
    result.update(map=made.get("error") or made.get("map"), problems=problems.get("error") or problems.get("problems"))
    _run_work(project, "status")
    if old < (0, 10, 0) and not spec.exists(project):
        result["offer"] = ("Nothing of the project's own documents was changed. Ask the user once whether to make the standard specification of v0.10 from "
                           "the outline or specification that they have, and the style guide in the same way when there are screens: "
                           "overlord/guides/specification.md, “A document that the user brought”. Their document stays as it is. Without it everything goes on as before. After a handoff, make them in the next release.")
    if old < (0, 21, 0) and (free := [f"M{n}" for n in re.findall(r"(?m)^### \[ \] (?:[\d.]+ )?M(\d+)\b(?!.*\bdepends:)", (project / BOARD).read_text(encoding="utf-8", errors="replace") if (project / BOARD).is_file() else "")]):
        result["depends"] = f"In the roadmap {', '.join(free)} has no “depends:”, which counts as none: it may be built while an earlier module waits. Name there what it builds on."
    if old < (0, 21, 0) and _named(project):
        result["roles"] = ("A step of another role is now for another session, also with the same model: the agent hands over where the role changes. "
                           "With `any` as the harness of all roles (assign --owner <role>=any) one session goes on through all of them.")
    if not (touched or left or "out_of_git" in result):
        return {**result, "status": "Updated", **({"not_committed": why} if why else {}), "next_action": "Nothing to do: the project has this version already."}
    if committed:
        return {**result, "status": "Updated", "committed": committed,
                "next_action": f"Read the new overlord/agent.md. Tell the user what changed. The update is commit {committed}; git revert {committed} undoes it."}
    if out:
        return {**result, "status": "Updated", "next_action": "Read the new overlord/agent.md. Tell the user what changed." + (f" Commit {IGNORE}." if writes else "")}
    return {**result, "status": "Updated", "commit": f"Update Overlord to {_name(new)}", "not_committed": why,
            "next_action": "Read the new overlord/agent.md. Tell the user what changed, then commit if they want commits."}


def _waits(info):
    """What `work.py update` would wait for in this project: this script itself waits for nothing."""
    import work  # which imports this file
    try:
        (module, why, way), old = work._update_waits(info), version(info.parents[2])
    except Exception:  # noqa: BLE001  a preview does not fail for that
        return {}
    if old < (0, 23):  # there `work.py update` waits for nothing
        return {"waits_for": [], **({"next_action": f"{why} The Overlord of this project, {_name(old)}, does not wait for that: `work.py update` changes it at once. Run it when {module} is finished."} if module else {})}
    waits = f"{why} `work.py update` would note it, and it would come before the next module begins." if why else f"`work.py update` would wait until you are on dev. {way}." if way else ""
    return {"waits_for": [module] * bool(module), **({"waits": waits} if waits else {})}


def _named(project):
    """Whether a harness is named for a role, so that each has sessions of its own."""
    try:
        return any(row["harness"] != "any" for row in assignments.parse((project / "overlord/_config/assignments.md").read_text(encoding="utf-8")).values())
    except (OSError, ValueError):
        return False


def fetch(info, source, *, dry=False, replace=False):
    """Run the update of another Overlord, from a folder or a git address, on the project of `info`."""
    project = info.parent.parent.parent
    with tempfile.TemporaryDirectory(prefix="overlord-", ignore_cleanup_errors=True) as folder:
        here = Path(source).expanduser()
        if not here.is_dir():
            here = Path(folder) / "overlord"
            done = subprocess.run(["git", "clone", "--quiet", "--", source, str(here)], stdin=subprocess.DEVNULL, capture_output=True)
            if done.returncode:
                return {"status": "Blocked", "error": f"Cannot get Overlord from {source}: " + done.stderr.decode("utf-8", errors="replace").strip()[-300:]}
        script = here / "overlord/tooling/update.py"
        if not script.is_file():
            return {"status": "Blocked", "error": f"{source} has no overlord/tooling/update.py. It needs v0.6 or newer."}
        options = [*(["--dry-run"] if dry else []), *(["--replace"] if replace else [])]
        done = subprocess.run([sys.executable, "-B", str(script.resolve()), str(project), *options], stdin=subprocess.DEVNULL, capture_output=True)
    try:
        return json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        return {"status": "Blocked", "error": done.stderr.decode("utf-8", errors="replace").strip()[-500:]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", help="The folder of the project to update, or with --shipped this copy of Overlord.")
    parser.add_argument("--install", action="store_true", help="The folder has no Overlord yet: add it. Nothing is replaced.")
    parser.add_argument("--tool", action="append", default=[], help=f"With --install: {', '.join(TOOLS)}. Repeat for each. Default: all.")
    parser.add_argument("--in-git", action="store_true", help="With --install: the project's commits hold Overlord. Without it .gitignore keeps Overlord out of them.")
    parser.add_argument("--uninstall", action="store_true", help="Take Overlord out of the project. Its code, docs/ and the records in overlord/ stay.")
    parser.add_argument("--records", action="store_true", help="With --uninstall: also remove the project's records (roadmap, reviews, checks, notes, settings).")
    parser.add_argument("--force", action="store_true", help="With --uninstall: also remove changed workflow files, and files that git cannot bring back.")
    parser.add_argument("--dry-run", action="store_true", help="Only say what would change, and which module `work.py update` would wait for.")
    parser.add_argument("--replace", action="store_true", help="Also replace workflow files that were changed in the project.")
    parser.add_argument("--shipped", action="store_true", help=f"Write {SHIPPED} of a copy of Overlord, before its release.")
    args = parser.parse_args()
    try:
        source, project = Path(__file__).resolve().parents[2], Path(args.project).resolve()
        result = ship(project) if args.shipped else uninstall(source, project, records=args.records, force=args.force, dry=args.dry_run) if args.uninstall else install(
            source, project, tools=args.tool, in_git=args.in_git, dry=args.dry_run) if args.install else update(
            source, project, dry=args.dry_run, replace=args.replace)
    except (OSError, ValueError) as error:
        result = {"status": "Blocked", "error": str(error)}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
