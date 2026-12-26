#!/usr/bin/env python3
"""The project's pipeline: its check steps in order, fast first, from overlord/_config/pipeline.json.

    pipeline.py            runs each step whose inputs changed since it last passed; stops at the first failure
    pipeline.py --ci       runs every step, also those that passed before; for a project that calls it from a workflow of its own

A step: {"name": "unit", "command": ["python3", "-m", "unittest"], "inputs": ["src", "tests"], "when": "milestone"}. Inputs are files
or folders. A step has no time limit but its own `"timeout": SECONDS`; without one it is stopped when it writes nothing for a long time,
like every check (overlord/_config/checks.json). `when` is "module" for quick steps that run no tests (lint, type check, build, audit of dependencies): every module gate
runs those. Test steps stay at "milestone", the default: the whole pipeline runs at the tidying up (3.8) and in Stage 4.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # no __pycache__ in the project

import apart  # noqa: E402
import batch  # noqa: E402
import durable  # noqa: E402
import private  # noqa: E402
import project_files  # noqa: E402

CONFIG = "overlord/_config/pipeline.json"
STATE = "overlord/docs/pipeline-state.json"  # what passed last, on this computer only
SKIP = {".git", "node_modules", "__pycache__", "target", "dist", "build", "venv", ".venv"}


def steps(root):
    """The steps of the project's pipeline, or [] without one. A step that is not well formed stops it with ValueError."""
    file = Path(root) / CONFIG
    if not file.is_file():
        return []
    found = json.loads(file.read_text(encoding="utf-8")).get("steps", [])
    for step in found:
        if not (isinstance(step.get("name"), str) and isinstance(step.get("command"), list) and step["command"]
                and all(isinstance(a, str) and a for a in step["command"])):
            raise ValueError(f"{CONFIG}: each step needs a name and its command as a list of words, such as [\"npm\", \"test\"].")
        if step.get("when", "milestone") not in ("module", "milestone"):
            raise ValueError(f"{CONFIG}: “when” of {step['name']} is module or milestone.")
    return found


def whole(root):
    """Whether the pipeline has steps for the end of a milestone. Then it is the whole suite."""
    return any(step.get("when") != "module" for step in steps(root))


def _argv(command):
    """On Windows a bare python3 can be the Store stub, and npm starts only by its .cmd: run what is meant."""
    if os.name != "nt":
        return command
    if command[0] in ("python3", "python"):
        return [sys.executable, *command[1:]]
    found = shutil.which(command[0])
    return [found, *command[1:]] if found and found.lower().endswith((".cmd", ".bat")) else command


def _digest(root, inputs):
    """One hash over the input files of a step, with CRLF read as LF. Without inputs these are all files of the project. Its records count for nothing."""
    total, record = hashlib.sha256(), project_files.records(root)
    for name in sorted(inputs or project_files.project_files(root, project_files.is_overlord(root))):
        place = Path(root) / name
        files = [place] if place.is_file() else sorted(p for p in place.rglob("*") if p.is_file() and not SKIP & set(p.relative_to(root).parts)) \
            if place.is_dir() else []
        for file in files:
            if (file != place or not inputs) and record(file.relative_to(root).as_posix()):
                continue
            data = file.read_bytes()
            total.update(file.relative_to(root).as_posix().encode() + b"\0" + data.replace(b"\r\n", b"\n") + b"\0")
    return total.hexdigest()


def _tail(output):
    """The last lines that a step wrote."""
    output.seek(max(0, output.seek(0, os.SEEK_END) - 20000))
    text = private.clean(output.read().decode("utf-8", errors="replace").replace("\r\n", "\n"))
    return "\n".join(text.strip().split("\n")[-15:])[-1500:]


def run(root, ci=False, when=None, say=None, again=""):
    """Run the steps in order, with `when="module"` only the module steps. Each result is passed, failed (with the end of its output)
    or unchanged (it passed with these inputs before). Stops at the first failure. `say` hears how far a step is that runs in batches.
    `again` names the milestone that ends: after a repair a step then runs only the test files that failed in its last run for it, and one that passed before the failure does not run again."""
    root = Path(root)
    state_file = root / STATE
    state = {} if ci or not state_file.is_file() else json.loads(state_file.read_text(encoding="utf-8"))
    done, passed = [], True
    for step in steps(root):
        if when == "module" and step.get("when", "milestone") != "module":
            continue
        name = private.clean(step["name"])
        digest = _digest(root, step.get("inputs")) + " " + hashlib.sha256(json.dumps(step["command"]).encode()).hexdigest()[:16]  # a new command runs again
        if not ci and (state.get(name) == digest or again and state.get(f"{name} passed") == again and step.get("when") != "module"):
            done.append({"name": step["name"], "result": "unchanged"})
            state.update({f"{name} passed": again} if again else {})
            continue
        started, failed = time.time(), []
        with tempfile.TemporaryFile(dir=apart.parent()) as output:
            try:
                own, why = step.get("timeout"), ""
                silent = project_files.silence(root) if own is None else None
                if parts := batch.split(root, root, step["command"], silent=silent, starts=_argv):
                    last = state.get(f"{name} failed", {})
                    left = [f for f in last.get("files", []) if (root / f).is_file()] if again and last.get("again") == again else []
                    done_ = batch.run(root, root, _argv(parts[0]), left or parts[1], output, own, silent, say=say and (lambda text, name=name: say(f"{name}: {text}")))
                    code, failed = done_.code, done_.failed
                else:
                    with batch.room(root) as jobs:
                        code = project_files.run(_argv(step["command"]), root, own, output, silent, jobs=jobs)
            except project_files.Silent as error:
                code, why = None, str(error)
            except subprocess.TimeoutExpired as error:
                code, why = None, f"timed out after {error.timeout} seconds"
            except OSError as error:
                code, why = None, str(error)
            ok = code == 0
            tail = "" if ok else _tail(output)
        done.append({"name": step["name"], "result": "passed" if ok else "failed", "seconds": round(time.time() - started),
                     **({"error": why} if why else {}), **({"output": tail} if tail else {})})
        state.pop(f"{name} failed", None)
        if ok:
            state.update({name: digest, **({f"{name} passed": again} if again else {})})
        else:
            state.pop(name, None)
            state.update({f"{name} failed": {"again": again, "files": failed}} if again and failed else {})
            passed = False
            break
    if passed and not when:  # the next change needs all of them again
        state = {key: value for key, value in state.items() if not key.endswith(" passed")}
    if not ci and (state_file.parent.is_dir()):
        durable.write(state_file, json.dumps(state, indent=1))
    return {"passed": passed, "steps": done}


def main(argv):
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if unknown := set(argv) - {"--ci"}:
        print(json.dumps({"error": f"pipeline.py does not know {', '.join(sorted(unknown))}."}))
        return 1
    root = Path(__file__).resolve().parents[2]
    project_files.end_with_me()
    try:
        result = run(root, ci="--ci" in argv, say=batch.printer())
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    sys.exit(main(sys.argv[1:]))
