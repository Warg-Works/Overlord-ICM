"""The status page for the user: what waits for them, what happens now, and how far the project is.

Every command that changes something writes it again. Git ignores it, and the agent never reads it.
"""
from datetime import datetime
import json
from pathlib import Path
import re

import assignments
import choices
from intake import _atomic_write
import limits
import private
import roadmap

PAGE = "overlord/docs/status.html"
DOING = {
    "1": "Collecting the requirements", "2": "Planning the design", "2.7": "Setting up the project", "3.1": "Planning the module",
    "3.2": "Planning the module", "3.3": "Planning the module", "3.4": "Building", "3.5": "Testing the feature as a whole",
    "3.6": "Testing and reviewing the module as a whole", "3.7": "Waiting for you", "3.8": "Tidying up", "4": "Testing the whole project", "5": "Preparing the handoff",
}


def _section(text, heading):
    """The list items below a heading, each on one line."""
    part = re.search(rf"^#+ {heading}\s*$(.*?)(?=^#+ |\Z)", text, re.M | re.S | re.I)
    return [" ".join(item.split()) for item in re.findall(r"^[-*] +(.+(?:\n[ \t]+\S.*)*)", part[1], re.M)] if part else []


def _plain(title):
    return re.sub(r"^(?:M\d+|[FTE]) +", "", title)


def _try_it(docs, module):
    """What only a person can judge, from the brief of the module."""
    brief = docs / "modules" / f"{module.id}.md"
    return _section(brief.read_text(encoding="utf-8"), "Look and listen") if brief.is_file() else []


def _shown(docs, rm, module):
    """The pictures of the features of a module: [{name, src}], with paths from overlord/docs."""
    return [{"name": f"{_plain(feature.title)}: {state}", "src": f"pictures/{feature.id}/{name}"}
            for feature in rm.children(module.id) for name, state in feature.states.items() if (docs / "pictures" / feature.id / name).is_file()]


LOOK = re.compile(r"look/[\w.-]+\.png")  # a picture of the look, below overlord/docs


def _waiting(docs, saved, rm):
    """What the user has to decide or look at: [{title, say, about, list, link}]. A question that was put to them has no `say`: they answer it in the chat."""
    step, item = saved.get("step") or "", saved.get("item")
    cards = []
    free = (saved.get("assigned") or {}).get("approval") == "auto"  # the agent goes on by itself here

    def look(module, about="Anything else you say about it becomes new tasks.", title="Try"):
        return {"title": f"{title} module {_plain(module.title)}", "say": f"approve module {module.id}", "about": about, "list": _try_it(docs, module), "pictures": _shown(docs, rm, module)}

    def plan(module):
        return {"title": f"Read the plan of module {_plain(module.title)}", "say": f"approve plan {module.id}", "link": f"modules/{module.id}.md"}

    def decision(task):
        return {"title": f"Decide: {_plain(task.title)}", "say": f"approve decision {task.id}", "link": f"../../{task.fields['report']}"}

    if saved.get("draft_file") and not free:
        cards.append({"title": "Read the requirements", "say": "approve requirements",
                      "link": "../../" + saved["draft_file"] if saved["draft_file"].startswith("docs/") else "requirements-and-scope.md"})
    if saved.get("design_file") and not free:
        cards.append({"title": "Read the design and the roadmap", "say": "approve design",
                      "link": "../../" + saved["specification"] if saved.get("specification") else "design-record.md"})
    asked = {one["item"]: one for one in saved.get("waiting") or () if one["for"] == "user"}
    if rm and item in rm.items and item not in asked:
        if step == "3.3" and "approve the plan" in (saved.get("next_action") or ""):
            cards.append(plan(rm.items[item]))
        if step == "3.7" and not free:
            cards.append(look(rm.items[item]))
        if step == "3.4" and rm.items[item].evaluation and "Ask the user" in (saved.get("next_action") or ""):
            cards.append(decision(rm.items[item]))
    said = re.match(r"Ask the user for “(approve (?:results|release))”", saved.get("next_action") or "")
    if said and not free:
        cards.append({"title": "Look at the results" if "results" in said[1] else "Look at the release", "say": said[1],
                      "link": "validation-results.md" if "results" in said[1] else "handoff.md"})
    for one in asked.values():
        it = rm.items.get(one["item"]) if not one.get("branch") else None
        if it and it.kind == "module" and it.done and "signoff" not in it.fields:
            cards.append(look(it))
        elif it and it.kind == "module" and "signoff" not in it.fields and rm.children(it.id) and roadmap.unplanned(rm, it):
            cards.append(plan(it))
        elif it and it.evaluation and (docs.parent.parent / it.fields["report"]).is_file():
            cards.append(decision(it))
        else:
            cards.append({"title": one["why"], "say": "", "about": f"Asked on {one['since']} about {one['item']} {_plain(one['title'])}."})
    for one in saved.get("waiting") or ():
        if one["for"] == "look":
            cards.append({"title": f"See what changed: {_plain(one['title'])}", "say": "", "about": one["why"],
                          "pictures": [{"name": Path(name).stem.replace("-", " "), "src": name} for name in dict.fromkeys(LOOK.findall(one["why"])) if (docs / name).is_file()]})
    asks = assignments.approvals(docs.parent / "tooling/info.md")["3.7"] == "user"  # on auto nobody has to look at finished modules
    for module in rm.modules() if rm else ():
        if module.review_pending and asks:
            cards.append(look(module, "It was finished while you were away.", "Look at"))
    return cards


def collect(info_path, saved, rm, project, running=None):
    docs = info_path.parent.parent / "docs"
    step, item = saved.get("step") or "", saved.get("item")
    current = rm.items.get(item) if rm and item else None
    chain = []
    while current:
        chain.insert(0, f"{current.id} {_plain(current.title)}")
        current = rm.items.get(current.parent)
    done = saved.get("status") == "Complete"
    releases = rm.releases() if rm else {}
    first = roadmap.before_main(rm) if rm else []
    try:
        chosen = limits.read(info_path.parent.parent.parent)
    except ValueError as error:
        chosen = {"error": str(error)}
    return {
        "project": project or "This project", "version": rm.version if rm else "", "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "doing": saved.get("stop") or ("Finished" if done else "Waiting" + " for you" * any(one["for"] == "user" for one in saved["waiting"]) if saved.get("blocked") and saved.get("waiting") else DOING.get(step) or DOING.get(step[:1], "Not started")), "where": chain,
        "time": saved.get("time", {}).get("modules", {}),
        "running": running or {}, "waiting": _waiting(docs, saved, rm), "map": (docs / "map" / "index.html").is_file(),
        "milestones": [{"name": heading, "release": releases.get(heading, ""), "modules": [{
            "id": m.id, "title": _plain(m.title), "signed": m.fields.get("signoff", ""), "version": m.fields.get("version", ""), "gated": m.done, "path": m.fields.get("path", ""), **({"before_main": True} if m in first else {}),
            "features": [{"id": f.id, "title": _plain(f.title), "done": f.done,
                          "tasks": [[t.id, _plain(t.title), t.done] for t in rm.children(f.id)]} for f in rm.children(m.id)],
        } for m in modules]} for heading, modules in (rm.milestones() if rm else [])],
        "limits": chosen,
        "auto_choices": choices.new(info_path.parent.parent.parent),
        "planned": [{"name": heading, "release": releases.get(heading, ""), "about": about} for heading, about in (rm.planned() if rm else [])],
    }


def write(info_path, saved, rm, project, running=None):
    """Write the page and return what it shows."""
    page = info_path.parent.parent / "docs" / "status.html"
    if page.is_symlink():
        raise ValueError("overlord/docs/status.html must not be a link.")
    shown = collect(info_path, saved, rm, project, running)
    data = json.dumps(shown, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    text = Path(__file__).with_name("status_view.html").read_text(encoding="utf-8").replace("/*DATA*/null", data)
    if not page.exists():
        page.touch()
    _atomic_write(page, private.clean(text))
    return shown
