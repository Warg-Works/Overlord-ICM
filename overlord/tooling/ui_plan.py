"""Check the review files for an Overlord visual interface."""

import hashlib
import json
from pathlib import Path
import re
import sys


PLAN = "ui-ux-plan.md"
PREVIEW = "ui-ux-preview.png"
NARROW_PREVIEW = "ui-ux-preview-narrow.png"
REVIEW_LINK = f"[UI/UX plan]({PLAN})"
SECTIONS = ("User journeys", "Navigation and shared parts", "Visual system", "Accessibility", "Acceptance")
UI_STACK = re.compile(r"\b(?:React|Vue|Svelte|Angular|Electron|Tauri|Flutter|SwiftUI|WinUI|WPF|GTK|Qt|Tkinter|Jetpack Compose|Three\.js|3JS|egui|RmlUi|iced|Slint|Dear ImGui)\b", re.I)
REVIEW_STAMP = re.compile(r"^<!-- overlord:ui-review ([0-9a-f]{64}) -->$", re.M)


def visual_interface(markdown, stack):
    mode = re.search(r"^Interface:[ \t]*(visual|nonvisual)[ \t]*$", markdown, re.M | re.I)
    if REVIEW_LINK in markdown:
        return True
    return mode[1].lower() == "visual" if mode else bool(UI_STACK.search(stack))


def _read_file(docs, name):
    path = docs / name
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"Save a regular file at overlord/docs/{name} before review.")
    return path.read_bytes()


def preview_size(preview):
    width = int.from_bytes(preview[16:20], "big")
    height = int.from_bytes(preview[20:24], "big")
    if (preview[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" or not width or not height
            or not preview.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
        raise ValueError(f"{PREVIEW} must be a PNG capture of the proposed interface.")
    return width, height


def review_digest(docs):
    """Check that the files exist and record exactly what is up for approval."""
    plan = _read_file(docs, PLAN)
    markdown = plan.decode("utf-8")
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
        review_digest(docs)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps({"plan": "overlord/docs/" + PLAN, "preview": "overlord/docs/" + PREVIEW}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
