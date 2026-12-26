"""Which tests a changed file reaches: by imports, by the file names and paths that tests, helpers and pages quote, and by what the
project's own settings add."""
from collections import deque
import json
import posixpath
import re

from project_files import BUILD_FOLDERS, pattern
from readers import FOREIGN, SUFFIXES, TEST

CONFIG = "overlord/_config/affected.json"
PAGES = (".html", ".htm", ".css", ".scss", ".less", ".vue", ".svelte")
# A file that its runner takes for a test by its name. Others in the test folders help these.
NAMED = re.compile(r"(?:^|/)__tests__/|(?:^|/)test_[^/]+\.\w+$|[_.-](?:test|tests|spec)\.\w+$|(?:Tests?|IT)\.java$")
IN_TESTS = re.compile(r"(?:^|/)(?:tests?|specs?|e2e)/")
QUOTED = re.compile(r"(?<=[\"'`])(?:\$\{[^}\n]*\}/)?([\w@.+/-]*\w)(?=[\"'`])")
JOINED = re.compile(r"[\"'][\w@.+/-]+[\"'](?:\s*[,/]\s*[\"'][\w@.+/-]+[\"'])+")  # path.join(here, "src", "a.js"), here / "src" / "a.js"
ADDRESS = re.compile(r"url\(\s*([\w@.+/-]+)")
# Every project has these in its root, and tests write them into projects that they make up: alone, the name says nothing.
USUAL = {"package.json", "README.md", "pyproject.toml", "Cargo.toml", "go.mod", ".gitignore"}
ENDINGS = (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", "/index.js", "/index.ts")
WHOLE = re.compile(r"\b(?:copytree|r?glob)\(")
# What a compiler puts into another file as it is: include_str!("guest.py") of Rust, //go:embed guest.py of Go. No reader follows these.
RUST = re.compile(r"\binclude(?:_str|_bytes)?!\s*[(\[{]((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)")
GO = re.compile(r"(?m)^//go:embed[ \t]+(.+)$")
# A file with tests of its own, whatever includes it.
HOLDS = re.compile(r"(?m)^[ \t]*(?:(?:async[ \t]+)?def[ \t]+test|(?:it|test|describe|suite)(?:\.\w+)*[ \t]*\(|#\[[\w:]*test|@\w*Test\b|func[ \t]+Test|class[ \t]+\w*Test)")
MANY = 10  # with fewer tests, one that all of them need says as much as any other


def settings(root):
    """(runners by file ending, {changed files: tests}) from the project's settings."""
    file = root / CONFIG
    try:
        found = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
        runners, inputs = found.get("runners", {}), found.get("inputs", {})
        words = lambda value: isinstance(value, list) and value and all(isinstance(one, str) and one for one in value)  # noqa: E731
        if not all(isinstance(part, dict) and all(map(words, part.values())) for part in (runners, inputs)):
            raise ValueError
    except (ValueError, AttributeError):
        raise ValueError(f'{CONFIG}: write {{"runners": {{".js": ["node", "--test"]}}, "inputs": {{"src/page/**": ["test/page-*.test.js"]}}}}.') from None
    return runners, inputs


class Links:
    """The links between the files of a project. `uses` and `missing` come from the readers, `gone` are the files that were deleted.
    With `overlord` the project is Overlord itself: its tests copy or search whole folders of it, and its code names files from overlord/."""

    def __init__(self, project, uses, missing, gone, overlord=False):
        self.project, self.gone, self.overlord = project, set(gone), overlord
        self.known = {f for f in project.files if not FOREIGN.search(f)}
        self.all = set(project.files)
        self.folders = {"/".join(f.split("/")[:n]) for f in project.files for n in range(1, f.count("/") + 1)}
        self.side = {f for f in self.known if TEST.search(f)}
        self.uses = {f: set(uses.get(f, ())) for f in self.known}
        self.missing, self.broken = missing, {}
        for file in sorted(self.known):
            if file.endswith((*SUFFIXES, *PAGES)):
                self._quotes(file)
        for file in self.side:  # pytest reads these for every test below them
            if file.endswith("/conftest.py"):
                for other in self.side:
                    if other != file and other.startswith(file[:-len("conftest.py")]):
                        self.uses[other].add(file)
        code = [f for f in self.side if f.endswith(tuple(SUFFIXES))]
        named = {f for f in code if NAMED.search(f) and not f.endswith("/conftest.py")}
        helped = {used for f in code for used in self.uses[f]}
        endings = {posixpath.splitext(f)[1] for f in named}
        self.included = self._included()
        for file, by in self.included.items():
            self.uses[by].add(file)
        self.tests = named | {f for f in code if IN_TESTS.search(f) and f not in helped and f not in self.included and posixpath.splitext(f)[1] not in endings
                              and not f.endswith(("/conftest.py", "/__init__.py"))}
        self._breaks()
        self._helpers()

    def _included(self):
        """{file: the file that includes it as text} for those on the side of the tests. One with the name of a test or with tests in it stays
        a test, and so does one that only a folder or a pattern includes: that says nothing about the single file."""
        found, helpers = {}, {f for f in self.side if not NAMED.search(f) and not HOLDS.search(self.project.text(f))}
        for file in sorted(f for f in self.known if f.endswith((".rs", ".go"))) if helpers else ():
            here, text = posixpath.dirname(file), re.sub(r"(?m)^\s*//(?!go:embed).*$", "", self.project.text(file))
            if file.endswith(".go"):
                names = [(here, name.strip("\"`").removeprefix("all:")) for row in GO.findall(text) for name in re.findall(r"\"[^\"]+\"|`[^`]+`|\S+", row)]
            else:
                above = [posixpath.dirname(one) for one in self.known if posixpath.basename(one) == "Cargo.toml" and file.startswith(one[:-len("Cargo.toml")])]
                names = [(base, "".join(parts).lstrip("/") if base != here else "".join(parts)) for row in RUST.findall(text) if (parts := re.findall(r"\"([^\"\n]*)\"", row.replace('"CARGO_MANIFEST_DIR"', "")))
                         for base in (above if "CARGO_MANIFEST_DIR" in row else [here])]
            for base, name in names:
                place = posixpath.normpath(posixpath.join(base, name))
                if place in helpers and place != file:
                    found.setdefault(place, file)
        return found

    def _find(self, name, bases, endings=("",)):
        """The project's file or folder that a quoted name means, from the first of these folders that has it."""
        for base in bases:
            path = posixpath.normpath(posixpath.join(base, name.lstrip("/")))
            for ending in endings:
                if (found := path + ending) in self.all or found in self.gone or (not ending and found in self.folders):
                    return found
        return ""

    def _quotes(self, file):
        text, here = self.project.text(file), posixpath.dirname(file)
        names = [(m[1],) for m in QUOTED.finditer(text) if "." in m[1] or "/" in m[1]]
        names += [(m[1],) for m in ADDRESS.finditer(text)] if file.endswith(PAGES) else []
        for run in JOINED.finditer(text):
            parts = re.findall(r"[\"']([^\"']+)[\"']", run[0])[:8]
            names += [parts[n:] for n in range(len(parts) - 1)]
        if not names:
            return
        side = file in self.side
        bases, folders = [here, *(["overlord"] if self.overlord and not side else []), ""], []
        if self.overlord and side and WHOLE.search(text):
            self.uses[file].update(m[1] for m in QUOTED.finditer(text) if "/" not in m[1] and m[1] in self.folders)
        for parts in names if side else ():
            found = self._find("/".join(parts), bases)
            if found in self.folders and found not in ("", "."):
                folders.append(found)
        if side:  # run("case.js") means a file beside the helper that has `run`
            bases[1:1] = sorted({posixpath.dirname(used) for used in self.uses[file] if used in self.side} - {here}) + folders
        for parts in names:
            name = "/".join(parts)
            found = self._find(name, bases, ("", *ENDINGS) if name.startswith(".") else ("",))
            if not found or found == file or name == found and name in USUAL and not self.overlord:
                continue
            if found in self.gone:
                if side:
                    self.broken.setdefault(file, f"names {found}, which was deleted")
            elif found not in self.folders or FOREIGN.search(found + "/"):  # a folder of others' code is needed as a whole
                self.uses[file].add(found)

    def _breaks(self):
        """Test files that import what is not there."""
        for file in self.side:
            for name, sure in sorted(self.missing.get(file, ())):
                name = name.partition("?")[0].strip("/")
                if not name:
                    continue
                ends = ("", *SUFFIXES, "/__init__.py", *ENDINGS)
                if was := next((g for g in self.gone for end in ends if g == name + end or not sure and g.endswith("/" + name + end)), ""):
                    self.broken[file] = f"imports {was}, which was deleted"
                elif sure and not BUILD_FOLDERS & set(name.split("/")) and name not in self.folders and not any(
                        name + end in self.all or (self.project.root / (name + end)).is_file() for end in ends):
                    self.broken.setdefault(file, f"imports {name}, which is missing")

    def _helpers(self):
        """For each test the test files that it leads to. One that more than half of the tests need says nothing about a single test."""
        whole = {test: self._closure(test, ()) for test in self.tests}
        times = {}
        for found in whole.values():
            for file in found:
                times[file] = times.get(file, 0) + 1
        half = len(self.tests) / 2
        self.shared = {f for f, n in times.items() if n > half and f not in self.tests} if len(self.tests) >= MANY else set()
        self.near = {test: self._closure(test, self.shared) for test in self.tests}
        self.far = {test: found - self.near[test] | found & self.shared for test, found in whole.items()}

    def _closure(self, test, stops):
        seen, todo = {test}, [test]
        while todo:
            for used in self.uses[todo.pop()]:
                if used in self.side and used not in seen and used not in stops:
                    seen.add(used)
                    todo.append(used)
        return seen

    def _reached(self, changed, home):
        """The files that lead to a changed one: inside its component, and inside those that use it directly."""
        back = {}
        for file, used in self.uses.items():
            if file not in self.side:
                for one in used:
                    back.setdefault(one, []).append(file)
        steps, todo = {f: 0 for f in changed}, deque(changed)
        while todo:
            file = todo.popleft()
            for user in back.get(file, ()):
                far = steps[file] + (home.get(user) != home.get(file) and user in home and file in home)
                if far <= 1 and far < steps.get(user, 2):
                    steps[user] = far
                    todo.append(user)
        return set(steps)

    def affected(self, changed, home):
        """(tests near a changed file, {test: ...} those that only lead to one through a shared helper, the shared helpers, what changed there)."""
        changed = set(changed)
        reached = self._reached(sorted(changed - self.side), home)
        above = {"/".join(f.split("/")[:n]) for f in changed for n in range(1, f.count("/") + 1)}
        hit = {f for f in self.side if f in changed or self.uses[f] & reached or self.uses[f] & above}
        near = {t for t in self.tests if self.near[t] & hit}
        far = {t for t in self.tests - near if self.far[t] & hit}
        entries = sorted({used for t in far for f in self.near[t] for used in self.uses[f] if used in self.shared and self._closure(used, ()) & hit})
        return near, far, entries

    def closest(self, changed):
        """The tests one step of use away: changed themselves, or using a changed file or one that uses it. What a test reaches only through a helper is further,
        and a changed helper that many tests need says nothing about a single one."""
        many = lambda f: f in self.side - self.tests and (f in self.shared or sum(f in near for near in self.near.values()) >= MANY)  # noqa: E731
        changed = {f for f in changed if not many(f)}
        reached = changed | {f for f, used in self.uses.items() if f not in self.side and used & changed}
        return {t for t in self.tests if t in changed or self.uses[t] & reached}

    def failures(self):
        """{test or helper: why it cannot run}, with how many tests need a helper."""
        need = {f: sum(f in self.near[t] or f in self.far[t] for t in self.tests) for f in self.broken if f not in self.tests}
        return {f: why + (f"; {need[f]} test{'s' * (need[f] != 1)} need" + "s" * (need[f] == 1) + " it" if need.get(f) else "") for f, why in sorted(self.broken.items())}

    def alone(self, changed):
        """Changed files in the test folders that no test leads to."""
        led = {f for test in self.tests for f in self.near[test] | self.far[test]}
        return sorted(f for f in changed if f in self.side and f.endswith(tuple(SUFFIXES)) and f not in led)


def chosen(inputs, changed, tests):
    """The tests that the settings name for the changed files, and the entries that fit no test."""
    found, empty = set(), []
    for files, wanted in inputs.items():
        fits = [t for one in wanted for t in tests if pattern(one).match(t)]
        if not fits:
            empty.append(files)
        elif any(pattern(files).match(f) for f in changed):
            found.update(fits)
    return found, empty
