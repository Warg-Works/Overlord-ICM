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
from project_files import git


def _folders(root, target):
    """{folder: its new place} for the project and the folders of its modules, which are worktrees of git."""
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


def _free(root, place):
    """Refuse a new place where something is that this move did not leave there itself."""
    if place == root or root in place.parents:
        raise ValueError(f"{place} is the project's own folder, or inside of it.")
    if place.exists() and not _cut_off(root, place) and not (place.is_dir() and not any(place.iterdir())):
        raise ValueError(f"{place} is there already, and nothing is replaced. Name a folder that is not there yet, such as {place / root.name}.")


def _made_again(folder):
    """What the project makes again, such as node_modules. It often holds the path of its folder, and would lead back to the old one."""
    listed = (git(folder, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z") or "").split("\0")
    return [name.rstrip("/") for name in listed if cleanup._made_again(folder, name)]


def _stays(at, name, again):
    """Whether this is not copied: what is made again, the lock and the stop of the old folder, and the pipes and sockets of running programs."""
    file = Path(at, name)
    kind = file.lstat().st_mode
    return file in again or file.parent.as_posix().endswith(LOCAL) and file.suffix in (".lock", ".stop") or not (stat.S_ISREG(kind) or stat.S_ISDIR(kind) or stat.S_ISLNK(kind))


def _listed(folder, again=()):
    """{file: (size, when it changed)} of what is copied."""
    found = {}
    for at, folders, files in os.walk(folder):
        folders[:] = [name for name in folders if not _stays(at, name, again)]
        for name in files:
            if not _stays(at, name, again):
                seen = os.lstat(os.path.join(at, name))
                found[Path(at, name).relative_to(folder).as_posix()] = seen.st_size, seen.st_mtime_ns
    return found


def _note(folder, title, words, kind, place):
    durable.write(folder / MOVED, f"# {title}\n\n{words}\n\n<!-- overlord:{kind} {place} -->\n")


def _copy(old, new, root, again):
    """Copy one folder. A file that somebody wrote meanwhile would be lost."""
    if _cut_off(root, new):
        apart.remove(new)
    before = _listed(old, again)
    new.mkdir(parents=True, exist_ok=True)
    _note(new, "This copy is not finished", f"The project is still in `{root}`: open that folder in your tool and say resume. This one can go.", "unfinished", root)
    try:
        shutil.copytree(old, new, symlinks=True, dirs_exist_ok=True, ignore=lambda at, names: [name for name in names if _stays(at, name, again)])
    except shutil.Error as error:
        source, _, why = error.args[0][0]
        raise ValueError(f"Nothing was moved, since {source} cannot be copied: {why}") from None
    after, there = _listed(old, again), _listed(new)
    if other := sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name) or name not in there):
        raise ValueError(f"Nothing was moved, since {old / other[0]} changed while it was copied, or the new disk takes its name for that of another file. End the programs that write in the project, then try again.")


def move(info, to, *, dry=False):
    """Copy the project of `info` to the folder `to`, and make that the place where it goes on."""
    root, target = _root(info), Path(to).expanduser().resolve()
    folders = _folders(root, target)
    copied = {old: new for old, new in folders.items() if old == root or root not in old.parents}
    for new in copied.values():
        _free(root, new)
    again = {old / name: name for old in folders for name in _made_again(old)}
    only = sorted({name for name in again.values() if cleanup.BUILDS[Path(name).name]})
    size = sum(size for old in copied for size, _ in _listed(old, again).values())
    above = next(one for one in (target, *target.parents) if one.exists())
    if shutil.disk_usage(above).free < size:
        raise ValueError(f"There is no room for {cleanup.amount(size)} in {above}.")
    result = {"moved_to": str(target), "size": cleanup.amount(size), **({"modules": [str(new) for old, new in folders.items() if old != root]} if folders.keys() - {root} else {}),
              **({"only_here": only} if only else {})}
    if dry:
        return {"status": "Preview", **result}
    made = []
    with ExitStack() as locks:
        for old in folders:
            if (old / "overlord/agent.md").is_file():
                locks.enter_context(_lock(old / "overlord/tooling/info.md"))
        try:
            for old, new in copied.items():
                made.append(new)
                _copy(old, new, root, again)
            for old, new in folders.items():
                if old != root:  # git writes down on both sides where the other one is
                    admin = target / ".git" / Path(git(old, "rev-parse", "--absolute-git-dir").strip()).resolve().relative_to(root / ".git")
                    (admin / "gitdir").write_text(f"{(new / '.git').as_posix()}\n", encoding="utf-8", newline="\n")
                    (new / ".git").write_text(f"gitdir: {admin.as_posix()}\n", encoding="utf-8", newline="\n")
            for new in copied.values():
                (new / MOVED).unlink()
            left = f" Only {', '.join(only)} did not go along: the project makes that again." if only else ""
            for old, new in folders.items():
                _note(old, "This project moved", f"It is in `{new}` since {datetime.now():%Y-%m-%d %H:%M}, with its handoff and all open work. Nothing is done here any more: open that folder in "
                      f"your tool and say resume. Nothing was deleted here.{left} When everything works there, this folder can go. Only the user decides to go on here after all, and then deletes {MOVED}.",
                      "moved", new)
        except BaseException:
            for new in made:
                apart.remove(new)
            for old in folders:
                (old / MOVED).unlink(missing_ok=True)
            raise
    back = cleanup._leads_into(target, root)
    return {"status": "Moved", **result, **({"leads_back": f"{back} is a link into the old folder. Make it again."} if back else {}),
            "next_action": f"The project goes on in {target}, and nothing more is written here. Tell the user to open that folder in their tool and say resume, and that the old one can go when everything works there."
                           + (f" There, install first what did not go along: {', '.join(only)}." if only else "")}
