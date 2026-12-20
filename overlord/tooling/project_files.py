"""Which files belong to the project. Checks and component maps both ask this."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile

# Never part of a check, deliverable or map, and what a walk skips where git cannot say what belongs to it.
WORKFLOW_ROOTS = {"overlord", ".git", ".opencode", ".agents", ".claude"}
BUILD_FOLDERS = {"target", "node_modules", "__pycache__", "dist", "build", "venv", "env"}


def pattern(value):
    """A path pattern as a regular expression: `*` and `?` stay in one folder, `**` crosses folders."""
    parts = re.split(r"(\*\*/|\*\*|\*|\?|\[[^]]+\])", value)
    special = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(p.replace("[!", "[^") if p.startswith("[") and n % 2 else special.get(p, re.escape(p))
                              for n, p in enumerate(parts)) + r"\Z")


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


def _listed(root, *args, env=None):
    done = subprocess.run(["git", *args, "-z"], cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    return [n for n in done.stdout.decode("utf-8", "surrogateescape").split("\0") if n]


def _open_files(root, env=None):
    """Code that differs from the index: changed, deleted or not in git yet."""
    names = _listed(root, "diff-files", "--name-only", "--relative", env=env) + _listed(root, "ls-files", "--others", "--exclude-standard", env=env)
    return [n for n in names if _is_code(n)]


def content_hash(path):
    """SHA-256 of a file. Text hashes with CRLF read as LF, so one commit hashes alike on every platform."""
    data = Path(path).read_bytes()
    if b"\0" not in data[:8192]:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def _content(root, name):
    path = Path(root) / name
    try:
        if path.is_symlink():
            return os.readlink(path)
        if path.is_dir():  # a submodule: its commit, and what is in its files now
            return f"{(git(path, 'rev-parse', 'HEAD') or '').strip()} {code_state(path)}"
        return content_hash(path)
    except FileNotFoundError:
        return ""
    except OSError:
        return "unreadable"


def code_state(root):
    """A short name for the project's code as it is now, with changes nobody committed yet. "" where git does not know the project.

    It reads the files itself, so it needs no access to write, and the settings of git for line ends change nothing.
    """
    try:
        names = {n for n in _listed(root, "ls-files", "--cached", "--others", "--exclude-standard") if _is_code(n)}
        files = [f"{name}\0{value}" for name in sorted(names) if (value := _content(root, name))]
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return hashlib.sha256("\n".join(files).encode("utf-8", "surrogateescape")).hexdigest()[:12] if files else ""


def open_submodules(root):
    """Submodules with changes that nobody committed there yet. The tree of this repository cannot show them."""
    links = [line.partition("\t")[2] for line in _listed(root, "ls-files", "--stage") if line.startswith("160000 ")]
    return [name for name in links if (Path(root) / name).is_dir() and (git(Path(root) / name, "status", "--porcelain") or "").strip()]


def source_tree(root):
    """The same code as a git tree, to compare with later, or "" when git cannot store all of it. Leaves the index alone."""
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

        try:
            if index.is_file():
                shutil.copyfile(index, copy)  # git then only reads the files that changed
            if ask(root, "add", "-A", "--", ".").returncode:  # such as a repository without a commit inside this one
                if names := _open_files(root, env):
                    ask(root, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul", names=names, GIT_LITERAL_PATHSPECS="1")
                if _open_files(root, env):
                    return ""
            others = [n for n in _listed(top, "ls-files", env=env) if not (n.startswith(prefix) and _is_code(n[len(prefix):]))]
            if others and ask(top, "update-index", "--force-remove", "-z", "--stdin", names=others).returncode:
                return ""
            done = ask(top, "write-tree")
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return done.stdout.decode().strip()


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


def is_overlord(root):
    """Whether Overlord itself is the product here: its releases contain it, and a Python test takes the code from overlord/tooling."""
    rules = root / ".gitattributes"
    if rules.is_file() and re.search(r"(?m)^/overlord export-ignore\b", rules.read_text(encoding="utf-8", errors="replace")):
        return False
    return any(re.search(r"""["']overlord["'] / ["']tooling["']|["']overlord/tooling["']""", (root / name).read_text(encoding="utf-8", errors="replace"))
               for name in project_files(root) if re.search(r"(?:^|/)test_[^/]+\.py$", name))


def project_files(root, every=False):
    """Every file of the project: what git tracks or would track, or a walk without build and hidden folders. `every`: with Overlord's."""
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed:
        names = [n for n in listed.split("\0") if n and "__pycache__" not in n and (root / n).is_file()]
    else:
        names = []
        for folder, folders, files in os.walk(root):
            folders[:] = [f for f in folders if not f.startswith(".") and f not in BUILD_FOLDERS]
            names += [(Path(folder) / f).relative_to(root).as_posix() for f in files]
    return sorted(n for n in set(names) if every or n.partition("/")[0] not in WORKFLOW_ROOTS)
