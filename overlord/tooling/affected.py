"""What a change can break: the changed components, what builds on them, and the tests to run."""
import json
from pathlib import Path, PurePosixPath
import re

import durable
import links
from project_files import git, is_overlord, project_files
from readers import Project, scan

TESTS = 40  # test files that one answer names; the lists in FOLDER always have all of them
FOLDER = "overlord/docs/affected"
UNITTEST = ["python3", "-m", "unittest"]  # how Overlord's own tests run
EXACT = {"Python", "JavaScript", "TypeScript"}  # their imports name files; elsewhere all tests of a component count


def changed_files(root, since=""):
    """Project files that differ from the last commit, or from the commit, tag or branch `since`."""
    listed = git(root, "diff", "--name-only", "--no-renames", "-z", "--relative", since or "HEAD", "--")
    if listed is None:
        raise ValueError(f"git cannot compare with {since}." if since else "Name the changed files with --file, or use git.")
    new = git(root, "ls-files", "-z", "--others", "--exclude-standard") or ""
    overlord = is_overlord(root)
    ours = set(project_files(root, overlord))
    names = {n for n in (listed + new).split("\0") if n}
    # A deleted file is no project file any more, and can break as much as a changed one.
    return sorted(n for n in names if n in ours or not (root / n).exists() and (overlord or not n.startswith("overlord/")))


def _tests(component, known):
    """The test files of a component from the project root. Its page names them from the closest folder."""
    found = []
    for test in component.tests:
        for base in (component.path, component.source, ""):
            path = f"{base.strip('/')}/{test.name}".lstrip("/") if base != "." else test.name
            if path in known:
                found.append(path)
                break
    return found


def plain(command):
    """The command without options of Python itself that change nothing in what it tests, such as `-B` in `python3 -B -m unittest`. Not `-O`, which skips each assert."""
    words = list(command)
    while len(words) > 1 and re.fullmatch(r"python(?:3(?:\.\d+)?)?(?:\.exe)?|py(?:\.exe)?", Path(words[0]).name.lower()) and re.fullmatch(r"-[bBdEIPqRsSuv]+", words[1]):
        del words[1]
    return words


def runner(command):
    """node, unittest, pytest, or "" for a runner that cannot run single tests by name here."""
    command = plain(command)
    if not command:
        return ""
    name, args = Path(command[0]).name.lower(), list(command[1:])
    if re.fullmatch(r"python(?:3(?:\.\d+)?)?(?:\.exe)?|py(?:\.exe)?", name) and args[:2] in (["-m", "unittest"], ["-m", "pytest"]):
        return args[1]
    if name in ("pytest", "pytest.exe"):
        return "pytest"
    if name in ("node", "node.exe") and "--test" in args:
        return "node"
    return ""


def runners(root, own):
    """{file ending: command} that runs test files which are named behind it."""
    found = {".py": ["pytest"]}
    try:
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        script = str((package.get("scripts") or {}).get("test", ""))
        has = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    except (OSError, ValueError, AttributeError, TypeError):
        script, has = "", {}
    flags = re.search(r"\bnode((?: --[\w-]+(?:=[\w-]+)?)*)", script)
    javascript = (["npx", "vitest", "run"] if "vitest" in has else ["npx", "jest"] if "jest" in has else
                  ["node", *flags[1].split()] if flags and "--test" in flags[1].split() else [])
    if javascript:
        found.update(dict.fromkeys((".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"), javascript))
    return {**found, **own}


def _by_runner(tests, runners):
    """[(name, command, tests)], with the tests that no known command takes last."""
    groups = {}
    for test in tests:
        ending = PurePosixPath(test).suffix
        command = runners.get(ending, [])
        if command in (["pytest"], UNITTEST) and not re.search(r"(?:^|/)test_[^/]+\.py$|_test\.py$", test):
            command = []
        groups.setdefault(tuple(command), []).append(test)
    named = []
    for command in sorted(groups, key=lambda c: (not c, c)):
        name = next((PurePosixPath(w).stem for w in command if not w.startswith("-") and w != "npx"), "other")
        while any(name == one[0] for one in named):
            name += "-2"
        named.append((name, list(command), groups[command]))
    return named


def affected(root, project, files):
    """The answer for these changed files. `lists` has the names of all tests, which `save` puts into files."""
    own, inputs = links.settings(root)
    read, overlord = {}, is_overlord(root)
    whole = Project(root, project, overlord)
    components, known = scan(root, project, whole, read), set(whole.files)
    by_name = {c.name: c for c in components}
    tests = {c.name: _tests(c, known) for c in components}
    source = {f"{c.source}/{f.name}".lstrip("./"): c.name for c in components for f in c.files}
    home = {**{path: c.name for c in components for path in tests[c.name]}, **source}
    changed, loose = {}, []
    for name in files:
        near = [c for c in components if c.path.strip("./") and name.startswith(c.path.strip("/") + "/")]
        part = home.get(name) or (max(near, key=lambda c: len(c.path)).name if near else "")
        if part:
            changed.setdefault(part, []).append(name)
        else:
            loose.append(name)
    seen, rounds = set(changed), [list(changed)]
    while rounds[-1]:
        rounds.append(sorted({user for name in rounds[-1] for user in by_name[name].used_by if user in by_name} - seen))
        seen.update(rounds[-1])
    first = [by_name[name] for names in rounds[:2] for name in names]
    graph = links.Links(whole, {p: f.uses for p, f in read.items()}, {p: f.missing for p, f in read.items()}, [f for f in files if f not in known and not (root / f).exists()], overlord)
    of_components = [path for c in first for path in tests[c.name] if c.language not in EXACT]
    unlinked = {path for c in first for path in tests[c.name] if c.language in EXACT and path in graph.tests}
    # A change of a test alone says nothing about the other tests of its component.
    if not any(f in source or f not in graph.side for names in changed.values() for f in names):
        of_components, unlinked = [], set()
    linked, through, entries = graph.affected(files, source)
    named, unfit = links.chosen(inputs, files, sorted(graph.tests))
    known_runners, lists = runners(root, {**({".py": UNITTEST} if overlord else {}), **own}), {}
    crates = [c.name for c in first if c.language == "Rust"]

    def ways(tests, kind=""):
        """(the tests in the files, the commands that run them, those that no known command takes). `lists` gets all their names."""
        run, commands, more = list(dict.fromkeys([*sorted(tests), *of_components])), [], []
        if crates:
            commands.append(["cargo", "test", *(part for name in crates for part in ("-p", name))])
            run = [t for t in run if not t.endswith(".rs")]
        if "go.mod" in known and (folders := sorted({PurePosixPath(t).parent.as_posix() for t in run if t.endswith("_test.go")})):
            commands.append(["go", "test", *(f"./{folder}" for folder in folders)])
            run = [t for t in run if not t.endswith(".go")]
        for name, command, group in _by_runner(run, known_runners):
            lists[kind + name] = (command, group)
            if command and len(group) <= TESTS:
                commands.append([*command, *group])
            elif not command:
                more = group
        return run, commands, more
    closest = ways(graph.closest(files), "closest-")[1]
    run, commands, more = ways(linked | named)
    shared, beside = sorted(through - set(run)), sorted(unlinked - set(run) - through)
    for kind, rest in (("shared", shared), ("component", beside)):
        for name, command, group in _by_runner(rest, known_runners):
            lists[f"{kind}-{name}"] = (command, group)
    found = {"changed": changed, "uses_it": rounds[1] if len(rounds) > 1 else [],
             "uses_it_indirectly": [name for names in rounds[2:] for name in names], "closest": closest, "commands": commands,
             "more_tests": more[:TESTS] + ([f"and {len(more) - TESTS} more"] if len(more) > TESTS else []),
             "shared": {"through": entries, "tests": len(shared)} if shared else {}, "same_component": len(beside), "broken_tests": graph.failures(), "in_no_test": graph.alone(files), "settings_without_test": unfit,
             "outside_components": loose, "untouched": len(components) - len(seen), "lists": lists}
    return {key: value for key, value in found.items() if value or key in {"changed", "untouched"}}


def of_module(root, project, files, endings=(), helpers=None):
    """(the test files among these changed files, those that import or name a source file among the others themselves, all test files of the project). A language
    that no reader knows has only the first and the last, by their names and the `endings` of the roadmap's tests. `helpers` gets {file: the one that includes it}
    of those that lie among the tests and are none."""
    read, overlord = {}, is_overlord(root)
    whole = Project(root, project, overlord)
    try:
        components = scan(root, project, whole, read)
    except ValueError:  # no code that a reader knows
        components = []
    graph = links.Links(whole, {p: f.uses for p, f in read.items()}, {p: f.missing for p, f in read.items()}, [], overlord)
    every = {*graph.tests, *(t for c in components for t in _tests(c, set(whole.files))), *(f for f in graph.known if f.endswith(tuple(endings)) and links.NAMED.search(f))} - {*graph.included}
    if helpers is not None:
        helpers.update(graph.included)
    others = set(files) - every - graph.side
    sources = {f for f in others if f.endswith((*links.SUFFIXES, *links.PAGES))}  # many tests name a page of the docs or a data file, and few of them depend on it
    named = links.chosen(links.settings(root)[1], others, sorted(every))[0]
    direct = {t for t in graph.tests if graph.uses[t] & sources} | named
    return sorted(every & set(files)), sorted(direct - set(files)), every


def closest(root, project, files):
    """{file: the tests closest to it}, for files of which each is changed by itself."""
    read, overlord = {}, is_overlord(root)
    whole = Project(root, project, overlord)
    scan(root, project, whole, read)
    graph = links.Links(whole, {p: f.uses for p, f in read.items()}, {p: f.missing for p, f in read.items()}, [], overlord)
    return {file: graph.closest([file]) for file in files}


def save(root, found):
    """Write each list of tests into a file of its own, which git ignores, and say how to run exactly that list."""
    folder, made = root / FOLDER, []
    if folder.is_symlink():
        raise ValueError(f"{FOLDER} must be a regular folder inside the project.")
    folder.mkdir(parents=True, exist_ok=True)
    durable.write(folder / ".gitignore", "*\n")
    for old in folder.glob("*.txt"):
        old.unlink()
    for name, (command, tests) in found.pop("lists", {}).items():
        durable.write(folder / f"{name}.txt", "".join(f"{test}\n" for test in tests))
        made.append({"file": f"{FOLDER}/{name}.txt", "tests": len(tests),
                     **({"check": " ".join([*(f"--command={word}" for word in command), f"--tests-from={FOLDER}/{name}.txt"])} if command else {})})
    return {**found, **({"lists": made} if made else {})}


def named(root, file):
    """The tests in such a list."""
    place = root / file
    if not place.is_file() or not place.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"--tests-from names no file of the project: {file}")
    names = [line.strip() for line in place.read_text(encoding="utf-8").splitlines() if line.strip()]
    if gone := [name for name in names if not (root / name).is_file()]:
        raise ValueError(f"{file} names tests that are not there any more: {', '.join(gone[:5])}. Run affected again.")
    if not names:
        raise ValueError(f"{file} names no test.")
    return names
