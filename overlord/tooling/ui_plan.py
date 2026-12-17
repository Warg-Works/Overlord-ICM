"""Check the review files for an Overlord visual interface."""

import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

sys.dont_write_bytecode = True  # no __pycache__ in the project

import spec

PLAN = "ui-ux-plan.md"
PREVIEW = "ui-ux-preview.png"
NARROW_PREVIEW = "ui-ux-preview-narrow.png"
REVIEW_LINK = f"[UI/UX plan]({PLAN})"  # before v0.10
STYLE_LINK = "[Style guide](../../docs/style-guide.md)"
SECTIONS = ("User journeys", "Navigation and shared parts", "Visual system", "Accessibility", "Acceptance")
UI_STACK = re.compile(r"\b(?:React|Vue|Svelte|Angular|Electron|Tauri|Flutter|SwiftUI|WinUI|WPF|GTK|Qt|Tkinter|Jetpack Compose|Three\.js|3JS|egui|RmlUi|iced|Slint|Dear ImGui)\b", re.I)
REVIEW_STAMP = re.compile(r"^<!-- overlord:ui-review ([0-9a-f]{64}) -->$", re.M)


def visual_interface(markdown, stack):
    mode = re.search(r"^Interface:[ \t]*(visual|nonvisual)[ \t]*$", markdown, re.M | re.I)
    if REVIEW_LINK in markdown or STYLE_LINK in markdown:
        return True
    return mode[1].lower() == "visual" if mode else bool(UI_STACK.search(stack))


def review_link(docs):
    return STYLE_LINK if spec.exists(docs.parent.parent, spec.STYLE) else REVIEW_LINK


def _read_file(docs, name, place="overlord/docs/"):
    path = docs / name
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"Save a regular file at {place}{name} before review.")
    return path.read_bytes()


def preview_size(preview):
    width = int.from_bytes(preview[16:20], "big")
    height = int.from_bytes(preview[20:24], "big")
    if (preview[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" or not width or not height
            or not preview.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
        raise ValueError(f"{PREVIEW} must be a PNG capture of the proposed interface.")
    return width, height


def _style_digest(root):
    missing, _ = spec.problems(root, spec.STYLE)
    if missing:
        raise ValueError("The style guide is not ready: " + " ".join(missing[:8]))
    docs = root / "docs"
    guide, preview = _read_file(docs, "style-guide.md", "docs/"), (docs / "style-guide.png").resolve()
    chapters = spec.chapters(root, spec.STYLE)
    shown = {(doc.parent / unquote(name)).resolve(): name for doc in (docs / "style-guide.md", *chapters) for name in spec.pictures(doc)}
    if preview not in shown:
        raise ValueError("Show the picture in section 12 of docs/style-guide.md: ![What it shows](style-guide.png), with its file docs/style-guide.png.")
    for picture, name in shown.items():
        if root.resolve() not in picture.parents or not picture.is_file():
            raise ValueError(f"{name} in the style guide is no file of the project.")
    preview_size(preview.read_bytes())
    review = [file.read_bytes() for file in (*chapters, *shown)]
    return hashlib.sha256(b"".join(hashlib.sha256(file).digest() for file in (guide, *review))).hexdigest()


def review_digest(docs):
    """Check that the files exist and record exactly what is up for approval."""
    root = docs.parent.parent
    if spec.exists(root, spec.STYLE):
        return _style_digest(root)
    if spec.exists(root) and not (docs / PLAN).is_file():  # the plan of an older project stays until the user wants the standard document
        raise ValueError("Make the style guide first: work.py style --level LEVEL [--file THEIR_GUIDE], as step 2.5 says.")
    plan = _read_file(docs, PLAN)
    markdown = plan.decode("utf-8").replace("\r\n", "\n")
    sections = {}
    for part in re.split(r"^##[ \t]+", markdown, flags=re.M)[1:]:
        title, _, body = part.partition("\n")
        sections[title.strip()] = body.strip()
    sections.setdefault("Navigation and shared parts", sections.get("Screens and states", ""))  # its name before v0.9
    missing = [name for name in SECTIONS if not sections.get(name)]
    if missing:
        raise ValueError(f"Fill these sections in {PLAN}: {', '.join(missing)}.")
    if not re.search(r"^!\[[^\n\]]+\]\((?:\./)?ui-ux-preview\.png\)$", markdown, re.M):
        raise ValueError(f"Embed the preview in {PLAN} with descriptive alt text and a relative link to {PREVIEW}.")
    preview = _read_file(docs, PREVIEW)
    preview_size(preview)
    review = [plan, preview]
    if re.search(r"^!\[[^\n\]]+\]\((?:\./)?ui-ux-preview-narrow\.png\)$", markdown, re.M):
        narrow = _read_file(docs, NARROW_PREVIEW)
        preview_size(narrow)
        review.append(narrow)
    # Hash each artifact separately so changing file boundaries cannot preserve the stamp.
    return hashlib.sha256(b"".join(hashlib.sha256(file).digest() for file in review)).hexdigest()


def main():
    docs = Path(__file__).resolve().parent.parent / "docs"
    try:
        digest = review_digest(docs)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    style = spec.exists(docs.parent.parent, spec.STYLE)
    print(json.dumps({"plan": "docs/style-guide.md" if style else "overlord/docs/" + PLAN,
                      "preview": spec.PICTURE if style else "overlord/docs/" + PREVIEW, "digest": digest[:12]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
