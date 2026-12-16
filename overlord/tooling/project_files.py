"""Which files belong to the project. Checks and component maps both ask this."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

# Never part of a check, deliverable or map, and what a walk skips where git cannot say what belongs to it.
WORKFLOW_ROOTS = {"overlord", ".git", ".opencode", ".agents", ".claude"}
BUILD_FOLDERS = {"target", "node_modules", "__pycache__", "dist", "build", "venv", "env"}


def git(root, *args):
    """What a read-only git command prints, or None when it fails or git is missing."""
    try:
        done = subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode("utf-8", errors="replace") if done.returncode == 0 else None


def _is_code(name):
    """Not one of Overlord's or a tool's own files, nor a page: those change after the code is finished."""
    return name.split("/")[0] not in WORKFLOW_ROOTS and not name.endswith((".md", ".pyc", "/"))


def source_tree(root):
    """Git's name for the project's code as it is now, with changes nobody committed yet. Leaves the index alone.

    "" without git, None when git could not read it.
    """
    places = (git(root, "rev-parse", "--show-toplevel", "--git-path", "index", "--show-prefix") or "").splitlines()
    if len(places) < 2:
        return ""
    top, index, prefix = Path(places[0]), Path(root) / places[1], (places[2:] or [""])[0]
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "index"
        env = {**os.environ, "GIT_INDEX_FILE": str(copy)}

        def ask(cwd, *args, names=(), **more):
            return subprocess.run(["git", *args], cwd=cwd, env={**env, **more}, input="\0".join(names).encode("utf-8", "surrogateescape"),
                                  capture_output=True, timeout=120)

        def listed(cwd, *args):
            return [n for n in ask(cwd, "ls-files", "-z", *args).stdout.decode("utf-8", "surrogateescape").split("\0") if n]

        try:
            if index.is_file():
                shutil.copyfile(index, copy)  # git then only reads the files that changed
            if ask(root, "add", "-A", "--ignore-errors", "--", ".").returncode:
                # One file that git cannot take, or a repository inside this one, must not hide the others.
                ask(root, "add", "-A", "--ignore-errors", "--pathspec-from-file=-", "--pathspec-file-nul", GIT_LITERAL_PATHSPECS="1",
                    names=[n for n in listed(root, "--cached", "--others", "--exclude-standard") if _is_code(n)])
            others = [n for n in listed(top) if not (n.startswith(prefix) and _is_code(n[len(prefix):]))]
            if others and ask(top, "update-index", "--force-remove", "-z", "--stdin", names=others).returncode:
                return None
            done = ask(top, "write-tree")
        except (OSError, subprocess.TimeoutExpired):
            return None
        return done.stdout.decode().strip() or None


def run(command, cwd, seconds, output):
    """Exit code of a command that writes to the file `output`. At the time limit everything it started ends too."""
    process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                               start_new_session=os.name != "nt")
    try:
        return process.wait(seconds)
    except BaseException:
        # Build tools run tests in processes of their own, which would go on and hold their files.
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, stdin=subprocess.DEVNULL)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.kill()
        process.wait()
        raise


def project_files(root):
    """Every file of the project: what git tracks or would track, or a walk without build and hidden folders."""
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed:
        names = [n for n in listed.split("\0") if n and "__pycache__" not in n and (root / n).is_file()]
    else:
        names = []
        for folder, folders, files in os.walk(root):
            folders[:] = [f for f in folders if not f.startswith(".") and f not in BUILD_FOLDERS]
            names += [(Path(folder) / f).relative_to(root).as_posix() for f in files]
    return sorted(n for n in set(names) if n.partition("/")[0] not in WORKFLOW_ROOTS)
