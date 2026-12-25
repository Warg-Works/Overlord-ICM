"""Writes that survive a power cut, and the records that did not survive one.

Every file that Overlord writes goes through `write`: a temporary file beside it, on the disk, then put in its place. A cut leaves the
old file or the new one, never an empty or half one. `damaged` names a record that is wiped or cut off anyway, with the way back from git.
"""
import json
import os
from pathlib import Path
import re
import tempfile
import time

from project_files import git

SUFFIX = ".overlord-tmp"
# What Overlord keeps: the cursor, the graph, the settings and the records. The pages and lists are made again by themselves.
KEPT = ("overlord/tooling/info.md", "overlord/tooling/graph.md")
PLACES = ("overlord/_config", "overlord/docs")
MADE = ("overlord/docs/map", "overlord/docs/pictures", "overlord/docs/affected")
TEXT = (".md", ".json", ".jsonc", ".txt")


def write(path, data):
    """Put `data` (text or bytes) into the file at once. The file keeps its permissions. A file that holds these bytes already is left alone."""
    path = Path(path)
    data = data.encode("utf-8") if isinstance(data, str) else data
    try:
        if path.stat().st_size == len(data) and path.read_bytes() == data:
            return
    except OSError:
        pass
    try:
        mode = path.stat().st_mode & 0o7777
    except FileNotFoundError:
        mask = os.umask(0o022)  # what a new file gets: the temporary one is for its owner only
        os.umask(mask)
        mode = 0o666 & ~mask
    handle = tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=SUFFIX, delete=False)
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
        put(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def put(ready, path):
    """Give a file that is written already the name under which it counts."""
    for attempt in range(60):
        try:
            os.replace(ready, path)
            break
        except PermissionError:  # Windows refuses while another process reads the file
            if os.name != "nt" or attempt == 59:
                raise
            time.sleep(0.05)
    if os.name != "nt":  # the new name is on the disk too
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def claim(path):
    """Make this file, empty, and say whether it was not there: of two that try at the same time one gets it."""
    try:
        path.open("x").close()
    except FileExistsError:
        return False
    return True


def append(path, text):
    """Add text at the end of the file, which is made when it is missing."""
    path = Path(path)
    write(path, (path.read_bytes() if path.is_file() else b"") + text.encode("utf-8"))


def tidy(root, age=60):
    """Remove the temporary files that a cut left in overlord/. Younger ones may belong to a write of this moment."""
    for left in (Path(root) / "overlord").rglob(f"*{SUFFIX}"):
        try:
            if time.time() - left.stat().st_mtime > age:
                left.unlink()
        except OSError:
            pass


def _records(root):
    root = Path(root)
    found = [root / name for name in KEPT] + [root / "docs" / name for name in ("specification.md", "style-guide.md")]
    for place in PLACES:
        found += sorted(f for f in (root / place).rglob("*") if f.suffix in TEXT and not any(f.is_relative_to(root / m) for m in MADE))
    found += sorted(f for f in (root / "docs/specification/decisions").glob("D-*.md") if f.stem[2:].isdigit())
    return [f for f in found if f.is_file() and not f.is_symlink()]


def _problem(data, before):
    """What is wrong with a record, or "". `before` gives its text in the last commit, or None, and is asked only when needed."""
    if b"\0" in data:
        return "holds only null bytes" if not data.strip(b"\0") else "holds null bytes"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "is no text any more"
    if text.endswith("\n"):
        return ""
    if not text:
        return "is empty" if before() else ""
    last = text.rsplit("\n", 1)[-1]
    if "<!--" in last and "-->" not in last:
        return "is cut off"
    old = (before() or "").replace("\r\n", "\n")
    return "is cut off" if len(old) > len(text) and old.startswith(text.replace("\r\n", "\n")) else ""


def damaged(root, names=None):
    """[{file, problem, restore}] for the records that a power cut or a crash broke. `restore` is missing when no commit holds the file."""
    root = Path(root)
    found = []
    for file in [root / n for n in names] if names is not None else _records(root):
        name = file.relative_to(root).as_posix()
        try:
            data = file.read_bytes()
        except OSError:
            continue
        problem = _problem(data, lambda: git(root, "show", f"HEAD:./{name}"))
        if not problem and file.suffix == ".json" and data.strip():
            try:
                json.loads(data)
            except ValueError:
                problem = "is cut off: no valid JSON"
        if problem:
            committed = git(root, "cat-file", "-e", f"HEAD:./{name}") is not None
            if committed and file.parent.name == "decisions" and not re.search(r"^#[ \t]+D-\d", git(root, "show", f"HEAD:./{name}") or "", re.M):
                continue  # a file of the project's own
            found.append({"file": name, "problem": problem, **({"restore": f"git restore --source=HEAD -- {name}"} if committed else {})})
    return found


def advice(found):
    """What to tell the user about damaged records."""
    said = []
    for one in found:
        if "restore" in one:
            said.append(f"{one['file']} {one['problem']}, most likely from a power cut while it was written. Get the last committed one back with "
                        f"`{one['restore']}`; what was written after that commit is lost and has to be done again.")
        else:
            said.append(f"{one['file']} {one['problem']}, and no commit holds it. Take it from a backup, or write it again.")
    return " ".join(said)
