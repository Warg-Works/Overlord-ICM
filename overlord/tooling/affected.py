"""What a change can break: the changed components, what builds on them, and the tests to run first."""
from pathlib import PurePosixPath
import re

from project_files import git, project_files
from readers import scan

TESTS = 40  # test files that one answer names


def changed_files(root, since=""):
    """Project files that differ from the last commit, or from the commit, tag or branch `since`."""
    listed = git(root, "diff", "--name-only", "-z", "--relative", since or "HEAD", "--")
    if listed is None:
        raise ValueError(f"git cannot compare with {since}." if since else "Name the changed files with --file, or use git.")
    new = git(root, "ls-files", "-z", "--others", "--exclude-standard") or ""
    ours = set(project_files(root))
    names = {n for n in (listed + new).split("\0") if n}
    # A deleted file is no project file any more, and can break as much as a changed one.
    return sorted(n for n in names if n in ours or not (root / n).exists() and not n.startswith("overlord/"))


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


def _commands(components, tests, known):
    """One command for each language that can run the tests of single components."""
    commands = []
    if crates := [c.name for c in components if c.language == "Rust"]:
        commands.append(["cargo", "test", *(part for name in crates for part in ("-p", name))])
    if "go.mod" in known and (folders := sorted({PurePosixPath(t).parent.as_posix() for t in tests if t.endswith("_test.go")})):
        commands.append(["go", "test", *(f"./{folder}" for folder in folders)])
    if python := [t for t in tests if re.search(r"(?:^|/)test_[^/]+\.py$|_test\.py$", t)]:
        commands.append(["pytest", *python])
    return commands


def affected(root, project, files):
    components, known = scan(root, project), set(project_files(root))
    by_name = {c.name: c for c in components}
    tests = {c.name: _tests(c, known) for c in components}
    home = {path: c.name for c in components for path in
            [*tests[c.name], *(f"{c.source}/{f.name}".lstrip("./") for f in c.files)]}
    changed, loose = {}, []
    for name in files:
        near = [c for c in components if c.path.strip("./") and name.startswith(c.path.strip("/") + "/")]
        own = home.get(name) or (max(near, key=lambda c: len(c.path)).name if near else "")
        if own:
            changed.setdefault(own, []).append(name)
        else:
            loose.append(name)
    seen, rounds = set(changed), [list(changed)]
    while rounds[-1]:
        rounds.append(sorted({user for name in rounds[-1] for user in by_name[name].used_by if user in by_name} - seen))
        seen.update(rounds[-1])
    first = [by_name[name] for names in rounds[:2] for name in names]
    run = list(dict.fromkeys(path for c in first for path in tests[c.name]))
    commands = _commands(first, run, known)
    covered = {"cargo": ".rs", "go": ".go", "pytest": ".py"}
    rest = [t for t in run if not t.endswith(tuple(covered[c[0]] for c in commands) or "\0")]
    found = {"changed": changed, "uses_it": rounds[1] if len(rounds) > 1 else [],
             "uses_it_indirectly": [name for names in rounds[2:] for name in names], "commands": commands,
             "more_tests": rest[:TESTS] + ([f"and {len(rest) - TESTS} more"] if len(rest) > TESTS else []),
             "outside_components": loose, "untouched": len(components) - len(seen)}
    return {key: value for key, value in found.items() if value or key in {"changed", "untouched"}}
