"""Reads Java."""
import re

from .base import File, Type, angle_type, comment_above, comment_on_top, mask, pairs, pieces, statements

SUFFIXES = (".java",)
SHORT = "java"
PACKAGES = True
DOCS = ("package-info.java",)
ENTRIES = ("Main.java", "Application.java", "App.java")
LISTS = {"List", "ArrayList", "LinkedList", "Set", "HashSet", "TreeSet", "LinkedHashSet", "Collection", "Iterable", "Queue", "Deque",
         "ArrayDeque", "Stream", "Iterator", "EnumSet", "CopyOnWriteArrayList", "PriorityQueue"}
TABLES = {"Map", "HashMap", "TreeMap", "LinkedHashMap", "ConcurrentHashMap", "ConcurrentMap", "EnumMap", "SortedMap", "Multimap"}
WRAPPERS = {"Supplier", "Future", "CompletableFuture", "Provider", "AtomicReference", "WeakReference", "ThreadLocal", "Lazy", "Mono", "Flux"}
MARK = r"@(?!interface\b)[\w.]+(?:\s*\((?:[^()]|\([^()]*\))*\))?"  # an annotation
NOISE = MARK + (r"|\b(?:public|private|protected|static|final|volatile|transient|abstract|synchronized|native|default|strictfp)\b"
                r"|\b(?:non-)?sealed\b|\?\s*(?:extends|super)\b")
KIND = re.compile(r"(?<![\w.@])(@interface|interface|class|enum|record)\s+(\w+)(.*)", re.S)
OWN = {"java", "javax", "jdk", "sun"}


def language(_):
    return "Java"


def is_manifest(project, path):
    return path.rpartition("/")[2] in {"pom.xml", "build.gradle", "build.gradle.kts"}


def manifest(project, path):
    text, folder = project.text(path), path.rpartition("/")[0]
    if path.endswith("pom.xml"):
        text = re.sub(r"<(parent|dependencies|build|profiles|dependencyManagement)>.*?</\1>", "", text, flags=re.S)
        name = re.search(r"<artifactId>\s*([^<]+?)\s*<", text)
        about = re.search(r"<description>\s*([^<]+?)\s*<", text)
    else:
        settings = "".join(project.text(f"{folder}/{n}" if folder else n) for n in ("settings.gradle", "settings.gradle.kts"))
        name = re.search(r"rootProject\.name\s*=\s*[\"']([^\"']+)", settings)
        about = re.search(r"^\s*description\s*=?\s*[\"']([^\"']+)", text, re.M)
    return name[1] if name else "", " ".join(about[1].split()) if about else ""


def _type(text, many=False):
    return angle_type(text, LISTS, TABLES, WRAPPERS, {"Optional"}, NOISE, many)


def read(project, paths, units):
    files, code, package, raw = {p: File(p) for p in paths}, {}, {}, {}
    known, siblings = {}, {}  # full name -> (file, name); package -> {name: (file, name)}
    for path, file in files.items():
        text = project.text(path)
        code[path] = mask(text, "java")
        found = re.search(r"^[ \t]*package\s+([\w.]+)\s*;", code[path], re.M)
        package[path] = found[1] if found else ""
        raw[path] = list(_types(path, text, code[path]))
        file.types = [made for made, _ in raw[path]]
        file.items = [made.name for made in file.types]
        file.about = comment_on_top(text, code[path]) or next((t.about for t in sorted(file.types, key=lambda t: not t.public)), "")
        for name in file.items:
            known[f"{package[path]}.{name}"] = path, name
            siblings.setdefault(package[path], {})[name] = path, name
    for path, file in files.items():
        scope = dict(siblings.get(package[path], {}))
        for static, name in re.findall(r"^[ \t]*import\s+(static\s+)?([\w.]+(?:\.\*)?)\s*;", code[path], re.M):
            name = name.rpartition(".")[0] if static else name
            if name.removesuffix(".*") in siblings and name.endswith(".*"):
                scope.update(siblings[name.removesuffix(".*")])
            elif name in known:
                scope[name.rpartition(".")[2]] = known[name]
                file.uses.add(known[name][0])
            elif name.rpartition(".")[0] in known:  # a type inside another
                file.uses.add(known[name.rpartition(".")[0]][0])
            elif name.partition(".")[0] not in OWN:
                file.libraries.add(".".join(p for p in name.split(".")[:3] if p.islower()))
        words = set(re.findall(r"(?<![.\w])([A-Z]\w*)", re.sub(r"^[ \t]*import\s[^\n]*", "", code[path], flags=re.M)))
        file.uses |= {home for name, (home, _) in scope.items() if name in words and home != path}
        for made, links in raw[path]:
            made.links = [(relation, scope[name], many) for relation, name, many in links if name in scope]
    return files


def _types(path, text, code):
    """Each top-level type with its unresolved links: (relation, name, many)."""
    closes = pairs(code)
    for at, head_end, start, end in statements(code, closes):
        head = re.sub(MARK, lambda m: " " * len(m[0]), code[at:head_end])
        match = KIND.search(head)
        if start is None or not match:
            continue
        kind, name, rest = match.groups()
        at += len(code[at:head_end]) - len(code[at:head_end].lstrip())
        made = Type(name, "annotation" if kind == "@interface" else kind, path, bool(re.search(r"\bpublic\b", head[:match.start()])),
                    comment_above(text, code, at))
        links, rest = [], _without_parameters(rest)
        if kind == "record" and "(" in rest:
            for part in pieces(rest[rest.index("(") + 1:rest.rindex(")")]):
                _field(made, links, part)
            rest = rest[rest.rindex(")") + 1:]
        for relation, names in re.findall(r"\b(extends|implements)\s+(.*?)(?=\b(?:implements|permits)\b|$)", rest, re.S):
            links += [(relation, held[0][0], False) for part in pieces(names) if (held := _type(part)[1])]
        if kind == "enum":
            stop, at = start, start  # the constants end at the first ; outside brackets
            while stop < end and code[stop] != ";":
                stop = closes.get(stop, stop) + 1
            made.fields = [(m[1], "") for p in pieces(code[at:stop], angles=False) if (m := re.match(r"(?:" + MARK + r"\s*)*([A-Za-z_]\w*)", p))]
            start = min(stop + 1, end)
        for a, b, _, _ in statements(code, closes, start, end):
            part = re.sub(MARK, " ", code[a:b]).strip()
            before = part.partition("=")[0]
            called = re.search(r"(\w+)\s*\(", before)
            if not part or part == "static" or KIND.search(part.partition("(")[0]):
                continue
            if called:
                shown = "private" not in before if kind in {"interface", "@interface"} else re.search(r"\bpublic\b", before)
                if called[1] != name and shown and called[1] not in made.functions:
                    made.functions.append(called[1])
            elif not re.search(r"\bstatic\b", before) and kind not in {"interface", "@interface"}:  # those only hold constants
                _field(made, links, part)
        # getName() and setName() say no more than the field.
        stored = {name.lower() for name, _ in made.fields}
        made.functions = [f for f in made.functions if not re.match(r"(?:get|set|is)[A-Z]", f) or re.sub(r"^(?:get|set|is)", "", f).lower() not in stored]
        yield made, links


def _without_parameters(rest):
    """`<T extends Good> extends Base` without its first part."""
    if not rest.lstrip().startswith("<"):
        return rest
    depth = 0
    for n, char in enumerate(rest):
        depth += (char == "<") - (char == ">")
        if char == ">" and depth == 0:
            return rest[n + 1:]
    return ""


def _field(made, links, part):
    part = re.sub(NOISE, " ", part.partition("=")[0]).replace("...", "[] ").strip()
    match = re.match(r"(.+?[\s>\]])\s*(\w+(?:\s*,\s*\w+)*)\s*(\[\])?$", part, re.S)
    if match:
        short, held = _type(match[1].strip() + (match[3] or ""))
        made.fields += [(n.strip(), short) for n in match[2].split(",")]
        links += [("holds", *h) for h in held]
