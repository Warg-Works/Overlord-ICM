#!/usr/bin/env python3
"""The project's pipeline: its check steps in order, fast first, from overlord/_config/pipeline.json.

    pipeline.py            runs each step whose inputs changed since it last passed; stops at the first failure
    pipeline.py --ci       runs every step, as the server does; exits 1 when one fails
    pipeline.py --github   writes .github/workflows/overlord-pipeline.yml, which runs it on every push and pull request

A step: {"name": "unit", "command": ["python3", "-m", "unittest"], "inputs": ["src", "tests"], "when": "milestone"}. Inputs are files
or folders. `when` is "module" for quick steps that run no tests (lint, type check, build, audit of dependencies): every module gate
runs those. Test steps stay at "milestone", the default: the whole pipeline runs at the tidying up (3.8), in Stage 4 and on the server.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True  # no __pycache__ in the project

import durable  # noqa: E402
import private  # noqa: E402

CONFIG = "overlord/_config/pipeline.json"
STATE = "overlord/docs/pipeline-state.json"  # what passed last, on this computer only
WORKFLOW = ".github/workflows/overlord-pipeline.yml"
SKIP = {".git", "node_modules", "__pycache__", "target", "dist", "build", "venv", ".venv"}
LIMIT = 1800  # seconds for one step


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


def _argv(command):
    """On Windows a bare python3 can be the Store stub, and npm starts only by its .cmd: run what is meant."""
    if os.name != "nt":
        return command
    if command[0] in ("python3", "python"):
        return [sys.executable, *command[1:]]
    found = shutil.which(command[0])
    return [found, *command[1:]] if found and found.lower().endswith((".cmd", ".bat")) else command


def _digest(root, inputs):
    """One hash over the input files of a step, with CRLF read as LF."""
    total = hashlib.sha256()
    for name in sorted(inputs or ["."]):
        place = Path(root) / name
        files = [place] if place.is_file() else sorted(p for p in place.rglob("*") if p.is_file() and not SKIP & set(p.relative_to(root).parts)) \
            if place.is_dir() else []
        for file in files:
            data = file.read_bytes()
            total.update(file.relative_to(root).as_posix().encode() + b"\0" + data.replace(b"\r\n", b"\n") + b"\0")
    return total.hexdigest()


def run(root, ci=False, when=None):
    """Run the steps in order, with `when="module"` only the module steps. Each result is passed, failed or unchanged (it passed with
    these inputs before). Stops at the first failure."""
    root = Path(root)
    state_file = root / STATE
    state = {} if ci or not state_file.is_file() else json.loads(state_file.read_text(encoding="utf-8"))
    done, passed = [], True
    for step in steps(root):
        if when == "module" and step.get("when", "milestone") != "module":
            continue
        name = private.clean(step["name"])
        digest = _digest(root, step.get("inputs")) + " " + hashlib.sha256(json.dumps(step["command"]).encode()).hexdigest()[:16]  # a new command runs again
        if not ci and state.get(name) == digest:
            done.append({"name": step["name"], "result": "unchanged"})
            continue
        started = time.time()
        try:
            code = subprocess.run(_argv(step["command"]), cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=step.get("timeout", LIMIT)).returncode
        except (OSError, subprocess.TimeoutExpired) as error:
            code, why = None, str(error)
        else:
            why = ""
        ok = code == 0
        done.append({"name": step["name"], "result": "passed" if ok else "failed", "seconds": round(time.time() - started), **({"error": why} if why else {})})
        if ok:
            state[name] = digest
        else:
            state.pop(name, None)
            passed = False
            break
    if not ci and (state_file.parent.is_dir()):
        durable.write(state_file, json.dumps(state, indent=1))
    return {"passed": passed, "steps": done}


def github(root):
    """Write the GitHub Actions workflow that runs the same pipeline. Returns its path. Toolchains other than Python go in where it says."""
    file = Path(root) / WORKFLOW
    file.parent.mkdir(parents=True, exist_ok=True)
    durable.write(file, """# Written by overlord/tooling/pipeline.py --github: the steps in overlord/_config/pipeline.json, unchanged.
name: pipeline
on:
  push:
  pull_request:
jobs:
  pipeline:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      # Add the setup of other toolchains that the steps use here, such as actions/setup-node.
      - run: python3 overlord/tooling/pipeline.py --ci
""")
    return WORKFLOW


def main(argv):
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    root = Path(__file__).resolve().parents[2]
    try:
        if "--github" in argv:
            print(json.dumps({"written": github(root)}))
            return 0
        result = run(root, ci="--ci" in argv)
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    sys.exit(main(sys.argv[1:]))
