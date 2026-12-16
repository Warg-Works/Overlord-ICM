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


def git(root, *args, env=None):
    """What a read-only git command prints, or None when it fails or git is missing."""
    try:
        done = subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
                              env={**os.environ, **env} if env else None)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode("utf-8", errors="replace") if done.returncode == 0 else None


def source_tree(root):
    """Git's name for the code as it is now, with changes nobody committed yet, or "" without git. Leaves the index alone.

    Overlord's records and Markdown are left out: they change after the code is finished.
    """
    index = (git(root, "rev-parse", "--git-path", "index") or "").strip()
    if not index:
        return ""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "index"
        if (Path(root) / index).is_file():
            shutil.copyfile(Path(root) / index, copy)  # git then only reads the files that changed
        env = {"GIT_INDEX_FILE": str(copy)}
        if git(root, "add", "-A", "--", ".", env=env) is None:
            return ""
        if git(root, "rm", "-r", "-f", "-q", "--cached", "--ignore-unmatch", "--", "overlord", "*.md", "*.pyc", env=env) is None:
            return ""
        return (git(root, "write-tree", env=env) or "").strip()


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
