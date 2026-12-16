"""Names places that are often bloat, in the files a module changed: hints for whoever hunts, never a reason to refuse or to delete."""
from collections import Counter, defaultdict
from pathlib import Path
import re

LONG = 800  # lines with something on them, in a file that is no test
BLOCK = 10  # lines that are the same in two places
MOST = 25
WORD = re.compile(r"\w+")
OUTSIDE = {"main", "lib", "mod", "index", "init", "default", "setup", "app"}  # names that something outside the code calls
LARGEST = 1_000_000  # bytes of a file that is read to see who uses what


def _short(line):
    """Whether a line says too little to count as repeated: brackets, imports, comments."""
    return len(line) < 4 or not WORD.search(line) or re.match(r"(?:import|from|use|using|#include|package|//|#|\*|/\*|--)", line)


def _blocks(text):
    """(number of its first line, what stands for its text) of each run of BLOCK lines that say something."""
    said = [(n, " ".join(line.split())) for n, line in enumerate(text.splitlines(), 1)]
    said = [(n, line) for n, line in said if not _short(line)]
    return [(said[i][0], hash(tuple(line for _, line in said[i:i + BLOCK]))) for i in range(len(said) - BLOCK + 1)]


def _marked(text, name):
    """Whether something stands right above or before the name that hands it to a framework, a compiler or another language."""
    lines = text.splitlines()
    at = next((n for n, line in enumerate(lines) if re.search(rf"\b{re.escape(name)}\b", line)), 0)
    above = next((line.strip() for line in reversed(lines[:at]) if line.strip()), "")
    return above.startswith(("@", "#[", "[[")) or lines[at].strip().startswith("@") or 'extern "C"' in lines[at]


def hints(root, components, changed, everything=()):
    """One line for each place. `changed` are the files to look at; everything else is only read to see who uses them."""
    root, texts, owner = Path(root), {}, {}
    for component in components:
        for kind, files in (("code", component.files), ("test", component.tests)):
            for file in files:
                name = f"{component.source}/{file.name}".lstrip("/") if kind == "code" else file.name
                path = next((p for p in (name, f"{component.path}/{file.name}".lstrip("/"), file.name) if (root / p).is_file()), None)
                if path and path not in texts:
                    texts[path] = (root / path).read_text(encoding="utf-8", errors="replace")
                    owner[path] = (kind, file, component)
    look = [p for p in texts if p in changed and owner[p][0] == "code"]
    if not look:
        return []
    found, words = [], Counter(word for text in texts.values() for word in WORD.findall(text))
    for name in everything:  # templates, settings, pages and languages without a reader use names too
        try:
            if name in texts or name.endswith((".md", ".lock")) or (root / name).stat().st_size > LARGEST:
                continue
            data = (root / name).read_bytes()
        except OSError:
            continue
        if b"\0" not in data[:8192]:
            words.update(WORD.findall(data.decode("utf-8", errors="replace")))
    begins = tuple(word for word in words if word.endswith("_") and len(word) > 3)  # 'handle_' + kind

    for path in look:
        count = sum(bool(line.strip()) for line in texts[path].splitlines())
        if count > LONG:
            found.append(f"{path}: {count} lines")
        for item in owner[path][1].items:
            name = (WORD.findall(item) or [""])[-1]
            if words[name] == 1 and name.lower() not in OUTSIDE and not name.startswith(("_", *begins)) and not _marked(texts[path], name):
                found.append(f"{path}: no use of {name} found")

    users = defaultdict(list)
    for component in components:
        for kind in component.types:
            for name in kind.implements:
                users[component.name, name].append(kind.name)
            for link in kind.outside:
                if far := re.fullmatch(r"implements (\S+) \((.+)\)", link):
                    users[far[2], far[1]].append(kind.name)
    for path in look:
        _, file, component = owner[path]
        for kind in component.types:
            if kind.kind in ("trait", "interface") and kind.file == file.name and len(users[component.name, kind.name]) == 1:
                found.append(f"{path}: {kind.kind} {kind.name} has one implementation, {users[component.name, kind.name][0]}")

    first, told = {}, set()
    for path, (kind, *_) in owner.items():
        if kind != "code":
            continue
        for line, block in _blocks(texts[path]):
            where, at = first.setdefault(block, (path, line))
            if (where, path) not in told and (where != path or line > at + BLOCK) and (path in look or where in look):
                told |= {(where, path), (path, where)}
                found.append(f"{path}:{line} and {where}:{at} have the same {BLOCK} lines or more")
    return found[:MOST] + ([f"and {len(found) - MOST} more"] if len(found) > MOST else [])
