"""Which files belong to the project. Checks and component maps both ask this."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tokenize

import apart

# Never part of a check, deliverable or map, and what a walk skips where git cannot say what belongs to it.
WORKFLOW_ROOTS = {"overlord", ".git", ".opencode", ".agents", ".claude"}
BUILD_FOLDERS = {"target", "node_modules", "__pycache__", "dist", "build", "venv", "env"}
CHECK_CONFIG, SILENT, REPORTS, RECORDS = "overlord/_config/checks.json", "stop_after_silent_minutes", "crash_reports", "records"
CORES, NICE = "cores", "nice"  # how much of the computer the checks of a project may take
LOW = 5  # how far tests step back behind the programs of the person at the computer; more, and beside a long build they would hardly get on
# What keeps Overlord out of the project's commits is a line of .gitignore. The cursor stands for the whole folder: it is always there.
IGNORE, CURSOR = ".gitignore", "overlord/tooling/info.md"
FOLDER = r"^/overlord/[[:space:]]*$"
MINUTE = 60
# What a project is made of, beside the languages of `readers`. None of it is ever a record: a change there can change what a check says.
PARTS = tuple("""
    .sh .bash .zsh .fish .ksh .bat .cmd .ps1 .psm1 .awk .sed .py .pyw .pyx .pxd .ipynb .rb .erb .rake .gemspec .php .phtml .pl .pm .t .lua .tcl .r .rmd .jl .scala .sc .sbt .kts .groovy .gradle .clj .cljs
    .cljc .edn .ex .exs .eex .heex .erl .hrl .hs .lhs .cabal .ml .mli .fs .fsi .fsx .vb .dart .zig .nim .cr .d .v .sv .svh .vhd .vhdl .ada .adb .ads .f .f90 .f95 .for .pas .pp .lisp .cl .el .scm .rkt .sol .move
    .gd .gdshader .tscn .tres .unity .prefab .asm .s .inc .hxx .hh .ipp .tpp .cu .cuh .metal .glsl .vert .frag .comp .hlsl .wgsl .proto .thrift .fbs .capnp .graphql .gql .prisma .wasm .wat
    .html .htm .xhtml .css .scss .sass .less .styl .vue .svelte .astro .mdx .hbs .handlebars .mustache .ejs .pug .jade .haml .slim .liquid .njk .j2 .jinja .jinja2 .tmpl .tpl .twig .svg .xaml .axaml .qml .ui
    .yaml .yml .toml .ini .cfg .conf .config .properties .env .lock .lockb .sum .mod .work .mk .mak .cmake .ninja .bazel .bzl .star .nix .tf .tfvars .hcl .bicep .cue .jsonnet .dhall .rego .dockerfile .containerfile
    .csproj .fsproj .vbproj .vcxproj .sln .slnx .props .targets .xcconfig .pbxproj .plist .entitlements .storyboard .xib .podspec .service .timer .socket .desktop .spec .patch .diff .in .am .ac .m4 .po .pot .ftl
""".split())
BUILD_FILES = re.compile(r"\.?(?:package|npm-shrinkwrap|tsconfig|jsconfig|composer|deno|jsr|bower|lerna|nx|project|turbo|vercel|firebase|angular|babelrc|eslintrc|prettierrc|swcrc|biome|renovate|tslint|manifest|schema|settings|"
                         r"config|launchsettings|appsettings|global|vcpkg|conanfile|cmakepresets|cmakeuserpresets|cmakelists|pom|build|ivy|androidmanifest|packages|devcontainer|app|eas)(?:\..+)?\.(?:jsonc?|json5|txt|xml)"
                         r"|.*(?:tsconfig.*|[._-]lock)\.json|(?:requirements|constraints).*\.txt")
CITE = re.compile(r"@spec[ \t]+(N?FR-\d+(?:[ \t]*,[ \t]*N?FR-\d+)*)")
# Comments that a tool may read, languages with "// ", and folders whose files may be the text that a test compares with.
FOR_TOOLS = re.compile(r"(?i)^\W|\w:\S|^[\w-]+:|[\\@]|/\*|\*/|ignore|disable|enable|pragma|expect|format|output|region|coding|global|cover|\bno(?:qa|lint|sec|inspection)|\b(?:type|fmt|lint)\b")
SLASHES, MARKUP = (".ts", ".mts", ".cts", ".go", ".rs", ".java", ".kt", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".swift"), (".js", ".mjs", ".cjs", ".jsx", ".tsx")
AS_TEXT = re.compile(r"(?i)fixture|testdata|snapshot|golden|sample|example|expected|template|resource|(?:^|/)data/")
LITERAL = re.compile(r"""(["'`])(?:(?!\1)[^\\]|\\.)*\1""")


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


def of_home(root):
    """Whether the repository around this folder is the one of the user's home folder, which keeps their settings, and has nothing of this folder."""
    top = (git(root, "rev-parse", "--show-toplevel") or "").strip()
    return bool(top) and Path(root).resolve() != Path(top).resolve() == Path.home().resolve() and not git(root, "ls-files", "--", ".")


def begun(root):
    """Whether the repository of this folder has a commit, on whatever branch. None without a repository, and where git refuses."""
    found = None if of_home(root) else git(root, "rev-list", "--all", "--max-count=1")
    return None if found is None else bool(found)


def distrusted(root):
    """Why git refuses to work in this folder of another account, with the command that settles it, or ""."""
    try:
        said = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).stderr.decode("utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""
    found = re.search(r"git config --global --add safe\.directory .+", said)
    return (f"Git does not trust this folder, since it belongs to another account, as on a drive of another system, and refuses to work here. Ask the user, and with their yes run `{found[0].strip()}`."
            if found else "")


def ignored(root):
    """Whether a rule of git ignores Overlord's folder, whoever wrote it."""
    return git(root, "check-ignore", "--quiet", CURSOR) is not None


def left_out(root):
    """Whether git leaves Overlord out of the project's commits. Git itself is asked, so no setting can say something else."""
    held = git(root, "ls-files", "--", CURSOR)
    if held is None:  # no repository yet: what its first commit would do
        rules = Path(root) / IGNORE
        return rules.is_file() and "/overlord/" in (line.rstrip() for line in rules.read_text(encoding="utf-8", errors="replace").splitlines())
    if held:
        return False
    if ignored(root):
        return True
    # A branch from before the line, when another branch has it. Where the line stood once, somebody took it out on purpose.
    tips = {*(git(root, "for-each-ref", "--format=%(objectname)", "refs/heads", "refs/remotes") or "").split()}
    return bool(tips) and git(root, "grep", "--quiet", "-e", FOLDER, *tips, "--", IGNORE) is not None and not git(
        root, "log", "-1", "--format=%h", "-S/overlord/", "HEAD", "--", IGNORE)


def _is_code(name):
    """Not one of Overlord's or a tool's own files, nor a page: those change after the code is finished."""
    return name.split("/")[0] not in WORKFLOW_ROOTS and not name.endswith((".md", ".pyc", "/"))


def records(root, strict=False):
    """Whether a name is one of the records that the project names in checks.json, such as the evidence that a check writes or a stored measurement. They
    make no check stale. Never one: source code, scripts, settings and what a build reads (PARTS, BUILD_FILES), a name without an ending, such as Makefile or
    a script, and the test of a task. What a check got by its own name is none for that check: `work._by_name`. `strict`: a wrong setting is an error, and otherwise none."""
    from readers import SUFFIXES  # which imports this file
    try:
        named = check_settings(root).get(RECORDS, [])
    except ValueError:
        named = []  # the check itself says so
    if not isinstance(named, list) or not all(isinstance(one, str) and one.strip("/ ") and not one.startswith("/") for one in named):
        if strict:
            raise ValueError(f'{RECORDS} in {CHECK_CONFIG} is a list of files, folders and patterns of this project, such as ["evidence", "bench/*.json"].')
        named = []
    if not named:
        return lambda name: False
    found, code = [pattern(place) for one in named for place in (one.rstrip("/"), f"{one.rstrip('/')}/**")], (*SUFFIXES, *SLASHES, *MARKUP, *PARTS, ".sql", ".ddl", ".psql", ".pgsql")
    try:
        tests = {test.strip() for test in re.findall(r"\| *test: *([^|\n]+)", (Path(root) / "overlord/docs/roadmap.md").read_text(encoding="utf-8", errors="replace"))}
    except OSError:
        tests = set()

    def made_of(name):
        own = name.rpartition("/")[2].lower()
        return own.endswith(code) or not os.path.splitext(own)[1] or bool(BUILD_FILES.fullmatch(own)) or name in tests
    return lambda name: any(one.match(name) for one in found) and not made_of(name)


def code_names(root):
    """Which names are code of this project whose change makes a check stale."""
    record = records(root)
    return lambda name: _is_code(name) and not record(name)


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


def same_code(name, old, new):
    """Whether two texts of a file differ in comments and blank lines alone. Where that is not sure, they differ in more."""
    if name.endswith(".py") and not AS_TEXT.search(name) and not re.search("^# /// ", old + new, re.M):  # what a script needs is a comment
        try:
            return _python(old) == _python(new)
        except (SyntaxError, tokenize.TokenError):
            return False
    return name.endswith((*SLASHES, *MARKUP)) and not AS_TEXT.search(name) and _lines_of_code(name, old) == _lines_of_code(name, new)


def _for_people(comment):
    """Whether a comment is plain words or `@spec FR-1`, which no tool reads."""
    said = CITE.sub("", comment).strip(" .,;:-")
    return not said or not FOR_TOOLS.search(said)


def _python(text):
    """A file as Python reads it, with the comments that another tool may read."""
    return [(t.type, t.string) for t in tokenize.generate_tokens(io.StringIO(text).readline)
            if t.type != tokenize.NL and not (t.type == tokenize.COMMENT and _for_people(t.string[1:]))]


def _lines_of_code(name, text):
    """The lines of a file without the blank ones and those that are only a comment, down to the first that may begin a string of several lines."""
    lines, code = text.splitlines(), []
    if name.endswith(".go") and re.search(r'(?i)import "C"|output:', text):  # comments that are run, or that a test compares with
        return lines
    for n, line in enumerate(lines):
        if not line.strip() or line.strip().startswith("// ") and _for_people(line.strip()[3:]):
            continue
        whole, left = [m[0][1:-1] for m in LITERAL.finditer(line)], LITERAL.sub("", line)
        if (line.rstrip().endswith("\\") or re.search(r'''"""|[#@R$]"''', line) or any(q in one for one in (left, *whole) for q in '"`')
                or name.endswith(MARKUP) and re.search(r"<[A-Za-z/>]", line)):
            return code + lines[n:]
        code.append(line)
    return code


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
    is_code = code_names(root)
    try:
        names = {n for n in _listed(root, "ls-files", "--cached", "--others", "--exclude-standard") if is_code(n)}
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


def span(seconds):
    """A time in words: 45 seconds, 31 minutes."""
    number, unit = (round(seconds), "second") if seconds < 90 else (round(seconds / 60), "minute")
    return f"{number} {unit}{'' if number == 1 else 's'}"


class Silent(subprocess.TimeoutExpired):
    """A run that was stopped because it wrote nothing for `timeout` seconds, `after` so many seconds in all."""
    def __init__(self, command, timeout, after):
        super().__init__(command, timeout)
        self.after = after

    def __str__(self):
        return f"wrote nothing for {span(self.timeout)}, after {span(self.after)} in all. The setting is {SILENT} in {CHECK_CONFIG}"


def check_settings(root):
    """What the project sets for its checks."""
    file = Path(root) / CHECK_CONFIG
    try:
        found = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    except ValueError as error:
        raise ValueError(f"{CHECK_CONFIG} is no valid JSON: {error}.") from None
    if not isinstance(found, dict):
        raise ValueError(f"{CHECK_CONFIG} must be a JSON object.")
    return found


def silence(root):
    """The seconds without any output after which a run counts as hanging, or None for never. The limits from before v0.14.1 in the same file count no more."""
    minutes = check_settings(root).get(SILENT, 30)
    if minutes == "never":
        return None
    if type(minutes) is not int or minutes < 1:
        raise ValueError(f'{SILENT} in {CHECK_CONFIG} is a whole number of minutes from 1, or "never".')
    return minutes * MINUTE


def end_with_me():
    """Let a command that somebody ends from outside first end what it started. With nohup it goes on, as before."""
    for number in filter(None, (getattr(signal, name, None) for name in ("SIGTERM", "SIGHUP"))):
        if signal.getsignal(number) is signal.SIG_DFL:
            signal.signal(number, lambda which, _: sys.exit(128 + which))
    if signal.getsignal(signal.SIGINT) is signal.SIG_IGN:  # as behind a shell's &: the programs that this one starts would not hear an interrupt either
        signal.signal(signal.SIGINT, lambda *_: None)


def _around(cwd):
    """The project that this folder is in, or None when none says anything about its checks."""
    return next((folder for folder in (Path(cwd).resolve(), *Path(cwd).resolve().parents) if (folder / CHECK_CONFIG).is_file()), None)


def share(root):
    """(how many threads of the processor the checks of a project may use, or None for as many as are free, how far they step back behind other programs)"""
    found = check_settings(root) if root else {}
    cores, back = found.get(CORES), found.get(NICE, LOW)
    if cores is not None and (type(cores) is not int or cores < 1):
        raise ValueError(f"{CORES} in {CHECK_CONFIG} is a whole number from 1, such as 8. Without it a check takes what is free.")
    if type(back) is not int or not 0 <= back <= 19:
        raise ValueError(f"{NICE} in {CHECK_CONFIG} is a whole number from 0 to 19; with 19 everything else comes first.")
    return cores, back


def _wants_reports(cwd):
    """Whether the project of this folder wants the system's crash reports and memory dumps of its tests."""
    root = _around(cwd)
    wanted = check_settings(root).get(REPORTS, False) if root else False
    if not isinstance(wanted, bool):
        raise ValueError(f"{REPORTS} in {CHECK_CONFIG} is true or false.")
    return wanted


@contextlib.contextmanager
def _without_reports(cwd):
    """What starts in here crashes without a report of the system, and its children too: tests crash programs on purpose, and hundreds of
    reports and dumps would fill the computer. How a test ended and what it wrote is known all the same. A test may raise the limit again."""
    undo, off = lambda: None, not _wants_reports(cwd)
    if off and sys.platform == "linux":
        import resource
        limits = resource.getrlimit(resource.RLIMIT_CORE)
        try:
            resource.setrlimit(resource.RLIMIT_CORE, (1, limits[1]))  # 1 byte: with 0 the system starts its reporter all the same
            undo = lambda: resource.setrlimit(resource.RLIMIT_CORE, limits)  # noqa: E731
        except (OSError, ValueError):
            pass  # nothing above 0 is allowed here
    elif off and sys.platform == "win32":
        import ctypes
        mode = ctypes.windll.kernel32.SetErrorMode
        before = mode(3)  # SEM_FAILCRITICALERRORS and SEM_NOGPFAULTERRORBOX, which children inherit
        mode(before | 3)
        undo = lambda: mode(before)  # noqa: E731
    try:
        yield
    finally:
        undo()


def _class(back):
    """The priority of Windows that comes closest."""
    return subprocess.NORMAL_PRIORITY_CLASS if not back else subprocess.IDLE_PRIORITY_CLASS if back >= apart.LAST else subprocess.BELOW_NORMAL_PRIORITY_CLASS


def start(command, cwd, output, place):
    """Start a test command that writes to the file `output`, in its place (apart.Place), with a low priority: the desktop stays quick.
    `cores` and `nice` of the project hold for it and for all that it starts, also for what knows of no limit."""
    cores, back = share(_around(cwd))
    # Python keeps what it prints to a file to itself for a while, which would look like silence: PYTHONUNBUFFERED in the place.
    with _without_reports(cwd), apart.only(cores):
        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, env=place.env,
                                   **({"creationflags": _class(back)} if os.name == "nt" else {"start_new_session": True}))
    if os.name != "nt":
        try:
            os.setpriority(os.PRIO_PGRP, process.pid, max(back, os.getpriority(os.PRIO_PROCESS, 0)))
        except OSError:
            pass  # it ended already
        except BaseException:
            stop(process)
            raise
    return process


PATIENCE = 20  # seconds that tests get after an interrupt to take down what they started, such as containers


def stop(*processes, gently=False):
    """End commands with everything that they started. Build tools run tests in processes of their own, which would go on and hold their files.
    `gently`: with an interrupt first. On Windows only a console can send one, and it did so already when the user pressed Ctrl+C."""
    try:
        for process in processes if gently else ():
            _signal(process, signal.SIGINT)
        until = time.monotonic() + PATIENCE
        for process in processes if gently else ():
            try:
                process.wait(max(0, until - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
    finally:
        for process in processes:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, stdin=subprocess.DEVNULL)
            else:
                _signal(process, signal.SIGKILL)
            process.kill()
            process.wait()


def _signal(process, number):
    """Tell a command and everything that it started."""
    if os.name != "nt":
        try:
            os.killpg(process.pid, number)
        except ProcessLookupError:
            pass


def ended(why):
    """Whether somebody ended this program itself, rather than a limit the command that it runs."""
    return isinstance(why, (KeyboardInterrupt, SystemExit))


def run(command, cwd, seconds, output, silent=None, jobs=1):
    """Exit code of a command that writes to the file `output`. After `seconds`, or when nothing new came for `silent` seconds, it is stopped with
    everything that it started. None: no such limit. `jobs`: how many workers it may start, see batch.room."""
    place, keep = apart.Place(jobs, cwd), False
    try:
        process = start(command, cwd, output, place)
        started, size, quiet, look = time.monotonic(), 0, 0, min(1, silent / 10) if silent else 1
        try:
            while True:
                left = look if seconds is None else max(0, min(look, started + seconds - time.monotonic()))
                try:
                    code = process.wait(left)
                    keep = code != 0
                    return code
                except subprocess.TimeoutExpired:
                    now, before, size = time.monotonic(), size, os.fstat(output.fileno()).st_size
                if seconds is not None and now >= started + seconds:
                    raise subprocess.TimeoutExpired(command, seconds)
                quiet = 0 if size != before else quiet + look  # counted and not measured: a computer that slept is no silence
                if silent and quiet >= silent:
                    raise Silent(command, silent, now - started)
        except BaseException as why:
            stop(process, gently=ended(why))
            keep = isinstance(why, subprocess.TimeoutExpired)
            raise
    finally:
        place.leave(keep)


def is_overlord(root):
    """Whether Overlord itself is the product here: its commits and releases contain it, and a Python test takes the code from overlord/tooling."""
    rules = root / ".gitattributes"
    if rules.is_file() and re.search(r"(?m)^/overlord export-ignore\b", rules.read_text(encoding="utf-8", errors="replace")) or left_out(root):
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
