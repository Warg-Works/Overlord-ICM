"""Puts this version of Overlord into a folder, or into a project that has an older one, or takes it out again. Keeps everything that belongs to the project.

The new version does the work: run `python <new Overlord>/overlord/tooling/update.py <project>`, or `work.py update` in the
project, which fetches the new version and runs it. Nothing is committed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True  # no __pycache__ in the project

from intake import _atomic_write, _lock
from project_files import git
import spec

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
ORIGINALS = "originals.txt"
ATTRIBUTES = ".gitattributes"
OUT = ("overlord", ".claude/agents/overlord.md", ".agents/skills/overlord", ".opencode/opencode.jsonc", ".opencode/plugins/overlord-*")
OUTSIDE = b"# Overlord helps to build this project and is no part of it: it stays out of git archive and the source downloads of a release."
BROWSER = ("overlord/docs/map/index.html", "overlord/docs/status.html")


def version(root):
    """(0, 6, 0) from the greeting in agent.md."""
    found = re.search(r"Overlord v(\d+)\.(\d+)\.(\d+)", (root / "overlord/agent.md").read_text(encoding="utf-8"))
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
    """Which of these files ({name: content}) some version of Overlord had like this, under this name. Its git history knows them all.
    The content alone does not do: a helper that somebody copied to a name of their own is theirs."""
    ids = {}
    for name, data in contents.items():
        for kind in (data, data.replace(b"\n", b"\r\n")):
            ids.setdefault(hashlib.sha1(b"blob %d\0" % len(kind) + kind).hexdigest(), set()).add(name)
    if not ids:
        return set()
    shipped = {name for name in contents if (source / name).is_file()}
    if (source / ORIGINALS).is_file():
        # “<id> <name>”. A list from before v0.10 has only the IDs, which is enough for names that are still there.
        lines = [line.partition(" ") for line in (source / ORIGINALS).read_text(encoding="utf-8").splitlines()]
        return {name for blob, _, name in lines if name in ids.get(blob, ())} | {name for blob, _, named in lines if not named for name in ids.get(blob, set()) & shipped}
    top = git(source, "rev-parse", "--show-toplevel")
    if not top or Path(top.strip()).resolve() != Path(source).resolve():
        # A copy without a history. The git around it, if any, is that of somebody's project and knows their files.
        return {name for name in shipped if _text((source / name).read_bytes()) == contents[name]}
    # Each change of each file: “:<mode> <mode> <id before> <id after> <letter>\0<name>\0”, against every parent of a merge.
    parts = iter((git(source, "-c", "log.showRoot=true", "log", "--all", "-m", "--no-renames", "--no-abbrev", "--raw", "--format=", "-z") or "").replace("\n", "").split("\0"))
    return {name for change, name in zip(parts, parts) if name in ids.get(change.split()[3], ())}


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
        if name in BROWSER or not (owned(name) or PROJECT.fullmatch(name)):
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


def install(source, folder, *, tools=(), dry=False):
    """Add Overlord to a folder that has none, with the entry files of these tools (default: all). Never replaces a file."""
    if (folder / "overlord").exists():
        raise ValueError(f"{folder} has a folder named overlord already. Update it instead.")
    unknown = sorted(set(tools) - set(TOOLS))
    if unknown:
        raise ValueError(f"Unknown tool {unknown[0]}. Choose from {', '.join(TOOLS)}.")
    if folder.exists() and not folder.is_dir() or source == folder or source in folder.parents:
        raise ValueError(f"{folder} cannot hold a project.")
    names = [n for n in _listed(source, "overlord", *(e for t in tools or TOOLS for e in TOOLS[t])) if n not in BROWSER and "node_modules" not in n]
    taken = [n for n in names if (folder / n).exists() and (folder / n).read_bytes() != (source / n).read_bytes()]
    if taken:
        raise ValueError("These files exist already and are not replaced: " + ", ".join(taken))
    outside = [n for n in names if not (folder / n).resolve().is_relative_to(folder.resolve())]
    if outside:
        raise ValueError(f"{outside[0]} leads out of the project.")
    if not dry:
        for name in names:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes((source / name).read_bytes())
        if write := _keep_out_of_releases(folder.resolve()):
            write()
    return {"version": _name(version(source)), "added": names, "status": "Preview" if dry else "Installed",
            "next_action": "Start an agent in this folder and describe the project."}


def _keep_out_of_releases(project, away=False):
    """What .gitattributes has to say so that releases come without Overlord, or without these lines, as a function that writes it.
    None when it says so already. Everything else in the file stays."""
    file = project / ATTRIBUTES
    before = file.read_bytes() if file.is_file() else b""
    end = b"\r\n" if b"\r\n" in before else b"\n"
    every = [b"/" + e.encode() + b" export-ignore" for e in OUT]
    here = [line for line, place in zip(every, OUT) if any(project.glob(place))]
    kept = [line for line in before.splitlines() if line.strip() not in (OUTSIDE, *every)]
    while kept and not kept[-1].strip():
        kept.pop()
    lines = kept if away else [*kept, *([b""] if kept else []), OUTSIDE, *here]
    after = b"".join(line + end for line in lines)
    if after == before:
        return None
    spec.inside(project, file)
    return lambda: file.write_bytes(after) if after else file.unlink()


def _blob(data):
    """The name that git gives to this content."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def shipped(root):
    """The lines of the list: every file of Overlord in the history of this copy, and as it is now. The list does not name itself."""
    log = git(root, "-c", "log.showRoot=true", "log", "-m", "--no-renames", "--no-abbrev", "--raw", "--format=", "-z", "HEAD", "--", *PLACES) or ""
    parts = iter(log.replace("\n", "").split("\0"))  # “:<mode> <mode> <id before> <id after> <letter>”, then the name
    pairs = {(change.split()[3], name) for change, name in zip(parts, parts)}
    pairs |= {(_blob(_text((root / name).read_bytes())), name) for name in (git(root, "ls-files", "-z", "--", *PLACES) or "").split("\0") if name}
    return [f"{blob} {name}" for blob, name in sorted(pairs, key=lambda pair: pair[::-1]) if name != SHIPPED and blob.strip("0")]


def _saved(project, *places):
    """{file: its content's name} of what the last commit holds. What is only staged or marked as unchanged does not count."""
    listed = git(project, "ls-tree", "-r", "-z", "HEAD", "--", *places) or ""
    return {name: entry.split()[2] for line in listed.split("\0") if line for entry, name in [line.split("\t", 1)]}


def _delete(project, names):
    """Delete files and the folders that this empties. Returns the files that another program holds. Links are never followed."""
    stuck, folders = [], set()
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
    with _lock(project / "overlord/tooling/info.md"):
        return _uninstall(source, project, records, force, dry)


def _uninstall(source, project, records, force, dry):
    info = project / "overlord/tooling/info.md"
    if not info.is_file() and not (project / "overlord/agent.md").is_file():
        raise ValueError(f"There is no Overlord in {project}.")
    if source == project:
        raise ValueError("Run this from another copy of Overlord, not from the project itself.")
    names = _listed(project, "overlord", *(e for e in ENTRIES if (project / e).exists()))
    contents = {name: _text((project / name).read_bytes()) for name in names if "node_modules" not in name}
    known = _originals(source, contents)
    ours = {name for name, data in contents.items() if name in known or name in BROWSER or (source / name).is_file() and _text((source / name).read_bytes()) == data}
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
    saved = _saved(project, "overlord", *ENTRIES)
    lost = [name for name in gone if name not in ours and not {_blob(_text(data := (project / name).read_bytes())), _blob(data)} & {saved.get(name)}]
    if lost:
        result["no_way_back"] = f"Git has no copy of {', '.join(lost[:20])}{' and others' if len(lost) > 20 else ''}, so nobody could bring this back."
    if dry:
        return {**result, "status": "Preview"}
    if lost and not force:
        return {**result, "status": "Blocked", "error": "Nothing was removed. " + result["no_way_back"] + " Commit it first, or pass --force when the user agrees."}
    last = ["overlord/tooling/info.md", "overlord/agent.md"]  # as long as these are there, it can be tried again
    stuck = _delete(project, [name for name in gone if name not in last])
    if not stuck:
        stuck = _delete(project, [name for name in last if name in gone])
    if stuck:
        return {**result, "status": "Incomplete", "stuck": stuck, "error": "Another program has these files open. Close it, then run the same command again."}
    if not _listed(project, "overlord") and (write := _keep_out_of_releases(project, away=True)):
        write()
    left = sorted(set(contents) - set(gone))
    mentions = git(project, "grep", "-l", "-i", "-I", "overlord", "--", ".", ":!overlord")
    return {**result, "status": "Removed", "left": left, **({"still_mentioned_in": mentions.split("\n")[:20]} if (mentions := (mentions or "").strip()) else {}),
            "commit": "Remove Overlord",
            "next_action": "Show the user what was removed and what is left. Their code, docs/, branches and tags were not touched. Commit if they want commits; undoing that commit brings Overlord back."}


def _run_work(project, *args):
    done = subprocess.run([sys.executable, "-B", "overlord/tooling/work.py", *args], cwd=project, stdin=subprocess.DEVNULL, capture_output=True)
    try:
        return json.loads(done.stdout.decode("utf-8"))
    except ValueError:
        return {"error": done.stderr.decode("utf-8", errors="replace").strip()[-500:] or "no answer"}


def update(source, project, *, dry=False, replace=False):
    info = project / "overlord/tooling/info.md"
    if not info.is_file() or not (project / "overlord/agent.md").is_file():
        raise ValueError(f"There is no Overlord in {project}. Copy it in as the README says.")
    if source == project:
        raise ValueError("Run the update from the new version, not from the project itself.")
    new, old = version(source), version(project)
    if new < old:
        raise ValueError(f"The project has {_name(old)}, which is newer than {_name(new)}.")
    with _lock(info):
        found = plan(source, project)
        if replace:
            found["write"].update(found["replacements"])
        touched = [*found["write"], *found["remove"], *([ATTRIBUTES] if _keep_out_of_releases(project) else [])]
        result = {"from": _name(old), "to": _name(new), **{k: found[k] for k in ("added", "remove", "own_files") if found[k]},
                  "replaced": sorted(set(found["write"]) - set(found["added"]))}
        if found["changed_here"] and not replace:
            return {**result, "status": "Blocked", "changed_here": found["changed_here"],
                    "error": "These workflow files were changed in this project. Nothing was written. Show the user what differs. "
                             "With --replace the new version takes their place; settings and records are kept in any case."}
        if dry:
            return {**result, "status": "Preview"}
        unsaved = git(project, "status", "--porcelain", "--untracked-files=no", "--", *touched) if touched else ""
        if unsaved:
            raise ValueError("Commit these changes first, so that the update can be undone:\n" + unsaved.rstrip())
        for name, data in found["write"].items():
            file = project / name
            if not file.resolve().is_relative_to(project):
                raise ValueError(f"{name} leads out of the project.")
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
            _atomic_write(file, data.decode("utf-8")) if b"\0" not in data else file.write_bytes(data)
        for name in found["remove"]:
            (project / name).unlink()
        if write := _keep_out_of_releases(project):
            write()
        # Pages for the browser change with every gate. In git they only cause conflicts between branches.
        for name in BROWSER:
            if git(project, "ls-files", "--", name):
                git(project, "rm", "--cached", "--quiet", "--", name)
                result.setdefault("out_of_git", []).append(name)
    made = _run_work(project, "map")
    problems = _run_work(project, "gate", "--verify")
    result.update(map=made.get("error") or made.get("map"), problems=problems.get("error") or problems.get("problems"))
    _run_work(project, "status")
    if old < (0, 10, 0) and not spec.exists(project):
        result["offer"] = ("Nothing of the project's own documents was changed. Ask the user once whether to make the standard specification of v0.10 from "
                           "the outline or specification that they have, and the style guide in the same way when there are screens: "
                           "overlord/guides/specification.md, part 3. Their document stays as it is. Without it everything goes on as before.")
    return {**result, "status": "Updated", "commit": f"Update Overlord to {_name(new)}",
            "next_action": "Read the new overlord/agent.md. Tell the user what changed, then commit if they want commits."}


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
    parser.add_argument("project", nargs="?", help="The folder of the project to update.")
    parser.add_argument("--install", action="store_true", help="The folder has no Overlord yet: add it. Nothing is replaced.")
    parser.add_argument("--tool", action="append", default=[], help=f"With --install: {', '.join(TOOLS)}. Repeat for each. Default: all.")
    parser.add_argument("--uninstall", action="store_true", help="Take Overlord out of the project. Its code, docs/ and the records in overlord/ stay.")
    parser.add_argument("--records", action="store_true", help="With --uninstall: also remove the project's records (roadmap, reviews, checks, notes, settings).")
    parser.add_argument("--force", action="store_true", help="With --uninstall: also remove changed workflow files, and files that git cannot bring back.")
    parser.add_argument("--dry-run", action="store_true", help="Only say what would change.")
    parser.add_argument("--replace", action="store_true", help="Also replace workflow files that were changed in the project.")
    parser.add_argument("--shipped", action="store_true", help=f"Write {SHIPPED} of this copy of Overlord, before a release.")
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[2]
    if args.shipped:
        (source / SHIPPED).write_text("\n".join(shipped(source)) + "\n", encoding="utf-8", newline="\n")
        return
    if not args.project:
        parser.error("Name the folder of the project.")
    try:
        project = Path(args.project).resolve()
        result = uninstall(source, project, records=args.records, force=args.force, dry=args.dry_run) if args.uninstall else install(
            source, project, tools=args.tool, dry=args.dry_run) if args.install else update(
            source, project, dry=args.dry_run, replace=args.replace)
    except (OSError, ValueError) as error:
        result = {"status": "Blocked", "error": str(error)}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
