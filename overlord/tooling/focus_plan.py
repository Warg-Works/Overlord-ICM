"""Plan and resume one implementation slice with the active local Ollama model."""
import argparse
import ast
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from urllib.request import ProxyHandler, Request, build_opener

sys.dont_write_bytecode = True  # no __pycache__ in the project

from focus import ROOT, active_stage, project_context, project_path, write_file
from intake import _lock, _read_cursor
import private
from work import _check_target, _requires_checks

TEXT = {"type": "string"}
LIST = {"type": "array", "items": TEXT}
FILE = {"type": "object", "properties": {"target": TEXT, "task": TEXT, "read": LIST},
        "required": ["target", "task", "read"]}
SCHEMA = {"type": "object", "properties": {
    "contract": TEXT, "files": {"type": "array", "items": FILE},
    "checks": {"type": "array", "items": LIST}}, "required": ["contract", "files", "checks"]}


def propose(model, task, context):
    prompt = ("Plan one slice as ordered project files. Define shared paths, exports and data fields in contract. "
              "Use the supplied entry point and stack. List each target once, dependencies before consumers. "
              "For each file, specify its task and needed reads from the supplied references or earlier targets. "
              "Include behavioral tests. For each check, give the executable, then one element per argument. Exclude descriptions and filenames that are not executable.\n\n" + task + "\n\n" + context)
    return complete(model, prompt, SCHEMA)


def complete(model, prompt, schema):
    body = {"model": model, "stream": False, "think": False, "format": schema,
            "messages": [{"role": "user", "content": prompt}], "options": {"temperature": 0.1, "num_predict": 4100}}
    request = Request("http://127.0.0.1:11434/api/chat", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({})).open(request, timeout=420) as response:
        answer = json.load(response)
    if (not isinstance(answer, dict) or answer.get("model") != model
            or answer.get("done") is not True or answer.get("done_reason") != "stop"):
        raise ValueError("Incomplete plan or unexpected model. Retry with a smaller slice.")
    return json.loads(answer["message"]["content"])


SETUP_ROLES = {
    "launcher": "Implement just the approved entry point and an observable readiness response or output. Run independently of future modules and services. For a local server use loopback and disable auto-reload.",
    "startup_test": "Write a standalone script that runs immediately and asserts the real readiness response or output. Prefer a request through the framework's in-process test client. Otherwise launch the command, bind a free loopback port for servers, use that single port throughout, and stop the child in finally. Exit nonzero on failure. Finish within 15 seconds.",
    "manifest": "List only third-party dependencies used by the launcher, its launch command (including -m modules) and the test client. Use this manifest's native format.",
    "run_document": "Give the dependency install command, exact working directory (default .), launch command and test script command. Use inline code for each command.",
}
RUNNERS = {"python3": (".py",), "python": (".py",), "node": (".js", ".cjs", ".mjs"),
           "sh": (".sh",), "bash": (".sh",), "ruby": (".rb",), "perl": (".pl",), "php": (".php",)}


def setup_plan(root, model, refs):
    design = project_path(root, refs[0]).read_text(encoding="utf-8")
    source = design.replace("**", "")
    file_value = r"[ \t]*(?::|=|\bis\b)?[ \t]*`?((?:\./)?[\w-][\w./-]*\.[\w-]+)\b"
    entry = re.search(r"\b(?:entry(?:[ -]?point)?|launcher)\b" + file_value, source, re.I)
    manifest = re.search(r"\b(?:manifest|dependencies|dependency file)\b" + file_value, source, re.I)
    labels = re.compile(r"\b(?:launch|(?:run|start(?:up)?|root|launch) command|working dir(?:ectory)?|project (?:layout|structure)|source dir(?:ectory)?)\s*[:=]", re.I)
    details = [line for line in source.splitlines() if labels.search(line)]
    if entry:
        details.append("Entry point: " + entry[1])
    runners = [name for name in RUNNERS if shutil.which(name)]
    filename = {"type": "string", "pattern": r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,99}$"}
    fields = dict.fromkeys(SETUP_ROLES, filename)
    if entry:
        fields["launcher"] = {"type": "string", "enum": [entry[1]]}
    fields["run_document"] = {"type": "string", "pattern": r"^[a-zA-Z0-9_/-]{1,50}\.md$"}
    suffix = Path(entry[1]).suffix.lower() if entry else ""
    manifests = {".py": "requirements.txt", ".js": "package.json", ".mjs": "package.json", ".ts": "package.json",
                 ".tsx": "package.json", ".rs": "Cargo.toml", ".go": "go.mod", ".java": "pom.xml", ".rb": "Gemfile", ".php": "composer.json"}
    if not manifest:
        manifest = re.search(r"(?<![\w./-])((?:[\w-]+/)*(?:pyproject\.toml|requirements\.txt|package\.json|Cargo\.toml|go\.mod|composer\.json|pom\.xml|build\.gradle(?:\.kts)?|CMakeLists\.txt))\b", source)
    if manifest or suffix in manifests:
        path = manifest[1] if manifest else manifests[suffix]
        fields["manifest"] = {"type": "string", "enum": [path]}
        details.append("Dependency manifest: " + path)
    layout = "\n".join(details)
    supported = sorted({ext for name in runners for ext in RUNNERS[name]})
    extensions = [suffix] if suffix in supported else supported
    fields["startup_test"] = {"type": "string", "pattern": r"^[a-zA-Z0-9_/-]{1,50}\.(" + "|".join(ext[1:] for ext in extensions) + ")$"}
    schema = {"type": "object", "properties": fields, "additionalProperties": False, "required": list(fields)}
    prompt = ("Choose four distinct workspace-relative filenames for the approved launch only. "
              "Use its exact launcher path, the standard installable manifest filename for the launcher language package manager, a standalone startup test script "
              "and a short run document. Avoid invented manifest formats. Defer features.\n"
              + project_context(root) + "\n" + layout)
    answer = complete(model, prompt, schema)
    if set(answer) != set(SETUP_ROLES):
        raise ValueError("Provide the four setup filenames.")
    for role, field in fields.items():
        if ("enum" in field and answer[role] not in field["enum"]) or ("pattern" in field and not re.fullmatch(field["pattern"], answer[role])):
            raise ValueError(f"Choose the approved setup filename for {role}.")
    runner = next(name for name in runners if answer["startup_test"].endswith(RUNNERS[name]))
    files = []
    for role, task in SETUP_ROLES.items():
        files.append({"role": role, "target": answer[role], "task": task, "read": [item["target"] for item in files]})
    return {"contract": layout + "\nSetup files: " + json.dumps({**answer, "runner": runner}), "files": files,
            "checks": [[runner, answer["startup_test"]]]}


def setup_context(root, role, reads, contract):
    """Give the model the actual modules used by the generated launch files."""
    sources = [project_path(root, name) for name in reads if name.endswith(".py")]
    if not sources or role not in {"startup_test", "manifest"}:
        return contract
    imports = set()
    for source in sources:
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                imports.add(node.module.split(".")[0])
    if role == "startup_test" and imports.intersection({"fastapi", "starlette"}):
        return (f"Import the actual application from {reads[0]} and use its synchronous TestClient. "
                "Never define an app or routes in the test. "
                "Make the request and assert its status and content at script execution. "
                "Use no subprocess or network port. The test runs from the project root.")
    if role == "manifest":
        imports.update(re.findall(r"\s-m\s+([\w]+)", contract))
        if imports.intersection({"fastapi", "starlette"}) and any("TestClient" in p.read_text(encoding="utf-8") for p in sources):
            imports.add("httpx")
        local = {p.stem for p in sources} | {p.relative_to(root).parts[0] for p in sources}
        packages = sorted(imports - local - getattr(sys, "stdlib_module_names", set()))
        directories = {root} | {p.parent for p in sources}
        dependencies = []
        for name in packages:
            if any((base / (name + ".py")).is_file() or (base / name).is_dir() for base in directories):
                continue
            try:
                dependencies.append(f"{name}=={version(name)}")
            except PackageNotFoundError:
                dependencies.append(name)
        return "Include the distributions for these external modules, using known versions: " + ", ".join(dependencies)
    return contract


def validate(plan, root):
    files = plan["files"]
    if not isinstance(plan["contract"], str) or not isinstance(files, list) or not files:
        raise ValueError("The plan needs an interface contract and ordered files.")
    seen = set()
    for item in files:
        target = project_path(root, item["target"], writing=True).relative_to(root).as_posix()
        if (target in seen or not isinstance(item["task"], str) or not item["task"].strip()
                or not isinstance(item["read"], list) or not all(isinstance(ref, str) for ref in item["read"])):
            raise ValueError("Each target needs one file task and a list of references.")
        item["target"] = target
        seen.add(target)
    if not isinstance(plan["checks"], list) or not all(
        isinstance(argv, list) and argv and all(isinstance(arg, str) and arg for arg in argv) for argv in plan["checks"]
    ):
        raise ValueError("Suggested checks must be argument arrays.")


def save(journal, plan):
    journal.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=journal.parent, delete=False)
    try:
        with handle:
            json.dump(plan, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name, journal)
    finally:
        Path(handle.name).unlink(missing_ok=True)


def require_setup(root):
    info = project_path(root, "overlord/tooling/info.md")
    text = info.read_text(encoding="utf-8")
    state = _read_cursor(text, info)
    if state["step"] != "2.7" or state["status"] != "Active" or not _requires_checks(text):
        raise ValueError("Setup requires an approved new project at active Step 2.7.")


def plan_id(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def run(root, name, task, refs, model, plan_only, *, setup=False, pin_plan=None):
    if not model or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", name):
        raise ValueError("Set OVERLORD_OLLAMA_MODEL and give the plan a lowercase slug.")
    if setup and refs != ["overlord/docs/design-record.md"]:
        raise ValueError("Setup reads just the approved design record and project brief.")
    guard, task = require_setup if setup else active_stage, private.deep(task)
    guard(root)
    journal = project_path(root, f"overlord/docs/focus-plans/{name}.json")
    with _lock(journal, wait=600):
        guard(root)
        if pin_plan is not None and not journal.is_file():
            raise ValueError("The permitted plan no longer exists. Review its targets again.")
        if journal.exists():
            plan = json.loads(journal.read_text(encoding="utf-8"))
            if pin_plan is not None and plan_id(plan) != pin_plan:
                raise ValueError("The plan changed after permission. Review its targets again.")
            if model != plan["model"] or (task is not None and task != plan["task"]) or (refs and refs != plan["references"]):
                raise ValueError("This plan has a different model, task or references. Choose another name.")
        else:
            if not task or not task.strip():
                raise ValueError("Supply --task to start a new plan.")
            if setup:
                plan = setup_plan(root, model, refs)
            else:
                context = "\n\n".join(f"{ref}\n{project_path(root, ref).read_text(encoding='utf-8')}" for ref in refs)
                generated = propose(model, task, project_context(root) + "\n" + context)
                plan = {key: generated[key] for key in ("contract", "files", "checks")}
            plan = private.deep(plan)  # it stays in the project's records
            plan.update(model=model, task=task, references=refs, written=[])
        validate(plan, root)
        targets = [item["target"] for item in plan["files"]]
        if setup:
            by_role = {item.get("role"): item["target"] for item in plan["files"]}
            if by_role.keys() != SETUP_ROLES.keys() or len(targets) != len(SETUP_ROLES) or len(plan["checks"]) != 1:
                raise ValueError("Supply one launcher, manifest, startup test and run document.")
            argv = plan["checks"][0]
            test = by_role["startup_test"]
            if len(argv) != 2 or argv[1] != test or not test.endswith(RUNNERS.get(argv[0], ())) or not shutil.which(argv[0]):
                raise ValueError("The command must run the planned startup test with its installed interpreter.")
            _check_target(argv, root, root, [test])
            if any(target in {"AGENTS.md", "CLAUDE.md", "opencode.json", "opencode.jsonc"} for target in targets):
                raise ValueError("Choose host deliverables outside agent configuration.")
            if set(plan["references"]) != set(refs):
                raise ValueError("The setup references changed. Review the plan again.")
        guard(root)
        save(journal, plan)
        preview = {"files": targets, "checks": plan["checks"]}
        if setup or plan_only:
            preview["plan_id"] = plan_id(plan)
        print(json.dumps(preview), flush=True)
        if plan_only:
            return
        earlier = set()
        for item in plan["files"]:
            target = item["target"]
            if target not in plan["written"] or not project_path(root, target, writing=True).is_file():
                guard(root)
                supplied = [] if setup else plan["references"]
                reads = list(dict.fromkeys([*supplied, *(ref for ref in item["read"] if ref in earlier)]))
                contract = setup_context(root, item["role"], reads, plan["contract"]) if setup else plan["contract"]
                instruction = f"{item['task']}\nShared contract: {contract}\nSlice: {plan['task']}"
                last_error = plan.get("last_error", {})
                if last_error.get("target") == target:
                    instruction += "\nPrevious validation error: " + last_error["error"]
                try:
                    options = {"before_write": lambda: guard(root), "include_profile": item["role"] == "launcher"} if setup else {}
                    if setup and item["role"] == "startup_test" and by_role["launcher"].endswith(".py"):
                        options["startup_entry"] = by_role["launcher"]
                    write_file(root, target, instruction, reads, model, **options)
                except (ValueError, SyntaxError) as error:
                    guard(root)
                    plan["last_error"] = {"target": target, "error": str(error)[-1200:]}
                    save(journal, plan)
                    raise
                plan.pop("last_error", None)
                if target not in plan["written"]:
                    plan["written"].append(target)
                save(journal, plan)
            earlier.add(target)
        if setup:
            guard(root)
            for argv in plan["checks"]:
                try:
                    _check_target(argv, root, root, targets)
                except ValueError:
                    continue
                print(json.dumps({"written": targets, "next_tool": "overlord_check", "arguments": {
                    "kind": "startup", "cwd": ".", "command": argv, "files": targets}}))
                return
            print(json.dumps({"written": targets, "error": "Check the generated startup test path, then run it with overlord_check and these files."}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True, metavar="SLUG")
    parser.add_argument("--task", help="Required for a new plan.")
    parser.add_argument("--read", action="append", default=[])
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--setup", action="store_true", help="Require approved new-project Step 2.7.")
    parser.add_argument("--pin-plan", help="Refuse a journal that changed since target permissions were checked.")
    args = parser.parse_args()
    try:
        run(ROOT, args.name, args.task, args.read, os.environ.get("OVERLORD_OLLAMA_MODEL"), args.plan_only,
            setup=args.setup, pin_plan=args.pin_plan)
    except (KeyError, TypeError, ValueError, OSError, SyntaxError) as error:
        sys.exit(str(error))
