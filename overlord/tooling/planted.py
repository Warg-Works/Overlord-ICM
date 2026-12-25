"""Mutation testing: makes small temporary changes one at a time and runs the tests on each. A change that no test notices shows what is not tested.

The original files are kept beside the project lock. Should a run be killed, the next Overlord command puts them back.
"""
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

import durable
from project_files import Silent, run

EXAMPLE = '[{"file": "src/price.py", "old": "total > limit", "new": "total >= limit", "name": "limit included"}]'

LONG = 10  # seconds that the tests take before it pays to find out which of them are closest to a change


def _bugs(root, source, allowed):
    """[(name, path, original bytes, changed bytes)] from a JSON list. Refuses the list before anything is changed."""
    try:
        listed = json.loads((root / source).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot read the changes in {source}: {error}") from None
    if not isinstance(listed, list) or not listed or not all(
            isinstance(b, dict) and all(isinstance(b.get(k), str) for k in ("file", "old", "new")) and b["old"] != b["new"] for b in listed):
        raise ValueError(f"Give the changes as a JSON list such as {EXAMPLE}")
    found = []
    for number, bug in enumerate(listed, 1):
        name = allowed([bug["file"]])[0]
        raw = (root / name).read_bytes()
        windows = b"\r\n" in raw
        old, new = (text.replace("\r\n", "\n").replace("\n", "\r\n" if windows else "\n").encode("utf-8") for text in (bug["old"], bug["new"]))
        if raw.count(old) != 1:
            raise ValueError(f"Change {number}: the old text is {raw.count(old)} times in {name}. It must be there exactly once.")
        found.append((str(bug.get("name") or f"{name}: {bug['new'].strip()[:60]}"), root / name, raw, raw.replace(old, new)))
    return found


def _write(path, data):
    """Write in a later second than the last change. Build tools and Python compare whole seconds, and would go on with
    what they made from the file before."""
    while int(time.time()) <= int(path.stat().st_mtime):
        time.sleep(0.05)
    durable.write(path, data)


def restore(note, root):
    """Put back what a killed run left behind in this folder, which can be a copy of the one it ran in. Returns the files that were restored."""
    if not note.is_file():
        return []
    try:
        left = json.loads(note.read_text(encoding="utf-8"))
        path, original, planted = root / left["path"], *(base64.b64decode(left[k]) for k in ("original", "planted"))
    except (ValueError, KeyError):
        note.unlink()  # killed while writing the note, so before the file was changed
        return []
    found = path.is_file() and path.read_bytes() == planted
    if found:
        _write(path, original)
    note.unlink()
    return [Path(os.path.relpath(path, root)).as_posix()] if found else []  # before v0.20 the note had the whole path


def _last_lines(output):
    size = output.tell()
    output.seek(max(0, size - 4000))
    lines = [line.strip() for line in output.read().decode("utf-8", errors="replace").splitlines() if line.strip()]
    return "\n".join(line[:200] for line in lines[-3:])


def plant(root, source, command, cwd, seconds, note, allowed, silent=None, jobs=1, parts=None, closest=None, entry="change"):
    """Run `command` without a change, then with each. It has to fail every time there is one. `entry`: what a change is called in the answer. `seconds`, `silent` and `jobs` as in `run`, the first two for the first one.
    `parts`: the command without its test files, and these. With `closest(files)`, {file: its closest tests}, those run first, and all only when they notice nothing."""
    bugs = _bugs(root, source, allowed)
    caught, survived, alone = [], [], {}

    def ends(words, most):
        """(exit code, last lines) of a run that may take so many seconds."""
        with tempfile.TemporaryFile() as output:
            try:
                return run(words, cwd, most, output, jobs=jobs), _last_lines(output)
            except subprocess.TimeoutExpired:
                return 1, f"stopped after {most} seconds"
    for whole in [[*parts[0], *parts[1]], command] if parts else [command]:  # the first can fail where the project's own command passes
        started = time.monotonic()
        with tempfile.TemporaryFile() as output:
            try:
                code = run(whole, cwd, seconds, output, silent, jobs=jobs)
            except Silent as stop:
                raise ValueError(f"The tests were stopped before anything was changed: the run {stop}.\n{_last_lines(output)}") from None
            except subprocess.TimeoutExpired:
                raise ValueError(f"The tests need more than {seconds} seconds before anything is changed. Pass a longer --timeout.") from None
            end = _last_lines(output)
        if not code:
            break
    if code:
        raise ValueError(f"The tests must pass before anything is changed:\n{end}")
    took = time.monotonic() - started
    near = closest([path.relative_to(root).as_posix() for _, path, *_ in bugs]) if parts and took >= LONG else {}
    limit = int(took * 3) + 30  # a change can make a program run forever, and write all the time
    limit = min(seconds, limit) if seconds else limit
    for name, path, original, planted in bugs:
        first = {(root / test).resolve() for test in near.get(path.relative_to(root).as_posix(), ())}
        files = tuple(f for f in parts[1] if (cwd / f).resolve() in first) if first else ()
        if files and files not in alone:  # a file that runs no test, or needs the others, fails without a change as well
            alone[files] = len(files) < len(parts[1]) and not ends([*parts[0], *files], limit)[0]
        durable.write(note, json.dumps({"path": path.relative_to(root).as_posix(), **{k: base64.b64encode(v).decode("ascii") for k, v in (("original", original), ("planted", planted))}}))
        try:
            _write(path, planted)
            for words in [*([[*parts[0], *files]] if alone.get(files) else []), whole]:
                code, end = ends(words, limit)
                if code:
                    break
        finally:
            _write(path, original)
            note.unlink()
        if code:
            caught.append({entry: name, "end": end})
        else:
            survived.append(name)
    return {"caught": caught, "survived": survived}
