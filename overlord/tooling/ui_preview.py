"""Render a local HTML mockup for the Overlord visual review."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
from urllib.parse import quote

sys.dont_write_bytecode = True  # no __pycache__ in the project

import spec
from ui_plan import NARROW_PREVIEW, PREVIEW, preview_size


class PreviewFiles(SimpleHTTPRequestHandler):
    def send_head(self):
        path = Path(self.translate_path(self.path))
        if not path.resolve().is_relative_to(Path(self.directory)) or not path.is_file():
            self.send_error(404)
            return None
        return super().send_head()

    def log_message(self, *_):
        pass


def capture(root, page, width, height, narrow, name=""):
    relative = Path(page)
    source = root / relative
    if (relative.is_absolute() or ".." in relative.parts or "\\" in page
            or source.resolve() != source or not source.is_file()
            or source.suffix.lower() not in {".html", ".htm"}):
        raise ValueError("Choose a regular workspace-relative HTML file for the preview.")
    if not (240 <= width <= 4096 and 240 <= height <= 16384):
        raise ValueError("Set the width of the window between 240 and 4096 pixels, and its height between 240 and 16384.")
    browser = os.environ.get("OVERLORD_BROWSER") or next(
        (path for name in ("chromium", "google-chrome", "chromium-browser", "chrome", "msedge")
         if (path := shutil.which(name))), None,
    )
    if not browser:
        raise ValueError("Chromium was not found. Set OVERLORD_BROWSER to its executable or capture the preview manually.")
    docs = root / "overlord" / "docs"
    output = docs / (name or (NARROW_PREVIEW if narrow else PREVIEW))
    if not name and spec.exists(root, spec.STYLE):
        docs = root / "docs"
        output = root / (spec.NARROW if narrow else spec.PICTURE)
    if name and (not output.resolve().is_relative_to(docs.resolve()) or output.suffix != ".png"):
        raise ValueError("Pass --output as a .png below overlord/docs/, such as modules/M1-ui.png.")
    if name and docs.is_dir():
        output.parent.mkdir(parents=True, exist_ok=True)
    if output.resolve() != output or not docs.is_dir() or (output.exists() and not output.is_file()):
        raise ValueError("The preview needs a regular output path under overlord/docs/.")

    original = source.read_bytes()
    with tempfile.TemporaryDirectory() as profile, tempfile.TemporaryDirectory(dir=docs) as pending:
        screenshot = Path(pending) / PREVIEW
        handler = partial(PreviewFiles, directory=str(root))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            server_thread = Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            port = server.server_address[1]
            try:
                subprocess.run([
                    browser, "--headless", "--no-first-run", "--disable-background-networking",
                    f"--user-data-dir={profile}", f"--window-size={width},{height}",
                    "--force-device-scale-factor=1", "--virtual-time-budget=1000",
                    "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                    f"--screenshot={screenshot}", f"http://127.0.0.1:{port}/{quote(relative.as_posix())}",
                ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25, check=True)
            finally:
                server.shutdown()
                server_thread.join()
        if preview_size(screenshot.read_bytes()) != (width, height):
            raise ValueError("Chromium did not capture the requested viewport size.")
        if source.read_bytes() != original:
            raise ValueError("The mockup changed during capture. Render the current file again.")
        screenshot.replace(output)
    return {"preview": output.relative_to(root).as_posix(), "source": relative.as_posix(), "width": width, "height": height}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="Workspace-relative HTML file")
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int, default=800, help="Height of the window, 800 unless given. As high as the page shows all of it; what is sized in vh grows with it")
    parser.add_argument("--narrow", action="store_true", help="Save to the secondary narrow preview file")
    parser.add_argument("--output", default="", help="Another file below overlord/docs/, such as look/direction-a.png or modules/M1-ui.png")
    args = parser.parse_args()
    try:
        width = args.width if args.width is not None else 400 if args.narrow else 1280
        result = capture(Path(__file__).resolve().parents[2], args.path, width, args.height, args.narrow, args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.SubprocessError):
            error = "Chromium could not finish the capture. Use a browser capture and save it in overlord/docs/."
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
