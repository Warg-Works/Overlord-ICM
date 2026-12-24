"""Check the review files for an Overlord visual interface."""

import hashlib
from pathlib import Path
import re
import sys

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


def preview_size(preview, name=PREVIEW):
    width = int.from_bytes(preview[16:20], "big")
    height = int.from_bytes(preview[20:24], "big")
    if (preview[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" or not width or not height
            or not preview.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
        raise ValueError(f"{name} must be a PNG capture of the proposed interface.")
    return width, height


GIVEN = re.compile(r"^(?:[-*][ \t]+)?(?:\*\*)?Look(?::\*\*|\*\*:|:)[ \t]*[^\s*]", re.M)  # “Look: given by the pages that exist”, in any dress


def directions(docs, markdown):
    """The pictures of the directions from which the look was chosen (2.5). None where the design record says by what it is given."""
    return [] if GIVEN.search(markdown) else sorted((docs / "look").glob("direction-*.png"))


def check_directions(docs, markdown):
    """A look without a second one to compare is mostly the first thought of whoever drew it."""
    drawn = directions(docs, markdown)
    first = {re.split("[-.]", one.name)[1]: one.read_bytes() for one in sorted(drawn, key=lambda one: -len(one.name))}  # direction-a-rest.png is no other one than direction-a.png
    if len({*first.values()}) < 2 and not GIVEN.search(markdown):
        raise ValueError("Draw two directions first, as pictures of the real main page: overlord/docs/look/direction-a.png and direction-b.png (step 2.5 says how). "
                         "Where the look is given, write below the line “Interface:” by what, such as “Look: given by the pages that exist”.")
    for picture in drawn:
        preview_size(picture.read_bytes(), picture.name)


def _style_digest(root):
    missing, _ = spec.problems(root, spec.STYLE)
    if missing:
        raise ValueError("The style guide is not ready: " + " ".join(missing[:8]))
    docs = root / "docs"
    guide = _read_file(docs, "style-guide.md", "docs/")
    chapters = spec.chapters(root, spec.STYLE)
    shown = {spec.aim(root, doc, name): name for doc in (docs / "style-guide.md", *chapters) for name in spec.pictures(doc)}
    for picture, name in shown.items():
        if root.resolve() not in picture.parents or not picture.is_file():
            raise ValueError(f"{name} in the style guide is no file of the project.")
    review = [file.read_bytes() for file in (*chapters, *shown)]
    return hashlib.sha256(b"".join(hashlib.sha256(file).digest() for file in (guide, *review))).hexdigest()


def review_digest(docs):
    """Check that the files exist and record exactly what is up for approval."""
    root = docs.parent.parent
    if spec.exists(root, spec.STYLE):
        return _style_digest(root)
    if not (docs / PLAN).is_file():  # the plan of an older project stays until the user wants the standard document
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
