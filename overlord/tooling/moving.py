"""Moves a project to another folder, with the folders of its modules and all that nobody committed yet.

The new place is a copy, and the old one stays as it is: nothing is deleted. OVERLORD-MOVED.md in it says where the project went, and no command of
Overlord does anything there any more, so nobody goes on in the wrong one. Until a copy is complete, it says the same about itself.
"""
from contextlib import ExitStack
from datetime import datetime
import os
from pathlib import Path
import shutil
import stat

import apart
import cleanup
import durable
from intake import LOCAL, MOVED, _lock, _root, elsewhere
from project_files import distrusted, git

READY = f"{MOVED}{durable.SUFFIX}"  # what an old folder will say, before it counts
PAGE = "overlord/docs/status.html"


def _folders(root, target):
    """{folder: its new place} for the project and the folders of its modules, which are worktrees of git."""
    if (root / ".git").exists() and git(root, "rev-parse", "--git-dir") is None:
        raise ValueError(distrusted(root) or "Git cannot read the project's repository, and the folders of its modules would stay behind.")
    if home := cleanup._home(root):
        raise ValueError(f"This is the folder of one module. Run it in the project's own folder: {home}")
    if (git(root, "rev-parse", "--show-prefix") or "").strip() or (root / ".git").is_file():
        raise ValueError("The project is a part of another repository. Overlord moves only a project with a repository of its own, or with none.")
    found = {root: target}
    for entry in (git(root, "worktree", "list", "--porcelain") or "").strip().split("\n\n")[1:]:
        place = Path(entry.splitlines()[0][9:]).resolve()
        if place.is_relative_to(root):
            found[place] = target / place.relative_to(root)
        elif place.parent == root.parent and place.name.startswith(f"{root.name}-"):
            found[place] = target.parent / (target.name + place.name[len(root.name):])
        elif place.exists():
            raise ValueError(f"{place} is another folder of this repository, which Overlord did not make. Commit what is open in it, run `git worktree remove {place}`, and move then.")
    return {place: new for place, new in found.items() if place == root or (place / ".git").is_file()}  # somebody deleted the others by hand


def _cut_off(root, place):
    """Whether this folder is a copy that an earlier try to move the project did not finish."""
    left = elsewhere(place)
    return bool(left) and left[1] == "unfinished" and left[2] == root


def _taken(root, place):
    return ValueError(f"{place} is there already, and nothing is replaced. Name a folder that is not there yet, such as {place / root.name}.")


def _free(root, place):
    """Refuse a new place where something is that this move did not leave there itself."""
    if place == root or root in place.parents:
        raise ValueError(f"{place} is the project's own folder, or inside of it.")
    if place.exists() and not _cut_off(root, place) and not (place.is_dir() and not any(place.iterdir())):
        raise _taken(root, place)


def _made_again(folder):
    """What the project makes again, such as node_modules. It often holds the path of its folder, and would lead back to the old one."""
    listed = (git(folder, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z") or "").split("\0")
    return [name.rstrip("/") for name in listed if cleanup._made_again(folder, name)]


def _stays(at, name, again):
    """Whether this is not copied: what is made again, the lock and the stop of the old folder, a file that is being written, and the pipes and
    sockets of running programs."""
    file = Path(at, name)
    try:
        kind = file.lstat().st_mode
    except FileNotFoundError:
        return True  # gone meanwhile. Whether that matters is seen when the copy is compared
    return file in again or name.endswith(durable.SUFFIX) or file.parent.as_posix().endswith(LOCAL) and file.suffix in (".lock", ".stop") or not (stat.S_ISREG(kind) or stat.S_ISDIR(kind) or stat.S_ISLNK(kind))


def _listed(folder, again=()):
    """{file or link: (size, when it changed)} of what is copied."""
    found = {}
    for at, folders, files in os.walk(folder):
        folders[:] = [name for name in folders if not _stays(at, name, again)]
        for name in files + [name for name in folders if os.path.islink(os.path.join(at, name))]:
            if not _stays(at, name, again) and (seen := _seen(os.path.join(at, name))):
                found[Path(at, name).relative_to(folder).as_posix()] = seen
    return found


def _seen(file):
    try:
        found = os.lstat(file)
    except FileNotFoundError:
        return None
    return found.st_size, found.st_mtime_ns


def _written(old, before, again):
    """The files that somebody wrote, added or deleted since `before`, without those that a command writes which only looks."""
    now = _listed(old, again)
    return sorted(name for name in before.keys() | now.keys() if before.get(name) != now.get(name) and f"{LOCAL}/" not in name and not name.endswith((PAGE, MOVED)))


def _note(folder, title, words, kind, place, name=MOVED):
    durable.write(folder / name, f"# {title}\n\n{words}\n\n<!-- overlord:{kind} {place} -->\n")


def _copy(old, new, root, again):
    """Copy one folder to a place that this move has for itself from its first file on."""
    if _cut_off(root, new):
        apart.remove(new)
    new.mkdir(parents=True, exist_ok=True)
    try:
        (new / MOVED).open("x").close()  # of two that want this place one gets it
    except FileExistsError:
        raise _taken(root, new) from None
    if any(file.name != MOVED for file in new.iterdir()):
        (new / MOVED).unlink()
        raise _taken(root, new)
    try:
        _note(new, "This copy is not finished", f"The project is still in `{root}`: open that folder in your tool and say resume. This one can go.", "unfinished", root)
    except BaseException:
        (new / MOVED).unlink(missing_ok=True)
        raise
    try:
        shutil.copytree(old, new, symlinks=True, dirs_exist_ok=True, ignore=lambda at, names: [name for name in names if _stays(at, name, again)])
    except shutil.Error as error:
        source, _, why = error.args[0][0]
        raise ValueError(f"Nothing was moved, since {source} cannot be copied: {why}") from None


def _whole(old, new, before, again):
    """Refuse a copy that lacks something. What somebody wrote meanwhile would be lost."""
    there = _listed(new)
    if other := [*_written(old, before, again), *sorted(name for name in before if name not in there and f"{LOCAL}/" not in name)]:
        raise ValueError(f"Nothing was moved, since {old / other[0]} changed while it was copied, or the new disk takes its name for that of another file. End the programs that write in the project, then try again.")


def _started(root):
    """Scratch folders and containers that carry the name of the old place."""
    label = f"overlord.project={cleanup._name(root)}"
    held = [engine for engine in cleanup.engines() if (cleanup._run(root, engine, "ps", "-aq", "--filter", f"label={label}")[0] or "").strip()]
    return [*sorted({str(place.parent) for place in cleanup._scratches(root)}), *(f"the containers of {engine} with the label {label}" for engine in held)]


def _look(root, target, folders):
    """What a move of these folders does: ({folder that is copied: its new place}, what is not copied, {folder: its files}, the answer)."""
    copied = {old: new for old, new in folders.items() if old == root or root not in old.parents}
    for new in copied.values():
        _free(root, new)
    again = {old / name: name for old in folders for name in _made_again(old)}
    only = sorted({name for name in again.values() if cleanup.BUILDS[Path(name).name]})
    before = {old: _listed(old, again) for old in copied}
    size = sum(size for files in before.values() for size, _ in files.values())
    above = next(one for one in (target, *target.parents) if one.exists())
    if shutil.disk_usage(above).free < size:
        raise ValueError(f"There is no room for {cleanup.amount(size)} in {above}.")
    modules, others = [str(new) for old, new in folders.items() if old != root], _started(root)
    return copied, again, before, {
        "moved_to": str(target), "size": cleanup.amount(size), **({"modules": modules} if modules else {}), **({"only_here": only} if only else {}),
        **({"from_before": f"`cleanup` does not find in the new place what was started or tried out before the move: {', '.join(others)}. When nothing works in the old folder any more, remove it by hand."} if others else {})}


def _settle(folders, copied):
    """From here on the new place counts, and the old one leads there. Everything is written already and only gets its name, so a full disk stops nothing."""
    for new in copied.values():
        (new / MOVED).unlink(missing_ok=True)
    for old in folders:
        if (old / READY).exists():
            os.replace(old / READY, old / MOVED)


def move(info, to, *, dry=False):
    """Copy the project of `info` to the folder `to`, and make that the place where it goes on."""
    root, target = _root(info), Path(to).expanduser().resolve()
    if dry:
        return {"status": "Preview", **_look(root, target, _folders(root, target))[-1]}
    with ExitStack() as locks:
        locks.enter_context(_lock(info))  # who waited here for another move sees now that the project is gone
        folders = _folders(root, target)
        for old in folders:
            if old != root and (old / "overlord/agent.md").is_file():
                locks.enter_context(_lock(old / "overlord/tooling/info.md"))
        copied, again, before, result = _look(root, target, folders)
        only = result.get("only_here", ())
        try:
            for old, new in copied.items():
                _copy(old, new, root, again)
            for old, new in folders.items():
                if old != root:  # git writes down on both sides where the other one is
                    admin = target / ".git" / Path(git(old, "rev-parse", "--absolute-git-dir").strip()).resolve().relative_to(root / ".git")
                    durable.write(admin / "gitdir", f"{(new / '.git').as_posix()}\n")
                    durable.write(new / ".git", f"gitdir: {admin.as_posix()}\n")
            left = f" Only {', '.join(only)} did not go along: the project makes that again." if only else ""
            for old, new in folders.items():
                _note(old, "This project moved", f"It is in `{new}` since {datetime.now():%Y-%m-%d %H:%M}, with its handoff and all open work. Nothing is done here any more: open that folder in "
                      f"your tool and say resume. Nothing was deleted here.{left} When everything works there, this folder can go. Only the user decides to go on here after all, and then deletes {MOVED}.",
                      "moved", new, READY)
            for old, new in copied.items():
                _whole(old, new, before[old], again)
        except BaseException as error:
            for new in copied.values():
                if _cut_off(root, new):  # nobody else's
                    apart.remove(new)
            for old in folders:
                (old / READY).unlink(missing_ok=True)
            if isinstance(error, OSError):
                raise ValueError(f"Nothing was moved: {error.strerror or error}{f' ({error.filename})' if error.filename else ''}") from None
            raise
        try:
            _settle(folders, copied)
        except BaseException as error:
            _settle(folders, copied)  # half of it would leave two places, or none
            if not isinstance(error, OSError):
                raise
        late = [str(old / name) for old in copied for name in _written(old, before[old], again)]
    back = cleanup._leads_into(target, root)
    dead = [name for old, new in copied.items() for name in before[old]
            if os.path.islink(old / name) and (old / name).exists() and not (new / name).exists() and not (old / name).resolve().is_relative_to(old)]
    return {"status": "Moved", **result, **({"leads_back": f"{back} is a link into the old folder. Make it again."} if back else {}),
            **({"dead_links": f"{', '.join(dead[:5])} led out of the project from where it was, and leads nowhere now. Make it again."} if dead else {}),
            **({"written_late": f"Somebody still wrote {', '.join(late[:5])} in the old folder. Bring that over by hand."} if late else {}),
            "next_action": f"The project goes on in {target}, and nothing more is written here. Tell the user to open that folder in their tool and say resume, and that the old one can go when everything works there."
                           + (f" There, install first what did not go along: {', '.join(only)}." if only else "")}
