"""Reads Go."""
import re

from .base import File, Type, comment_above, comment_on_top, listed, mask, optional, pairs, pieces

SUFFIXES = (".go",)
SHORT = "go"
PACKAGES = True  # every folder is a package of its own
DOCS = ("doc.go",)
ENTRIES = ("main.go",)
FUNC = re.compile(r"^func\s+(?:\(\s*(?:\w+\s+)?\*?\s*(\w+)[^)]*\)\s*)?(\w+)", re.M)
GROUP = re.compile(r"^(type|var|const)\s+\(", re.M)
TYPE = re.compile(r"(?:^type[ \t]+|^\t)(\w+)(?:\[[^\]\n]*[ \t][^\]\n]*\])?[ \t]+(=[ \t]*)?(struct\b|interface\b)?([^\n]*)", re.M)


def language(_):
    return "Go"


def is_manifest(project, path):
    return path.rpartition("/")[2] == "go.mod"


def _module(project, path):
    found = re.search(r"^module\s+(\S+)", project.text(path), re.M)
    return found[1].strip('"') if found else ""


def manifest(project, path):
    return re.sub(r"/v\d+$", "", _module(project, path)), ""


def _type(text, many=False):
    """A short form of a type, and the (package, name, in a collection) of every type it holds."""
    text = text.strip()
    if text.startswith("*"):
        return _type(text[1:], many)
    if text.startswith("map["):
        depth = 0
        for n, char in enumerate(text):
            depth += (char == "[") - (char == "]")
            if char == "]" and depth == 0:
                break
        key, value = _type(text[4:n], True), _type(text[n + 1:], True)
        return f"{key[0]} to {value[0]}", key[1] + value[1]
    if match := re.match(r"\[[^\]]*\]", text):
        short, held = _type(text[match.end():], True)
        return listed(short), held
    if match := re.match(r"(?:<-\s*)?chan\b\s*(?:<-)?", text):
        short, held = _type(text[match.end():], True)
        return f"channel of {short}", held
    if re.match(r"func\b", text):
        return "function", []
    if match := re.match(r"(struct|interface)\b", text):
        return "any" if match[1] == "interface" else "object", []
    match = re.match(r"(?:(\w+)\.)?(\w+)(?:\[(.*)\])?", text, re.S)
    if not match:
        return "other", []
    inside = pieces(match[3] or "")
    if inside and match[2] in {"Null", "Optional", "Option"}:
        short, held = _type(inside[0], many)
        return optional(short), held
    return match[2], [(match[1] or "", match[2], many)] + [h for p in inside for h in _type(p, many)[1]]


def _groups(code, closes, word):
    """(start, end) of the inside of each `type (...)`, `var (...)` or `const (...)`."""
    return [(m.end(), closes.get(m.end() - 1, len(code))) for m in GROUP.finditer(code) if m[1] == word]


def read(project, paths, units):
    files = {p: File(p) for p in paths}
    code = {p: mask(project.text(p), "go") for p in paths}
    closes = {p: pairs(code[p]) for p in paths}
    folder = {p: p.rpartition("/")[0] for p in paths}
    modules = {_module(project, path): home for home, path in units.items()}
    named = {}  # path -> what it defines. Two files with build tags can define the same name.
    homes, methods, packages = {}, {}, {}  # homes: (folder, name) -> file; packages: folder -> its files
    for path in paths:
        if not path.endswith("_test.go"):
            packages.setdefault(folder[path], []).append(path)
        names = []
        for receiver, name in FUNC.findall(code[path]):
            if receiver:
                methods.setdefault((folder[path], receiver), []).append(name)
            elif name != "init":
                names.append(name)
        names += re.findall(r"^(?:type|var|const)[ \t]+(\w+)", code[path], re.M)
        for word in ("type", "var", "const"):
            for start, end in _groups(code[path], closes[path], word):
                names += re.findall(r"^\t(\w+)", code[path][start:end], re.M)
        named[path] = [n for n in dict.fromkeys(names) if n != "_"]
        for name in named[path]:
            homes.setdefault((folder[path], name), path)

    imports = {path: _imports(project, path, code[path], files[path], modules, packages) for path in paths}
    raw = []
    for path, file in files.items():
        here, body = folder[path], code[path]
        about = comment_on_top(project.text(path), body)
        file.about = re.sub(r"^(?:Package|Command) \w+ (\w)", lambda m: m[1].upper(), about)
        file.items = [n for n in named[path] if n[:1].isupper()] or named[path]
        for alias, target in imports[path].items():
            used = {homes.get((target, name)) for name in re.findall(r"(?<![.\w])" + re.escape(alias) + r"\.(\w+)", body)} - {None}
            file.uses |= used or set(sorted(packages.get(target, []))[:1])
        # Names of methods, fields and keys are no links, even when a type has the same name.
        plain = re.sub(r"^func\s*\([^)]*\)\s*\w+|^[ \t]+\w+(?:[ \t]*,[ \t]*\w+)*(?=[ \t]+[\w*\[])|\b\w+(?=\s*:(?!=))", lambda m: (
            re.sub(r"\w+$", "", m[0]) if m[0].startswith("func") else m[0] if re.match(r"\s+(?:return|case|go|defer|range|else|var)\b", m[0]) else ""),
            _without_methods(body, closes[path]), flags=re.M)
        for name in set(re.findall(r"(?<![.\w])(\w+)", plain)) - {*named[path]}:  # files of one package need no import
            if homes.get((here, name), path) != path:
                file.uses.add(homes[here, name])
        for made, links in _types(path, project.text(path), body, closes[path]):
            own = methods.get((here, made.name), [])
            made.functions += [n for n in dict.fromkeys(own) if n[:1].isupper()]
            file.types.append(made)
            raw.append((path, made, links, set(own)))

    where = {(folder[p], t.name): (p, t) for p, f in files.items() for t in f.types}
    for path, made, links, own in raw:
        for relation, package, name, many in links:
            home = imports[path].get(package) if package else folder[path]
            if (home, name) in where:
                made.links.append((relation, (where[home, name][0], name), many))
        near = {folder[path], *imports[path].values()}
        for (home, name), (file, other) in where.items() if own else ():
            # A Go type satisfies an interface by having its methods. Nothing says so in the code.
            if home in near and other.kind == "interface" and other.functions and set(other.functions) <= own:
                made.links.append(("implements", (file, name), False))
    return files


def _without_methods(code, closes):
    """The code without the names that interfaces ask for."""
    for match in reversed(list(re.finditer(r"\binterface\s*\{", code))):
        end = closes.get(match.end() - 1, len(code))
        code = code[:match.end()] + re.sub(r"^[ \t]*\w+(?=\()", "", code[match.end():end], flags=re.M) + code[end:]
    return code


def _imports(project, path, code, file, modules, packages):
    """{name in this file: folder} for packages of the project. Notes the libraries."""
    found = {}
    for block in re.finditer(r"^import\s+(?:\((.*?)^\)|[^\n(]+)", code, re.M | re.S):
        lines = project.text(path)[block.start():block.end()].removeprefix("import")
        for alias, wanted in re.findall(r'^[\s(]*(?:([\w.]+)\s+)?"([^"\n]+)"', lines, re.M):
            module = max((m for m in modules if m and (wanted == m or wanted.startswith(m + "/"))), key=len, default=None)
            if module is None:
                if "." in wanted.partition("/")[0]:
                    file.libraries.add("/".join(wanted.split("/")[:3]))
                continue
            target = "/".join(part for part in (modules[module], wanted[len(module) + 1:]) if part)
            name = next((m[1] for p in packages.get(target, []) if (m := re.search(r"^package\s+(\w+)", project.text(p), re.M))), "")
            found[alias or name or target.rpartition("/")[2]] = target
    return found


def _types(path, text, code, closes):
    """Each type with its unresolved links: (relation, package, name, many)."""
    groups = _groups(code, closes, "type")
    for match in TYPE.finditer(code):
        name, alias, body, rest = match.groups()
        if match[0].startswith("\t") and not any(a <= match.start() < b for a, b in groups):
            continue
        if any(a <= match.start() < b and code.count("{", a, match.start()) > code.count("}", a, match.start()) for a, b in groups):
            continue  # a field of a struct in the group
        made, links = Type(name, body or "type", path, name[:1].isupper(), comment_above(text, code, match.start())), []
        if body:
            opening = code.find("{", match.start(3))
            end = closes.get(opening, len(code))
            lines = code[opening + 1:end].split("\n") if opening >= 0 and end < len(code) else []  # a body that never ends is broken code
            depth = 0
            for line in lines:
                line, inner = re.sub(r"\s*[`\"].*$", "", line).strip(), depth
                depth += line.count("{") - line.count("}") + line.count("(") - line.count(")")
                if not line or inner or line[0] in "})":
                    continue
                method, field = re.match(r"(\w+)\(", line), re.match(r"((?:\w+\s*,\s*)*\w+)\s+(\S.*)", line)
                if body == "interface":
                    if method:
                        made.functions.append(method[1])
                    elif re.fullmatch(r"(?:\w+\.)?\w+", line):
                        links += [("extends", *h) for h in _type(line)[1]]
                elif field:
                    short, held = _type(field[2])
                    made.fields += [(n.strip(), short) for n in field[1].split(",")]
                    links += [("holds", *h) for h in held]
                else:  # an embedded type, which lends its methods
                    short, held = _type(line)
                    made.fields.append((short, "embedded"))
                    links += [("holds", *h) for h in held]
        elif alias:
            continue
        else:
            for start, end in _groups(code, closes, "const"):
                if re.search(r"^\t\w+[ \t]+" + name + r"[ \t]*=", code[start:end], re.M):
                    made.kind = "enum"
                    made.fields += [(n, "") for n in re.findall(r"^\t([A-Za-z]\w*)", code[start:end], re.M)]
            links += [("holds", *h) for h in _type(rest)[1]]
        yield made, links
