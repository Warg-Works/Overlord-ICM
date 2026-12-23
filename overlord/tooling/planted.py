"""Plants bugs one at a time and runs the tests on each. A bug that no test notices shows what is not tested.

The original files are kept beside the project lock. Should a run be killed, the next Overlord command puts them back.
"""
import base64
import json
from pathlib import Path
import subprocess
import tempfile
import time

import durable
from project_files import Silent, run

EXAMPLE = '[{"file": "src/price.py", "old": "total > limit", "new": "total >= limit", "name": "limit included"}]'


def _bugs(root, source, allowed):
    """[(name, path, original bytes, bytes with the bug)] from a JSON list. Refuses the list before anything is changed."""
    try:
        listed = json.loads((root / source).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot read the bugs in {source}: {error}") from None
    if not isinstance(listed, list) or not listed or not all(
            isinstance(b, dict) and all(isinstance(b.get(k), str) for k in ("file", "old", "new")) and b["old"] != b["new"] for b in listed):
        raise ValueError(f"Give the bugs as a JSON list such as {EXAMPLE}")
    found = []
    for number, bug in enumerate(listed, 1):
        name = allowed([bug["file"]])[0]
        raw = (root / name).read_bytes()
        windows = b"\r\n" in raw
        old, new = (text.replace("\r\n", "\n").replace("\n", "\r\n" if windows else "\n").encode("utf-8") for text in (bug["old"], bug["new"]))
        if raw.count(old) != 1:
            raise ValueError(f"Bug {number}: the old text is {raw.count(old)} times in {name}. It must be there exactly once.")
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
    return [left["path"]] if found else []


def _last_lines(output):
    size = output.tell()
    output.seek(max(0, size - 4000))
    lines = [line.strip() for line in output.read().decode("utf-8", errors="replace").splitlines() if line.strip()]
    return "\n".join(line[:200] for line in lines[-3:])


def plant(root, source, command, cwd, seconds, note, allowed, silent=None, jobs=1):
    """Run `command` without a bug, then once with each. It has to fail every time there is one. `seconds`, `silent` and `jobs` as in `run`, the first two for the first one."""
    bugs = _bugs(root, source, allowed)
    caught, survived = [], []
    started = time.monotonic()
    with tempfile.TemporaryFile() as output:
        try:
            code = run(command, cwd, seconds, output, silent, jobs=jobs)
        except Silent as stop:
            raise ValueError(f"The tests were stopped without any bug: the run {stop}.\n{_last_lines(output)}") from None
        except subprocess.TimeoutExpired:
            raise ValueError(f"The tests need more than {seconds} seconds without any bug. Pass a longer --timeout.") from None
        if code:
            raise ValueError(f"The tests must pass before bugs are planted:\n{_last_lines(output)}")
    limit = int((time.monotonic() - started) * 3) + 30  # a bug can make a program run forever, and write all the time
    limit = min(seconds, limit) if seconds else limit
    for name, path, original, planted in bugs:
        durable.write(note, json.dumps({"path": path.relative_to(root).as_posix(), **{k: base64.b64encode(v).decode("ascii") for k, v in (("original", original), ("planted", planted))}}))
        try:
            _write(path, planted)
            with tempfile.TemporaryFile() as output:
                try:
                    code = run(command, cwd, limit, output, jobs=jobs)
                    end = _last_lines(output)
                except subprocess.TimeoutExpired:
                    code, end = 1, f"stopped after {limit} seconds"
        finally:
            _write(path, original)
            note.unlink()
        if code:
            caught.append({"bug": name, "end": end})
        else:
            survived.append(name)
    return {"caught": caught, "survived": survived}
