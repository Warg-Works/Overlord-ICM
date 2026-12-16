"""Pure parse/render/position logic for overlord/docs/roadmap.md (no I/O)."""
import re
from dataclasses import dataclass

ITEM = re.compile(r"^(?P<prefix>### |- |  - )\[(?P<mark>[ xX])\] (?P<id>\d+(?:\.\d+){1,4}) (?P<rest>.*)$")
VERSION = re.compile(r"^Version: (\d+\.\d+\.\d+\.\d+)$")
# Item- or Version-shaped lines that must match ITEM/VERSION; un-numbered backlog lines stay prose.
SUSPECT = re.compile(r"^\s*[-*] \[.\]\s*\d|^#+ \[.\]\s*\d|^Version:")
GATE_FIELD = re.compile(r"gate(?:-.+)?$")
FIX = re.compile(r"(?:F )?Fix M\d+\b")  # a feature that repairs an earlier, signed-off module
PREFIXES = {"module": "### ", "feature": "- ", "task": "  - "}
KINDS = {prefix: kind for kind, prefix in PREFIXES.items()}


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
    kind: str

    @property
    def parent(self):
        return self.id.rpartition(".")[0] or None

    @property
    def evaluation(self):
        """A task that ends in an approved decision (report:) instead of a red/green test."""
        return self.kind == "task" and "report" in self.fields

    @property
    def review_pending(self):
        """A module signed off for a user who was away and has not looked at it yet."""
        return self.fields.get("review") == "pending"

    @property
    def platforms(self):
        return [p.strip() for p in self.fields.get("platforms", "").split(",") if p.strip()]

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
        size = 0  # parts of a module ID: 3 in RELEASE.MILESTONE.MODULE, 2 in projects from before v0.7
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
            kind, parts = KINDS[m["prefix"]], iid.count(".") + 1
            size = size or parts - list(PREFIXES).index(kind)
            if size not in (2, 3) or parts != size + list(PREFIXES).index(kind):
                raise RoadmapError(f"line {n + 1}: {iid} has {parts} numbers, which does not fit a {kind} here. "
                                   "IDs are RELEASE.MILESTONE.MODULE.FEATURE.TASK, or all without MILESTONE in a project from before v0.7")
            if iid in items:
                raise RoadmapError(f"line {n + 1}: duplicate id {iid}")
            parent = iid.rpartition(".")[0]
            if kind != "module" and parent not in items:
                raise RoadmapError(f"line {n + 1}: {iid} has no parent {parent}")
            title, *parts = m["rest"].split(" | ")
            fields = {}
            for p in parts:
                k, sep, v = p.partition(": ")
                if not sep:
                    raise RoadmapError(f"line {n + 1}: field '{p}' is not 'key: value'")
                fields[k] = v
            if kind == "task" and "test" in fields and "report" in fields:
                raise RoadmapError(f"line {n + 1}: {iid} has both test: and report:; an evaluation task has only report:")
            items[iid] = Item(iid, m["mark"] != " ", title, fields, n, kind)
        return cls(lines, items, version, version_line)

    def children(self, item_id):
        return [i for i in self.items.values() if i.parent == item_id]

    def descendants(self, item_id):
        return [i for i in self.items.values() if i.id.startswith(item_id + ".")]

    def modules(self):
        return [i for i in self.items.values() if i.kind == "module"]

    @property
    def numbered(self):
        """Whether the IDs name the milestone. Those from before v0.7 count each milestone as a release."""
        return all(i.id.count(".") == 2 for i in self.modules())

    def module_of(self, item_id):
        """The ID of the module that an item belongs to, or "" for none."""
        while item_id and self.items[item_id].kind != "module":
            item_id = self.items[item_id].parent
        return item_id or ""

    def reach(self, item_id):
        """Raise the version to an item that passed: RELEASE.MILESTONE.MODULE.FEATURE."""
        self.version = max(self.version, ".".join(item_id.split(".")[:4]), key=_vt)

    def milestone(self):
        """The numbers that the IDs of new modules start with: "0.5", or "5" in a project from before v0.7."""
        return ".".join((self.version or "0.0.0.0").split(".")[:2 if self.numbered else 1])

    def finish(self, full=False):
        """Set the version that comes after all modules: the next milestone, or the next full release."""
        # From the module IDs, not from the version, so that a repeated handoff cannot raise it twice.
        last = max((_vt(m.id)[:-1] for m in self.modules()), default=(0, 0))
        self.version = f"{last[0] + 1}.0.0.0" if full or len(last) == 1 else f"{last[0]}.{last[1] + 1}.0.0"

    def check_milestones(self):
        """Refuse a plan whose headings and numbers disagree."""
        if not self.numbered:
            return
        before = ()
        for heading, modules in self.milestones():
            numbers = sorted({_vt(m.id)[:-1] for m in modules if "signoff" not in m.fields})
            if not heading or not numbers:
                continue
            if len(numbers) > 1 or numbers[0] <= before:
                raise RoadmapError(f"The modules under '{heading}' need one milestone number of their own, higher than the one before. "
                                   f"Now they start with {', '.join('.'.join(map(str, n)) for n in numbers)}.")
            before = numbers[0]

    def milestones(self):
        """[(heading, its modules)] in order. Modules before any heading have the heading ""."""
        found, modules = [], {i.line: i for i in self.modules()}
        for n, raw in enumerate(self._lines):
            if raw.startswith("## ") or not found:
                found.append((raw[3:].strip() if raw.startswith("## ") else "", []))
            if n in modules:
                found[-1][1].append(modules[n])
        return [(heading, inside) for heading, inside in found if inside]

    def slice(self, module_id):
        """Headings, every module line, the Backlog, and the full item list of module_id only."""
        by_line = {i.line: i for i in self.items.values()}
        out, backlog = [], False
        for n, raw in enumerate(self._lines):
            it = by_line.get(n)
            if raw.startswith("## "):
                backlog = raw.strip() == "## Backlog"
            if (raw.startswith(("## ", "Version:")) or (backlog and raw.strip())
                    or (it and (it.kind == "module" or (module_id and it.id.startswith(module_id + "."))))):
                out.append(raw)
        return "\n".join(out)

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


def _passed(check, item_id, tests=(), platform=None):
    return (check.get("item") == item_id and check.get("passed") is True
            and all(t in (check.get("files") or {}) for t in tests)
            and (platform is None or check.get("platform") == platform))


def _last_pass(checks, item_id, after, tests=(), platform=None):
    """Index of the last passing check for item_id with index > after that ran every test in tests."""
    return next((n for n in range(len(checks) - 1, after, -1)
                 if _passed(checks[n], item_id, tests, platform)), None)


def _task_tests(rm, item_id):
    """Every test: path under a feature or module; its gating check must run them all."""
    return sorted({d.fields.get("test", "") for d in rm.descendants(item_id)
                   if d.kind == "task" and not d.evaluation})


def _gate_fields(it):
    """Evidence field per required platform: gate for the first (or only), gate-<platform> for the rest."""
    first, *rest = it.platforms or [None]
    return {first: "gate", **{p: f"gate-{p}" for p in rest}}


def _missing_platforms(it, checks, after, tests):
    return [p for p in it.platforms if _last_pass(checks, it.id, after, tests, p) is None]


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


def gate(rm, item_id, checks, *, today, signoff=False, approved=False, reopen=False,
         delegated=False):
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
            if "inspected" not in it.fields and not _baseline(it):
                raise GateError(f"module {item_id} needs a review by fresh eyes before signoff: {_inspect(item_id)}")
            it.fields["signoff"] = today
            if delegated:
                it.fields["review"] = "pending"
            return None
        # with nothing new unticked only the module reopens, so its check can rerun after files change
        # a feature with a new unticked task must be gated again after that task's green
        for x in [it] + [f for f in rm.children(item_id) if any(not t.done for t in rm.children(f.id))]:
            x.done = False
            for key in [k for k in x.fields if GATE_FIELD.match(k) or k == "inspected"]:
                del x.fields[key]
        return None

    if it.done:
        raise GateError(f"{item_id} is already done")
    mod = rm.items[rm.module_of(item_id)]
    if "signoff" in mod.fields:
        raise GateError(f"module {mod.id} is signed off: add a 'Fix M<n>: <problem>' feature "
                        "to the current module instead")

    if it.evaluation:
        report = it.fields["report"]
        g = _last_pass(checks, item_id, -1, (report,))
        if g is None:
            raise GateError(f"no passing check for {item_id} that tracked {report}")
        if not approved:
            raise GateError(f"evaluation {item_id} needs the user's approval of the decision in {report}: "
                            f"approve decision {item_id}")
        it.done = True
        it.fields.update(green=checks[g].get("id"), decided=today)
        rm.reach(item_id)
        return checks[g]

    if it.kind == "task":
        test = it.fields.get("test")
        if not test:
            raise GateError(f"task {item_id} has no test: or report: field")
        g = _last_pass(checks, item_id, -1, (test,))
        if g is None:
            raise GateError(f"no passing check for {item_id} that ran {test}")
        r = next((n for n in range(g - 1, -1, -1) if is_red(checks[n], item_id, test)), None)
        if r is None:
            raise GateError(f"no failing check for {item_id} that ran {test} before the passing one")
        it.done = True
        it.fields.update(red=checks[r].get("id"), green=checks[g].get("id"))
        rm.reach(item_id)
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
    after = max(log[_evidence(k)][0] for k in kids)
    ran = f"that ran all its task tests: {', '.join(tests)}" if tests else "(its tasks are all evaluations)"
    if it.kind == "module" and it.platforms:
        missing = _missing_platforms(it, checks, after, tests)
        if missing:
            raise GateError(f"no passing check for {item_id} on {', '.join(missing)} after its children "
                            f"were gated {ran}")
        found = {p: _last_pass(checks, item_id, after, tests, p) for p in it.platforms}
        it.done = True
        for platform, key in _gate_fields(it).items():
            it.fields[key] = checks[found[platform]].get("id")
        return checks[max(found.values())]
    g = _last_pass(checks, item_id, after, tests)
    if g is None:
        raise GateError(f"no passing check for {item_id} after its children were gated {ran}")
    it.done = True
    it.fields["gate"] = checks[g].get("id")
    return checks[g]


def _inspect(module):
    return f"run work.py review --id {module} and give what it returns to an agent that did not build the module."


def inspect(rm, item_id, outcome, *, today, approved=False):
    """Record that somebody who did not build a gated module has reviewed it, or that the user does without."""
    it = rm.items.get(item_id)
    if it is None or it.kind != "module":
        raise GateError(f"{item_id} is not a module of the roadmap")
    if not it.done or "signoff" in it.fields:
        raise GateError(f"module {item_id} is {'already signed off' if it.done else 'not gated yet'}")
    if outcome == "skipped" and not approved:
        raise GateError("only the user can skip the review")
    it.fields.pop("inspected", None)  # a failed review also takes back an earlier one
    if outcome != "failed":
        it.fields["inspected"] = "skipped" if outcome == "skipped" else today


def review(rm, item_id, *, today, approved=False):
    """Record that the user looked at a module that was signed off while they were away."""
    if not approved:
        raise GateError(f"review needs the user's approval: approve module {item_id}")
    fields = rm.items[item_id].fields
    del fields["review"]
    fields["reviewed"] = today


def verify(rm, checks, items=None):
    """One message per item (all, or `items`) whose tick or evidence doesn't hold up."""
    log = _log(checks)
    msgs = []
    for it in rm.items.values() if items is None else items:
        f, problems = it.fields, []
        if "signoff" in f and not it.done:
            problems.append("signoff on an unticked item")
        if it.done and it.evaluation:
            g = log.get(f.get("green"))
            if not (g and _passed(g[1], it.id, (f["report"],)) and f.get("decided")):
                problems.append("decision evidence missing or does not match the check log")
        elif it.done and it.kind == "task":
            test = f.get("test", "")
            r, g = log.get(f.get("red")), log.get(f.get("green"))
            if not (r and g and r[0] < g[0] and is_red(r[1], it.id, test) and _passed(g[1], it.id, (test,))):
                problems.append("red/green evidence missing or does not match the check log")
        elif it.done:
            kids = rm.children(it.id)
            if any(not k.done for k in kids):
                problems.append("ticked with unticked children")
            tests = _task_tests(rm, it.id)
            for platform, key in ({None: "gate"} if it.kind != "module" or _baseline(it) else _gate_fields(it)).items():
                c = log.get(f.get(key))
                where = f" for {platform}" if platform else ""
                if _baseline(it):
                    pass
                elif not (c and _passed(c[1], it.id, tests, platform)):
                    problems.append(f"gate evidence{where} missing or does not match the check log")
                elif any(log.get(_evidence(k), (-1,))[0] >= c[0] for k in kids if k.done):
                    problems.append(f"gate check{where} is not after every child's evidence")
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
        if all(f.done and FIX.match(f.title) for f in feats) and not mod.done and not re.search(r"\bfix", mod.title, re.I):
            return "3.1", mid, f"Plan module {mid}. So far it only has fixes of earlier modules: add its own features and tasks."
        for f in feats:
            if f.done:
                continue
            tasks = rm.children(f.id)
            if not tasks:
                return "3.3", f.id, f"Add tasks with test paths for feature {f.id}."
            for t in tasks:
                if t.done:
                    continue
                if t.evaluation:
                    report = t.fields["report"]
                    if any(_passed(c, t.id, (report,)) for c in checks):
                        return "3.4", t.id, (f"Ask the user to approve the decision in {report}. "
                                             f"After 'approve decision {t.id}', gate {t.id} with approval.")
                    return "3.4", t.id, (f"Run the comparison for {t.id}, write {report}, "
                                         f"then run check with {report} in files.")
                path = t.fields.get("test", "")
                if any(is_red(c, t.id, path) for c in checks):
                    return "3.4", t.id, f"Write least code to make {t.id} pass, then run check, then gate it."
                return "3.4", t.id, f"Write a failing test for {t.id} at {path or 'a test: path'} and run check."
            return "3.5", f.id, f"Run feature {f.id} tests, then gate it."
        if not mod.done:
            log = _log(checks)
            after = max((log.get(_evidence(f), (-1,))[0] for f in feats), default=-1)
            missing = _missing_platforms(mod, checks, after, _task_tests(rm, mid))
            if mod.platforms and not missing:
                return "3.6", mid, f"Gate module {mid}."
            if len(mod.platforms) == 1:
                return "3.6", mid, f"Run the full suite on {missing[0]}, then gate module {mid}."
            if mod.platforms:
                return "3.6", mid, (f"Run the full suite on {', '.join(missing)} (commit the roadmap and check "
                                    f"logs before switching machines), then gate module {mid}.")
            return "3.6", mid, f"Run the full suite, then gate module {mid}."
        if "inspected" not in mod.fields:
            return "3.6", mid, f"Review module {mid} with fresh eyes: {_inspect(mid)}"
        return "3.7", mid, f"Summarize module {mid} for the user and wait for signoff."
    return "4.1", None, "All modules signed off: start stage 4."
