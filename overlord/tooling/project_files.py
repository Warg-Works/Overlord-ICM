"""Which files belong to the project. Checks and component maps both ask this."""
import os
from pathlib import Path
import subprocess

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
