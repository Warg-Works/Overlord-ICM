"""Pure parse/render/position logic for overlord/docs/roadmap.md (no I/O)."""
import re
from dataclasses import dataclass

ITEM = re.compile(r"^(?P<prefix>### |- |  - )\[(?P<mark>[ xX])\] (?P<id>\d+(?:\.\d+){1,3}) (?P<rest>.*)$")
VERSION = re.compile(r"^Version: (\d+\.\d+\.\d+\.\d+)$")
KINDS = {2: "module", 3: "feature", 4: "task"}
PREFIXES = {"module": "### ", "feature": "- ", "task": "  - "}


class RoadmapError(ValueError):
    pass


@dataclass
class Item:
    id: str
    done: bool
    title: str
    fields: dict
    line: int

    @property
    def kind(self):
        return KINDS[self.id.count(".") + 1]

    @property
    def parent(self):
        return self.id.rpartition(".")[0] or None

    def _snapshot(self):
        return (self.done, self.title, dict(self.fields))

    def _render(self):
        mark = "x" if self.done else " "
        rest = " | ".join([self.title] + [f"{k}: {v}" for k, v in self.fields.items()])
        return f"{PREFIXES[self.kind]}[{mark}] {self.id} {rest}"


class Roadmap:
    def __init__(self, lines, items, version, version_line):
        self._lines, self.items = lines, items
        self.version, self._version_line = version, version_line
        self._orig = {i.id: i._snapshot() for i in items.values()}
        self._orig_version = version

    @classmethod
    def parse(cls, text):
        lines = text.split("\n")
        items, version, version_line = {}, "", None
        for n, raw in enumerate(lines):
            m = VERSION.match(raw)
            if m:
                version, version_line = m.group(1), n
                continue
            m = ITEM.match(raw)
            if not m:
                continue
            iid = m["id"]
            depth = iid.count(".") + 1
            if depth not in KINDS:
                raise RoadmapError(f"line {n + 1}: bad id {iid}")
            if PREFIXES[KINDS[depth]] != m["prefix"]:
                raise RoadmapError(f"line {n + 1}: {iid} is a {KINDS[depth]}, wrong line prefix")
            if iid in items:
                raise RoadmapError(f"line {n + 1}: duplicate id {iid}")
            parent = iid.rpartition(".")[0]
            if depth > 2 and parent not in items:
                raise RoadmapError(f"line {n + 1}: {iid} has no parent {parent}")
            title, *parts = m["rest"].split(" | ")
            fields = {}
            for p in parts:
                k, sep, v = p.partition(": ")
                if not sep:
                    raise RoadmapError(f"line {n + 1}: field '{p}' is not 'key: value'")
                fields[k] = v
            items[iid] = Item(iid, m["mark"] != " ", title, fields, n)
        return cls(lines, items, version, version_line)

    def children(self, item_id):
        return [i for i in self.items.values() if i.parent == item_id]

    def descendants(self, item_id):
        return [i for i in self.items.values() if i.id.startswith(item_id + ".")]

    def modules(self):
        return [i for i in self.items.values() if i.kind == "module"]

    def render(self):
        out = list(self._lines)
        for i in self.items.values():
            if i._snapshot() != self._orig[i.id]:
                out[i.line] = i._render()
        if self.version != self._orig_version and self._version_line is not None:
            out[self._version_line] = f"Version: {self.version}"
        return "\n".join(out)


def is_red(check, item_id, test_path):
    return (check.get("item") == item_id
            and check.get("passed") is False
            and check.get("exit_code") not in (None, 0)
            and check.get("error") is None
            and test_path in (check.get("files") or {}))


def position(rm, checks):
    """Return (step, item_id, next_action) for the first module without signoff."""
    mods = rm.modules()
    if not mods:
        raise RoadmapError("roadmap has no modules")
    for mod in mods:
        if "signoff" in mod.fields:
            continue
        mid = mod.id
        feats = rm.children(mid)
        if not feats or not any(rm.children(f.id) for f in feats):
            return "3.1", mid, f"Plan module {mid}: add features and tasks."
        for f in feats:
            if f.done:
                continue
            tasks = rm.children(f.id)
            if not tasks:
                return "3.3", f.id, f"Add tasks with test paths for feature {f.id}."
            for t in tasks:
                if t.done:
                    continue
                path = t.fields.get("test", "")
                if any(is_red(c, t.id, path) for c in checks):
                    return "3.4", t.id, f"Write least code to make {t.id} pass, then run check, then gate it."
                return "3.4", t.id, f"Write a failing test for {t.id} at {path or 'a test: path'} and run check."
            return "3.5", f.id, f"Run feature {f.id} tests, then gate it."
        if not mod.done:
            return "3.6", mid, f"Run the full suite, then gate module {mid}."
        return "3.7", mid, f"Summarize module {mid} for the user and wait for signoff."
    return "4.1", None, "All modules signed off: start stage 4."
