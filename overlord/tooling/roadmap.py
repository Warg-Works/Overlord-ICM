"""Pure parse/render/position logic for overlord/docs/roadmap.md (no I/O)."""
import re
from dataclasses import dataclass

ITEM = re.compile(r"^(?P<prefix>### |- |  - )\[(?P<mark>[ xX])\] (?P<id>\d+(?:\.\d+){1,3}) (?P<rest>.*)$")
VERSION = re.compile(r"^Version: (\d+\.\d+\.\d+\.\d+)$")
# Item- or Version-shaped lines that must match ITEM/VERSION; un-numbered backlog lines stay prose.
SUSPECT = re.compile(r"^\s*[-*] \[.\]\s*\d|^#+ \[.\]\s*\d|^Version:")
KINDS = {2: "module", 3: "feature", 4: "task"}
PREFIXES = {"module": "### ", "feature": "- ", "task": "  - "}


class RoadmapError(ValueError):
    pass


class GateError(ValueError):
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
                if SUSPECT.match(raw):
                    raise RoadmapError(f"line {n + 1}: malformed item or Version line: {raw}")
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
        if self.version != self._orig_version:
            if self._version_line is None:
                raise RoadmapError("roadmap has no 'Version:' line to update")
            out[self._version_line] = f"Version: {self.version}"
        return "\n".join(out)


def is_red(check, item_id, test_path):
    return (check.get("item") == item_id
            and check.get("passed") is False
            and check.get("exit_code") not in (None, 0)
            and check.get("error") is None
            and test_path in (check.get("files") or {}))


def _passed(check, item_id, tests=()):
    return (check.get("item") == item_id and check.get("passed") is True
            and all(t in (check.get("files") or {}) for t in tests))


def _last_pass(checks, item_id, after, tests=()):
    """Index of the last passing check for item_id with index > after that ran every test in tests."""
    return next((n for n in range(len(checks) - 1, after, -1)
                 if _passed(checks[n], item_id, tests)), None)


def _task_tests(rm, item_id):
    """Every test: path under a feature or module; its gating check must run them all."""
    return sorted({d.fields.get("test", "") for d in rm.descendants(item_id) if d.kind == "task"})


def _log(checks):
    """check id -> (list index, check)."""
    return {c["id"]: (n, c) for n, c in enumerate(checks) if c.get("id")}


def _evidence(it):
    return it.fields.get("green" if it.kind == "task" else "gate")


def _baseline(it):
    # spec "Established projects": only pre-existing modules, signed off as baseline
    return it.kind == "module" and it.fields.get("gate") == it.fields.get("signoff") == "baseline"


def _vt(v):
    return tuple(int(x) for x in v.split(".")) if v else ()


def gate(rm, item_id, checks, *, today, signoff=False, approved=False, reopen=False):
    """Tick item_id if checks prove it; return the check whose files the caller re-hashes.

    Raises GateError and leaves rm unchanged on refusal: every rule is checked before any write.
    """
    it = rm.items.get(item_id)
    if it is None:
        raise GateError(f"{item_id} is not in the roadmap")
    desc = rm.descendants(item_id)
    unticked = [d.id for d in desc if not d.done]
    if signoff or reopen:
        if it.kind != "module":
            raise GateError(f"{item_id} is not a module")
        if "signoff" in it.fields:
            raise GateError(f"module {item_id} is already signed off")
        # an ungated module may still reopen for new items: it was reopened before they were added
        if not it.done and (signoff or not unticked):
            raise GateError(f"module {item_id} is not gated yet")
        if signoff:
            if unticked:
                raise GateError(f"module {item_id} has unticked items: {', '.join(unticked)}")
            if not approved:
                raise GateError(f"signoff needs the user's approval: approve module {item_id}")
            it.fields["signoff"] = today
            return None
        # with nothing new unticked only the module reopens, so its check can rerun after files change
        # a feature with a new unticked task must be gated again after that task's green
        for x in [it] + [f for f in rm.children(item_id) if any(not t.done for t in rm.children(f.id))]:
            x.done = False
            x.fields.pop("gate", None)
        return None

    if it.done:
        raise GateError(f"{item_id} is already done")
    mod = rm.items[".".join(item_id.split(".")[:2])]
    if "signoff" in mod.fields:
        raise GateError(f"module {mod.id} is signed off: add a 'Fix M<n>: <problem>' feature "
                        "to the current module instead")

    if it.kind == "task":
        test = it.fields.get("test")
        if not test:
            raise GateError(f"task {item_id} has no test: field")
        g = _last_pass(checks, item_id, -1, (test,))
        if g is None:
            raise GateError(f"no passing check for {item_id} that ran {test}")
        r = next((n for n in range(g - 1, -1, -1) if is_red(checks[n], item_id, test)), None)
        if r is None:
            raise GateError(f"no failing check for {item_id} that ran {test} before the passing one")
        it.done = True
        it.fields.update(red=checks[r].get("id"), green=checks[g].get("id"))
        rm.version = max(rm.version, item_id, key=_vt)
        return checks[g]

    kids = rm.children(item_id)
    if not kids:
        raise GateError(f"{item_id} has no {'tasks' if it.kind == 'feature' else 'features'}")
    if unticked:
        raise GateError(f"{item_id} has unticked items: {', '.join(unticked)}")
    bad = verify(rm, checks, desc)
    if bad:
        raise GateError(f"{item_id} refused, {bad[0]}")
    if it.kind == "module":
        deps = [d.strip() for d in it.fields.get("depends", "none").split(",")]
        unsigned = [d for d in deps if d not in ("", "none")
                    and not (d in rm.items and rm.items[d].done and "signoff" in rm.items[d].fields)]
        if unsigned:
            raise GateError(f"module {item_id} depends on modules not signed off: {', '.join(unsigned)}")
    log = _log(checks)  # verify passed, so every child's evidence is in the log
    tests = _task_tests(rm, item_id)
    g = _last_pass(checks, item_id, max(log[_evidence(k)][0] for k in kids), tests)
    if g is None:
        raise GateError(f"no passing check for {item_id} after its children were gated "
                        f"that ran all its task tests: {', '.join(tests)}")
    it.done = True
    it.fields["gate"] = checks[g].get("id")
    return checks[g]


def verify(rm, checks, items=None):
    """One message per item (all, or `items`) whose tick or evidence doesn't hold up."""
    log = _log(checks)
    msgs = []
    for it in rm.items.values() if items is None else items:
        f, problems = it.fields, []
        if "signoff" in f and not it.done:
            problems.append("signoff on an unticked item")
        if it.done and it.kind == "task":
            test = f.get("test", "")
            r, g = log.get(f.get("red")), log.get(f.get("green"))
            if not (r and g and r[0] < g[0] and is_red(r[1], it.id, test) and _passed(g[1], it.id, (test,))):
                problems.append("red/green evidence missing or does not match the check log")
        elif it.done:
            kids = rm.children(it.id)
            if any(not k.done for k in kids):
                problems.append("ticked with unticked children")
            c = log.get(f.get("gate"))
            if _baseline(it):
                pass
            elif not (c and _passed(c[1], it.id, _task_tests(rm, it.id))):
                problems.append("gate evidence missing or does not match the check log")
            elif any(log.get(_evidence(k), (-1,))[0] >= c[0] for k in kids if k.done):
                problems.append("gate check is not after every child's evidence")
        if problems:
            msgs.append(f"{it.id}: {'; '.join(problems)}")
    return msgs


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
