"""Reads the crates of a Cargo workspace."""
import re

try:
    import tomllib
except ModuleNotFoundError:  # Python before 3.11
    tomllib = None

from .base import Component, Source, Type, listed, pieces

ITEM = re.compile(r"^(?:pub(?:\([^)]*\))? +(?:(?:async|unsafe|const|extern(?: \"\w+\")?) +)*"
                  r"(?:struct|enum|trait|fn|type|union|const|static) +|macro_rules! +)(?:mut +)?(\w+)", re.M)


def _toml(path):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Could not read {path.name} in {path.parent.name}: {error}") from None


def _about(text):
    """The first paragraph of the file's //! comment, cut at a sentence when it is long."""
    lines = []
    for line in text.lstrip("\ufeff").splitlines():
        line = line.strip()
        if line.startswith("//!") and line[3:].strip():
            lines.append(line[3:].strip())
        elif lines or (line and not line.startswith(("//", "#!["))):
            break
    about = " ".join(lines)
    if len(about) > 220:
        cut = about.rfind(". ", 0, 220)
        about = about[:cut + 1] if cut > 0 else about[:217].rstrip() + "..."
    return about


def _code(text):
    """The file without comments and without the test module at its end."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return re.split(r"^#\[cfg\(test\)\]\s*mod \w+ *\{", text, maxsplit=1, flags=re.M)[0]


def _tree(text, at):
    """Paths of the `a::{b, c::d}` that starts at `at`, as tuples, and where it ends."""
    word = re.compile(r"\s*(?:r#)?(\w+|\*)").match(text, at)
    if word:
        after = re.compile(r"\s*::\s*(?=[\w{*])").match(text, word.end())
        if not after:
            return [(word[1],)], word.end()
        rest, end = _tree(text, after.end())
        return [(word[1], *path) for path in rest], end
    paths, at = [], text.index("{", at) + 1
    while at < len(text):
        gap = re.compile(r"(?:\s|,|\bas\s+\w+)*").match(text, at)
        at = gap.end()
        if at >= len(text) or text[at] == "}" or not re.match(r"[\w{*]", text[at]):
            return paths, at + 1
        inner, at = _tree(text, at)
        paths += inner
    return paths, at


def _module(name):
    """a/b.rs and a/b/mod.rs are the module (a, b); lib.rs and main.rs are the root."""
    parts = name.removesuffix(".rs").split("/")
    if parts[-1] == "mod" or (len(parts) == 1 and parts[0] in {"lib", "main"}):
        parts.pop()
    return tuple(parts)


def _link(files, codes, crate):
    """Fill in which file uses which, through module paths and re-exported names."""
    modules, owners = {}, {}
    for file in files:
        modules.setdefault(_module(file.name), file.name)
        for item in file.items:
            owners.setdefault(item, []).append(file.name)

    def target(path):
        for n in range(len(path), -1, -1):
            if path[:n] not in modules:
                continue
            home, rest = modules[path[:n]], path[n:]
            own = next(f.items for f in files if f.name == home)
            if rest and rest[0] not in own:
                # A name that its module only passes on: use the one file that defines it.
                below = [o for o in owners.get(rest[0], []) if _module(o)[:n] == path[:n]]
                if len(below) == 1:
                    return below[0]
            return home if n else None
        return None

    for file in files:
        if file.name == "lib.rs":
            continue  # it names every module to pass it on
        here, code, uses = _module(file.name), codes[file.name], set()
        # The root file names its modules without `crate::`.
        roots = ["crate", "super", "self", crate, *([] if here else sorted({m[0] for m in modules if m}))]
        starts = r"(?<!::)\b(?:" + "|".join(map(re.escape, roots)) + r")\s*::\s*(?=[\w{*])"
        end = 0
        for match in re.finditer(starts, code):
            if match.start() < end:
                continue
            paths, end = _tree(code, match.start())
            for path in paths:
                base = here
                if path[0] in {"crate", crate}:
                    base, path = (), path[1:]
                elif path[0] == "self":
                    path = path[1:]
                while path and path[0] == "super":
                    base, path = base[:-1], path[1:]
                found = target(base + path)
                if found and found != file.name:
                    uses.add(found)
        file.uses = sorted(uses)


# Reading types. This knows how rustfmt lays code out, not the whole language: what it cannot read it leaves out.

TYPE = re.compile(r"^(pub(?:\([^)]*\))? +)?(?:unsafe +)?(struct|enum|trait) +(\w+)([^;{(]*)([;{(])", re.M)
FUNCTION = r"(?:(?:async|const|unsafe|extern(?: \"\w+\")?) +)*fn +(\w+)"
COLLECTIONS = {"Vec", "VecDeque", "HashSet", "BTreeSet", "IndexSet", "BinaryHeap", "LinkedList"}
TABLES = {"HashMap", "BTreeMap", "IndexMap"}
WRAPPERS = {"Box", "Arc", "Rc", "Weak", "Mutex", "RwLock", "RefCell", "Cell", "OnceCell", "OnceLock", "Cow", "PhantomData"}


def _bare(text):
    """A field or variant without its attributes and `pub`."""
    while text.startswith("#["):
        depth = 0
        for n, char in enumerate(text):
            depth += (char == "[") - (char == "]")
            if char == "]" and depth == 0:
                break
        text = text[n + 1:].strip()
    return re.sub(r"^pub(?:\([^)]*\))? +", "", text)


def _type(text, many=False):
    """A short form of a Rust type, and the (path, name, in a collection) of every type it holds."""
    text = re.sub(r"^(?:&|'\w+\b|mut\b|dyn\b|impl\b|\s)+", "", text.strip())
    if re.match(r"(?:unsafe +|extern +(?:\"\w+\" +)?)*fn *\(|(?:\w+::)*Fn(?:Mut|Once)? *\(|for *<", text):
        return "function", []
    if text.startswith("["):
        inner, held = _type(pieces(text[1:text.rfind("]")], ";")[0], True)
        return listed(inner), held
    if text.startswith("("):
        parts = [_type(p, many) for p in pieces(text[1:text.rfind(")")])]
        return " and ".join(p[0] for p in parts) or "nothing", [h for p in parts for h in p[1]]
    path = re.match(r"(?:::)?((?:\w+::)*)(\w+)(?:<(.*)>)?", text, re.S)
    if not path:
        return "other", []
    name, inside = path[2], [p for p in pieces(path[3] or "") if not p.startswith("'")]
    if inside and name in COLLECTIONS:
        short, held = _type(inside[0], True)
        return listed(short), held
    if len(inside) > 1 and name in TABLES:
        key, value = _type(inside[0], True), _type(inside[1], True)
        return f"{key[0]} to {value[0]}", key[1] + value[1]
    if inside and name == "Option":
        short, held = _type(inside[0], many)
        return short + "?", held
    if inside and name in WRAPPERS:
        return _type(inside[-1], many)
    return name, [(path[1], name, many)] + [h for p in inside for h in _type(p, many)[1]]


def _block(code, at):
    """What stands between the brace at `at` and its end: on the same line, or at the first line that closes it."""
    line = code[at:].partition("\n")[0]
    if line.count("{") == line.count("}"):
        return line[1:line.rfind("}")]
    end = code.find("\n}", at)
    return code[at + 1:end if end >= 0 else len(code)]


def _described(text):
    """The /// comment of each type in the original text."""
    found = {}
    for lines, name in re.findall(r"^((?:///[^\n]*\n)+)(?:(?:#\[|[ \t)\]])[^\n]*\n)*(?:pub(?:\([^)]*\))? +)?(?:unsafe +)?"
                                  r"(?:struct|enum|trait) +(\w+)", text, re.M):
        found[name] = _about(re.sub(r"^///", "//!", lines, flags=re.M))
    return found


def _types(files, codes, texts, crate):
    """Every type of one crate with its members and its links to others."""
    found, held = {}, {}
    for name, code in codes.items():
        about = _described(texts[name])
        for match in TYPE.finditer(code):
            visible, kind, title, _, opening = match.groups()
            made = Type(title, kind, name, (visible or "").strip() == "pub", about.get(title, ""))
            inner, links = "", []
            if opening == "{":
                inner = _block(code, match.end() - 1)
            elif opening == "(":
                depth = 0
                for end in range(match.end() - 1, len(code)):
                    depth += (code[end] == "(") - (code[end] == ")")
                    if depth == 0:
                        inner = code[match.end():end]
                        break
            if kind == "trait":
                made.functions = re.findall(FUNCTION + r"\s*[<(]", inner)
            else:
                for number, part in enumerate(map(_bare, pieces(inner))):
                    if kind == "enum":
                        variant = re.match(r"(\w+)\s*(?:\((.*)\)|\{(.*)\})?", part, re.S)
                        if not variant:
                            continue
                        made.fields.append((variant[1], ""))
                        content = pieces(variant[2] or "") + [p.partition(":")[2] for p in map(_bare, pieces(variant[3] or ""))]
                        links += [h for p in content for h in _type(_bare(p))[1]]
                    else:
                        label, colon, value = part.partition(":") if opening == "{" else (str(number), ":", part)
                        if colon:
                            short, inside = _type(value)
                            made.fields.append((label.strip().removeprefix("r#"), short))
                            links += inside
            found.setdefault((name, title), made)
            held.setdefault((name, title), links)

    by_name, uses = {}, {f.name: f.uses for f in files}
    for key in found:
        by_name.setdefault(key[1], []).append(key)
    modules = {part for f in files for part in _module(f.name)}

    def own(file, path, title):
        """The type of this crate that `path::title` means in `file`, if it is one."""
        first = path.split("::")[0]
        if first and first not in {"crate", "super", "self", crate, *modules}:
            return None
        if (file, title) in found:
            return found[file, title]
        elsewhere = r"^\s*(?:pub(?:\([^)]*\))? +)?use +(?!(?:crate|super|self|" + re.escape(crate) + r")\b)[^;]*\b" + title + r"\b"
        if not first and re.search(elsewhere, codes[file], re.M):
            return None
        near = [k for k in by_name.get(title, []) if k[0] in uses[file] or not _module(file) or "::*" in codes[file]]
        return found[near[0]] if len(near) == 1 else None

    for (file, _), made in list(found.items()):
        for path, title, many in held[file, made.name]:
            other = own(file, path, title)
            if other and other is not made:
                made.holds[other.name] = "many" if many or made.holds.get(other.name) else ""
    for file, code in codes.items():
        named = set(re.findall(r"\b(\w+)::", code))
        for match in re.finditer(r"^(?:unsafe +)?impl\b", code, re.M):
            opening = code.find("{", match.end())
            header = code[match.end():opening].strip()
            if header.startswith("<"):
                depth = 0
                for n, char in enumerate(header.replace("->", "  ")):
                    depth += (char == "<") - (char == ">")
                    if depth == 0:
                        break
                header = header[n + 1:]
            header = re.split(r"\bwhere\b", header)[0]
            *trait, target = re.split(r"\sfor\s(?!<)", header, maxsplit=1)
            target = re.match(r"\s*&?\s*((?:\w+::)*)(\w+)", target)
            made = target and own(file, target[1], target[2])
            if not made:
                continue
            if not trait:
                made.functions += [f for f in re.findall(r"^ *pub(?:\([^)]*\))? +" + FUNCTION, _block(code, opening), re.M)
                                   if f not in made.functions]
                continue
            path = re.match(r"\s*!?((?:\w+::)*)(\w+)", trait[0])
            known = path and own(file, path[1], path[2])
            if known and known.kind == "trait":
                if known.name not in made.implements:
                    made.implements.append(known.name)
            elif path:
                made.outside.append((path[2], named))  # scan() knows the traits of the other crates
    return list(found.values())


def _sources(folder, crate):
    """(files, tests, types) of one crate."""
    src, files, tests, codes, texts = folder / "src", [], [], {}, {}
    for path in sorted(src.rglob("*.rs"), key=lambda p: p.relative_to(src).as_posix()):
        name, text = path.relative_to(src).as_posix(), path.read_text(encoding="utf-8", errors="replace")
        if "tests" in name.split("/")[:-1] or re.search(r"(?:^|[/_])tests?\.rs$", name):
            if not name.endswith("/mod.rs"):
                tests.append(Source("src/" + name, _about(text)))
            continue
        codes[name], texts[name] = _code(text), text
        files.append(Source(name, _about(text), list(dict.fromkeys(ITEM.findall(codes[name])))))
    _link(files, codes, crate.replace("-", "_"))
    for kind in ("tests", "examples", "benches"):
        for path in (folder / kind).glob("*.rs"):
            tests.append(Source(f"{kind}/{path.name}", _about(path.read_text(encoding="utf-8", errors="replace"))))
    return files, sorted(tests, key=lambda t: t.name), _types(files, codes, texts, crate.replace("-", "_"))


def scan(project, root):
    """Every crate of the workspace in `root`, a folder of the project."""
    if tomllib is None:
        raise ValueError("Maps of Rust code need Python 3.11 or newer.")
    top = _toml(root / "Cargo.toml")
    workspace = top.get("workspace", {})
    left_out = {f.resolve() for pattern in workspace.get("exclude", []) for f in root.glob(pattern)}
    folders = [root] if "package" in top else []
    for member in workspace.get("members", []):
        folders += sorted(f for f in root.glob(member) if (f / "Cargo.toml").is_file() and f.resolve() not in left_out)
    crates = {}
    for folder in dict.fromkeys(folders):
        manifest = _toml(folder / "Cargo.toml")
        if "package" in manifest:
            crates[manifest["package"]["name"]] = folder, manifest
    shared, found = workspace.get("dependencies", {}), []
    for name, (folder, manifest) in sorted(crates.items()):
        uses, libraries = set(), set()
        for table in [manifest, *manifest.get("target", {}).values()]:
            for key, spec in table.get("dependencies", {}).items():
                if isinstance(spec, dict) and spec.get("workspace"):
                    spec = shared.get(key, {})
                package = spec.get("package", key) if isinstance(spec, dict) else key
                (uses if package in crates else libraries).add(package)
        files, tests, types = _sources(folder, name)
        root_file = next((f for n in ("lib.rs", "main.rs") for f in files if f.name == n), None)
        about = (root_file.about if root_file else "") or manifest["package"].get("description", "")
        path = folder.relative_to(project).as_posix()
        found.append(Component(name, path, about if isinstance(about, str) else "", sorted(uses - {name}), sorted(libraries),
                               files, tests, types, language="Rust", source="src" if path == "." else f"{path}/src"))
    traits = {(t.name, c.name.replace("-", "_")): c.name for c in found for t in c.types if t.kind == "trait"}
    for component in found:
        for made in component.types:
            made.outside = sorted({f"implements {trait} ({home})" for trait, named in made.outside
                                   for (title, crate), home in traits.items()
                                   if title == trait and crate in named and home in component.uses})
    return found
