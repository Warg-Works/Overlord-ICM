"""Write one project file with the selected local Ollama model and explicit context."""
import argparse
import ast
import builtins
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import symtable
import sys
import tempfile
import textwrap
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

sys.dont_write_bytecode = True  # no __pycache__ in the project

from intake import _lock, resume
from work import _project_fields

ROOT = Path(__file__).resolve().parents[2]
RESERVED = {"overlord", ".git", ".agents", ".claude", ".opencode", ".codex"}


def project_path(root, name, writing=False):
    path = Path(name)
    if path.is_absolute() or PureWindowsPath(name).drive or "\\" in name or ".." in path.parts or not path.parts:
        raise ValueError("Use a project-relative filename.")
    dest = (root / path).resolve()
    rel = dest.relative_to(root)
    if not rel.parts or dest != root / path or (writing and rel.parts[0] in RESERVED):
        raise ValueError("Choose a project file outside framework directories and symlinks.")
    if dest.exists() and not dest.is_file():
        raise ValueError("Choose a regular project file.")
    return dest


def project_context(root):
    info = project_path(root, "overlord/tooling/info.md")
    if not info.is_file():
        return ""
    fields = _project_fields(info.read_text(encoding="utf-8"))
    return "\n".join(f"{key}: {value}" for key, value in fields.items() if value)


def active_stage(root):
    cursor = resume(project_path(root, "overlord/tooling/info.md"))
    if cursor["status"] != "Active" or (cursor["step"] or "").partition(".")[0] not in {"5","6","7","8"}:
        raise ValueError("Select the project with active Implementation, Testing, Validation, or Handoff.")


PATCH_SCHEMA = {"type": "object", "properties": {"edits": {"type": "array", "items": {
    "type": "object", "properties": {"old": {"type": "string"}, "new": {"type": "string"},
                                    "all": {"type": "boolean"}}, "required": ["old", "new", "all"]}}},
    "required": ["edits"]}


def generate(model, prompt, limit=4096, patch=False):
    system = ("Return only the requested code or file contents. "
              "Preserve existing behavior outside the requested change. Match the supplied interfaces. "
              "Implement real behavior. Tests must check observable results. No placeholders or commentary.")
    body = json.dumps({**({"format": PATCH_SCHEMA} if patch else {}), "model": model, "stream": False, "think": False,
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                       "options":{"temperature":0.15,"num_predict":limit}}).encode()
    # Keep project context on the local machine even when proxy variables are set.
    request = Request("http://127.0.0.1:11434/api/chat", data=body, headers={"Content-Type":"application/json"})
    with build_opener(ProxyHandler({})).open(request, timeout=720) as response:
        result = json.load(response)
    if (not isinstance(result, dict) or result.get("model") != model
            or result.get("done") is not True or result.get("done_reason") != "stop"):
        raise ValueError("Incomplete response or unexpected model. Split the work into a smaller file.")
    message = result.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise ValueError("The model returned no file content.")
    return content


def unfence(content):
    envelope = content.strip("\r\n")
    fenced = re.fullmatch(r"(?P<fence>`{3,}|~{3,})[\w.+#/-]*[ \t]*\r?\n(.*?)\r?\n(?P=fence)[ \t]*", envelope, re.S)
    return fenced[2] if fenced else content


def validated(content, target):
    content = unfence(content)
    if target.suffix.lower() not in {".md", ".mdx", ".markdown", ".rst"}:
        if re.search(r"^(?:`{3,}|~{3,})[^\n]*$", content, re.M):
            raise ValueError("The response contains extra or unfinished code fences.")
    if not content.strip():
        raise ValueError("The model returned an empty file.")
    if not content.endswith("\n"):
        content += "\n"
    validate_syntax(content, target)
    return content


def validate_syntax(content, target):
    if target.name.startswith("requirements") and target.suffix in {".txt", ".in"}:
        if any(line.strip() == target.name for line in content.splitlines()):
            raise ValueError("Return pip requirements only. Omit the filename header.")
    if target.suffix == ".py":
        compile(content, str(target), "exec")
    elif target.suffix == ".json":
        json.loads(content)
    elif target.suffix in {".cjs", ".mjs", ".js"} and shutil.which("node"):
        modes = {".cjs": ("commonjs",), ".mjs": ("module",), ".js": ("module", "commonjs")}
        for mode in modes[target.suffix]:
            checked = subprocess.run(["node", "--check", "--input-type=" + mode], input=content,
                                     text=True, capture_output=True, timeout=15)
            if not checked.returncode:
                break
        else:
            raise ValueError(checked.stderr.strip())


def shadowed_imports(source, target):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    problems = set()
    for node in ast.walk(tree):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import) else
                 [node.module] if isinstance(node, ast.ImportFrom) and not node.level and node.module else [])
        for name in names:
            parent, dot, _ = name.partition(".")
            if dot and target.with_name(parent + ".py").is_file() and not target.with_name(parent).is_dir():
                problems.add(name)
    return problems


def unbound_at_module(source, filename):
    """Find ordinary module-level reads that have no local or builtin binding."""
    try:
        tree = ast.parse(source)
        table = symtable.symtable(source, filename, "exec")
    except SyntaxError:
        return set()
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree)):
        return set()
    if {"exec", "globals", "locals"}.intersection(table.get_identifiers()):
        return set()
    provided = set(vars(builtins)) | {"__file__", "__package__", "__spec__", "__loader__", "__cached__", "__path__", "__annotations__"}
    return {x.get_name() for x in table.get_symbols() if x.is_referenced() and not
            (x.is_assigned() or x.is_imported() or x.get_name() in provided)}


def function_edit(target, previous, name):
    if target.suffix != ".py" or previous is None:
        raise ValueError("--function requires an existing Python file.")
    source = previous.decode()
    lines = source.splitlines(keepends=True)
    body = ast.parse(source).body
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    matches = [node for node in body if isinstance(node, functions) and node.name == name]
    if len(matches) != 1:
        raise ValueError(f"Expected one top-level function named {name}.")
    original = matches[0]
    start, end = original.lineno - 1, original.end_lineno
    definition = "".join(lines[start:end])
    bindings = [ast.unparse(node) for node in body if isinstance(node, (ast.Import, ast.ImportFrom))]
    bindings += [f"{node.name}({ast.unparse(node.args)})" for node in body if isinstance(node, functions)]
    context = ("Module interfaces:\n" + "\n".join(bindings) + "\n\nReturn only this function with its "
               "existing signature and without decorators. Existing decorators stay in place.\n" + definition)

    def replace(candidate):
        fragment = validated(candidate, target)
        nodes = ast.parse(fragment).body
        if (len(nodes) != 1 or type(nodes[0]) is not type(original) or nodes[0].name != name
                or ast.dump(nodes[0].args) != ast.dump(original.args)):
            raise ValueError(f"Return only the original {name} signature and its new body.")
        decorated = nodes[0]
        if decorated.decorator_list:
            if list(map(ast.dump, decorated.decorator_list)) != list(map(ast.dump, original.decorator_list)):
                raise ValueError("Keep existing decorators unchanged.")
            fragment = "".join(fragment.splitlines(keepends=True)[decorated.lineno - 1:])
        if "\r\n" in definition:
            fragment = fragment.replace("\r\n", "\n").replace("\n", "\r\n")
        content = "".join(lines[:start]) + fragment + "".join(lines[end:])
        compile(content, str(target), "exec")
        return content

    return context, replace


def line_edit(target, previous, span):
    match = re.fullmatch(r"([1-9]\d*):([1-9]\d*)", span)
    if previous is None or not match:
        raise ValueError("--lines needs an existing file and a 1-based inclusive range, e.g. 4:7.")
    source = previous.decode()
    lines = source.splitlines(keepends=True)
    first, last = map(int, match.groups())
    if not 1 <= first <= last <= len(lines):
        raise ValueError(f"The file has {len(lines)} lines. Read the intended range. For an addition, omit lines and function_name.")
    selected = "".join(lines[first - 1:last])
    before = "".join(lines[max(0, first - 4):first-1])
    after = "".join(lines[last:last+3])
    context = (f"Before the selection (unchanged):\n{before}\nAfter it (unchanged):\n{after}\n"
               f"Replace only lines {span}. Return unnumbered replacement lines with their indentation. "
               "For deletion return <DELETE>, for no change return <UNCHANGED>.\nSelected lines:\n" + selected)

    def replace(candidate):
        fragment = unfence(candidate)
        if fragment.strip() == "<UNCHANGED>":
            return source
        if fragment.strip() == "<DELETE>":
            fragment = ""
        else:
            if not fragment.strip():
                raise ValueError("Use <DELETE> to delete the selected lines.")
            newline = "\r\n" if "\r\n" in source else "\n"
            fragment = fragment.replace("\r\n", "\n").strip("\r\n").replace("\n", newline)
            if selected.endswith(("\n", "\r")):
                fragment += newline
        if target.suffix == ".py" and fragment:
            original_indent = re.match(r"[ \t]*", selected).group()
            if original_indent and fragment[0] not in " \t\r\n":
                fragment = textwrap.indent(fragment, original_indent)
            if selected.lstrip().startswith("return ") and not re.search(r"^\s*(return|raise)\b", fragment, re.M):
                raise ValueError("The selected Python return must still return a value or raise an exception.")
        result = "".join(lines[:first-1]) + fragment + "".join(lines[last:])
        validate_syntax(result, target)
        return result

    return context, replace


def python_definitions(source):
    definitions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return {node.name for node in ast.parse(source).body if isinstance(node, definitions)}


def check_startup_client(source, entry):
    """Reject a generated client test that only exercises its own copy of the server."""
    module = Path(entry).stem
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[-1])
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imported.update(alias.name.split(".")[-1] for alias in node.names)
        if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] in {"FastAPI", "Starlette"}:
            raise ValueError(f"Import the real app from {entry}. Remove the test server definition and its routes.")
    if "TestClient" in imported and module not in imported:
        raise ValueError(f"Use TestClient with the actual application imported from {entry}.")


def patch_text(source, reply, target, original=None):
    values = json.loads(reply)
    result = source
    for change in values["edits"]:
        old, new = change["old"], change["new"]
        if original is not None:
            if original.count(old) != result.count(old):
                raise ValueError("A concurrent edit changed the patch matches. Read the current file and retry.")
            original = original.replace(old, new, -1 if change["all"] else 1)
        if not old or old == new or old not in result or (not change["all"] and result.count(old) != 1):
            raise ValueError("Each old string must match the current source exactly; mark all only for repeated matches.")
        result = result.replace(old, new, -1 if change["all"] else 1)
    if result == source:
        raise ValueError("No requested change was applied.")
    try:
        validate_syntax(result, target)
    except IndentationError as error:
        # Dropping leading tokens can leave their separator as accidental indentation.
        if len(values["edits"]) != 1 or new or change["all"] or "\n" in old or not error.lineno:
            raise
        old_line = source.splitlines(keepends=True)[error.lineno - 1]
        lines = result.splitlines(keepends=True)
        line = lines[error.lineno - 1]
        indent = old_line[:len(old_line) - len(old_line.lstrip(" \t"))]
        if (not old_line.startswith(indent + old) or old_line.replace(old, "", 1) != line
                or not line[len(indent):].startswith((" ", "\t"))):
            raise
        lines[error.lineno - 1] = indent + line.lstrip(" \t")
        result = "".join(lines)
        validate_syntax(result, target)
    return result


def write_file(root, name, task, references, model, function=None, rebuild=False, lines=None, patch=False,
               before_write=None, *, include_profile=True, startup_entry=None):
    target = project_path(root, name, writing=True)
    previous = target.read_bytes() if target.exists() else None
    context = [project_context(root)] if include_profile else []
    for ref in dict.fromkeys(references):
        path = project_path(root, ref)
        if path != target:
            context.append(f"Reference {ref}:\n{path.read_text()}")
    validate = lambda candidate: validated(candidate, target)
    if function:
        excerpt, validate = function_edit(target, previous, function)
        context.append(excerpt)
    elif lines:
        excerpt, validate = line_edit(target, previous, lines)
        context.append(excerpt)
    elif patch:
        if previous is None:
            raise ValueError("A patch needs an existing file.")
        context.append(f"Current {name}:\n{previous.decode()}")
        context.append("Supply exact literal old/new substitutions as JSON, old strings copied verbatim from this file. "
                       "Set all to true only for every matching occurrence. Use short, unique fragments. "
                       "An empty new string deletes the old text. Preserve lines outside these edits.")
        validate = lambda candidate: patch_text(previous.decode(), candidate, target)
    elif previous is not None and not rebuild:
        context.append(f"Current {name}:\n{previous.decode()}")
    deliverable = name
    if function:
        deliverable = f"function {function} in {name}"
    elif lines:
        deliverable = f"lines {lines} of {name}"
    if "overlord/docs/design-record.md" in references:
        context.append("Use the approved design's exact interfaces and paths. Implement only the requested behavior.")
    context.append(f"Deliver: {deliverable}\nTask: {task}")
    prompt = "\n\n".join(context)
    limit = 4096
    if lines:
        first, last = map(int, lines.split(":"))
        limit = min(3072, max(384, 96 * (last - first + 1)))
    elif function:
        limit = 2048
    elif patch:
        limit = 1200
    baseline = unbound_at_module(previous or b"", name) if target.suffix == ".py" else set()

    existing_imports = shadowed_imports(previous or b"", target) if target.suffix == ".py" and (function or lines or patch) else set()

    def checked(candidate):
        value = validate(candidate)
        if startup_entry and target.suffix == ".py":
            check_startup_client(value, startup_entry)
        if lines and target.suffix == ".py" and re.match(r"\s*(?:add|append)\b", task, re.I):
            removed = python_definitions(previous) - python_definitions(value)
            if removed:
                raise ValueError("An addition removed " + ", ".join(sorted(removed)) + ". Preserve existing definitions or omit lines.")
        if target.suffix == ".py" and (bad := shadowed_imports(value, target) - existing_imports):
            raise ValueError("These imports address subpackages of a standalone project module: " +
                             ", ".join(sorted(bad)) + ". Import the actual project modules directly.")
        if target.suffix == ".py" and (missing := unbound_at_module(value, name) - baseline):
            raise ValueError("Unbound name(s) at module scope: " + ", ".join(sorted(missing)) +
                             ". Check imports and whether function code lost its indentation.")
        return value

    candidate = generate(model, prompt, limit, patch)
    try:
        content = checked(candidate)
    except (SyntaxError, ValueError) as error:
        # A failed candidate stays in model context; the project keeps its last valid file.
        correction = (f"{prompt}\n\nRejected draft of {deliverable}:\n{candidate}\n\n"
                      f"Validation failed: {error}. Correct the requested deliverable.")
        candidate = generate(model, correction, limit, patch)
        content = checked(candidate)
    with _lock(target, wait=600):
        if before_write:
            before_write()
        # Recheck after inference. A slower writer must not replace a newer edit.
        project_path(root, name, writing=True)
        latest = target.read_bytes() if target.exists() else None
        if latest != previous:
            if not patch or latest is None:
                raise ValueError("The target changed during generation. Retry with its current contents.")
            content = patch_text(latest.decode(), candidate, target, original=previous.decode())
            if target.suffix == ".py" and unbound_at_module(content, name) - unbound_at_module(latest, name):
                raise ValueError("Rebased patch has an unbound name. Retry with the current source.")
            previous = latest
        if previous == content.encode():
            print(f"{model} left {name} unchanged.")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        out = tempfile.NamedTemporaryFile(dir=target.parent, delete=False, mode="w", encoding="utf-8", newline="")
        try:
            with out:
                out.write(content)
            if previous is not None:
                os.chmod(out.name, target.stat().st_mode & 0o777)
            os.replace(out.name, target)
        finally:
            Path(out.name).unlink(missing_ok=True)
    print(f"{model} wrote {name} ({len(content.splitlines())} lines). Run its check.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target")
    parser.add_argument("task")
    parser.add_argument("--read", action="append", default=[])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--function", help="Replace only this existing top-level Python function.")
    mode.add_argument("--lines", help="Replace only these inclusive 1-based lines, e.g. 4:7.")
    mode.add_argument("--patch", action="store_true", help="Request exact text substitutions from the model for a small repair.")
    mode.add_argument("--rebuild", action="store_true", help="Generate a complete replacement from the supplied interfaces, omitting the obsolete source.")
    args = parser.parse_args()
    model = os.environ.get("OVERLORD_OLLAMA_MODEL")
    if not model:
        parser.error("Set OVERLORD_OLLAMA_MODEL to the active local Ollama model tag.")
    try:
        active_stage(ROOT)
        write_file(ROOT, args.target, args.task, args.read, model, args.function, args.rebuild, args.lines, args.patch)
    except (ValueError, OSError, KeyError, SyntaxError, subprocess.TimeoutExpired, HTTPError, URLError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
