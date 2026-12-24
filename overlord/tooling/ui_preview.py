"""Render a local HTML mockup for the Overlord visual review."""

import argparse
import base64
from contextlib import closing
from functools import partial
from http.client import HTTPConnection
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time
from urllib.parse import quote, urlsplit

sys.dont_write_bytecode = True  # no __pycache__ in the project

import spec
from ui_plan import NARROW_PREVIEW, PREVIEW, preview_size

WINDOW, LONGEST = 800, 16384  # the height of a usual window, and of the longest picture that a browser draws
# Goes once through the page, so that what appears on the way is there, and says how high it is.
WALK = """(async () => {
  const page = document.scrollingElement, wait = (ms) => new Promise((done) => setTimeout(done, ms))
  const drawn = () => Promise.race([wait(500), new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))])
  await document.fonts.ready
  for (let y = 0; y < Math.min(page.scrollHeight, %d); y += innerHeight / 2) { scrollTo({ top: y, behavior: "instant" }); await drawn() }
  scrollTo({ top: 0, behavior: "instant" })
  await wait(500)
  return page.scrollHeight
})()""" % LONGEST


class PreviewFiles(SimpleHTTPRequestHandler):
    def send_head(self):
        path = Path(self.translate_path(self.path))
        if not path.resolve().is_relative_to(Path(self.directory)) or not path.is_file():
            self.send_error(404)
            return None
        return super().send_head()

    def log_message(self, *_):
        pass


def find_browser():
    return os.environ.get("OVERLORD_BROWSER") or next(filter(None, map(shutil.which, ("chromium", "google-chrome", "chromium-browser", "chrome", "msedge"))), "")


class Tab:
    """The page of a browser that was started with --remote-debugging-port, by its DevTools."""

    def __init__(self, port):
        asked = HTTPConnection("127.0.0.1", port, timeout=25)
        asked.request("GET", "/json/list")
        page = next(one for one in json.load(asked.getresponse()) if one["type"] == "page")
        asked.close()
        self.socket, self.number, self.seen = socket.create_connection(("127.0.0.1", port), timeout=25), 0, set()
        self.answers = self.socket.makefile("rb")
        self.socket.sendall((f"GET {urlsplit(page['webSocketDebuggerUrl']).path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                             f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        while self.answers.readline().strip():
            pass

    def ask(self, method, **params):
        self.number += 1
        data = json.dumps({"id": self.number, "method": method, "params": params}).encode()
        size = bytes([0x80 | len(data)]) if len(data) < 126 else b"\xfe" + len(data).to_bytes(2, "big")
        self.socket.sendall(b"\x81" + size + bytes(4) + data)  # its mask is zero
        while (answer := self._next()).get("id") != self.number:
            pass
        if "error" in answer or "exceptionDetails" in answer["result"]:
            raise ValueError("Chromium could not draw the page.")
        return answer["result"]

    def wait(self, event):
        while event not in self.seen:
            self._next()

    def close(self):
        self.answers.close()
        self.socket.close()

    def _next(self):
        data, last = b"", False
        while not last:
            kind, size = self._read(2)
            size = int.from_bytes(self._read(2 if size == 126 else 8), "big") if size > 125 else size
            part, last = self._read(size), kind & 0x88 == 0x80  # the end of a message, and no word of the connection itself
            data += part if kind & 8 == 0 else b""
        said = json.loads(data)
        self.seen.add(said.get("method"))
        return said

    def _read(self, size):
        data = self.answers.read(size)
        if len(data) < size:
            raise ValueError("Chromium ended before the picture was there.")
        return data


def _draw(browser, address, width, height):
    """The picture of a page, and its height: that of the page in a usual window, or of a window that is so high."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        started = subprocess.Popen([
            browser, "--headless", "--no-first-run", "--disable-background-networking", "--hide-scrollbars", f"--user-data-dir={profile}", "--remote-debugging-port=0",
            "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            port, until = Path(profile) / "DevToolsActivePort", time.monotonic() + 25
            while not port.is_file() or "\n" not in port.read_text(encoding="utf-8"):
                if started.poll() is not None or time.monotonic() > until:
                    raise ValueError("Chromium did not start.")
                time.sleep(0.05)
            with closing(Tab(int(port.read_text(encoding="utf-8").split()[0]))) as tab:
                tab.ask("Emulation.setDeviceMetricsOverride", width=width, height=height or WINDOW, deviceScaleFactor=1, mobile=False)
                tab.ask("Page.enable")
                tab.ask("Page.navigate", url=address)
                tab.wait("Page.loadEventFired")
                page = tab.ask("Runtime.evaluate", expression=WALK, awaitPromise=True, returnByValue=True)["result"]["value"]
                shown = height or min(page, LONGEST)
                picture = tab.ask("Page.captureScreenshot", format="png", captureBeyondViewport=not height, clip={"x": 0, "y": 0, "width": width, "height": shown, "scale": 1})
                tab.ask("Browser.close")
            return base64.b64decode(picture["data"]), shown, page
        finally:
            try:
                started.wait(10)
            except subprocess.TimeoutExpired:
                started.kill()
                started.wait()


def capture(root, page, width, height, narrow, name=""):
    relative = Path(page)
    source = root / relative
    if (relative.is_absolute() or ".." in relative.parts or "\\" in page
            or source.resolve() != source or not source.is_file()
            or source.suffix.lower() not in {".html", ".htm"}):
        raise ValueError("Choose a regular workspace-relative HTML file for the preview.")
    if not (240 <= width <= 4096 and (height is None or 240 <= height <= 4096)):
        raise ValueError("Set the width and height of the window between 240 and 4096 pixels.")
    if not (browser := find_browser()):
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
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(PreviewFiles, directory=str(root))) as server:
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            picture, height, whole = _draw(browser, f"http://127.0.0.1:{server.server_address[1]}/{quote(relative.as_posix())}", width, height)
        finally:
            server.shutdown()
            server_thread.join()
    if preview_size(picture) != (width, height):
        raise ValueError("Chromium did not capture the requested size.")
    if source.read_bytes() != original:
        raise ValueError("The mockup changed during capture. Render the current file again.")
    with tempfile.TemporaryDirectory(dir=docs) as pending:
        screenshot = Path(pending) / PREVIEW
        screenshot.write_bytes(picture)
        screenshot.replace(output)
    return {"preview": output.relative_to(root).as_posix(), "source": relative.as_posix(), "width": width, "height": height,
            **({"hint": f"The page is {whole} px high, and a picture ends at {LONGEST}."} if whole > LONGEST == height else {})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="Workspace-relative HTML file")
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int, help="Only what a window of this height shows. Without it the picture is as high as the page, seen in a window of 800 px")
    parser.add_argument("--narrow", action="store_true", help="Save to the secondary narrow preview file")
    parser.add_argument("--output", default="", help="Another file below overlord/docs/, such as look/direction-a.png or modules/M1-ui.png")
    args = parser.parse_args()
    try:
        width = args.width if args.width is not None else 400 if args.narrow else 1280
        result = capture(Path(__file__).resolve().parents[2], args.path, width, args.height, args.narrow, args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if isinstance(error, (subprocess.SubprocessError, TimeoutError)):
            error = "Chromium could not finish the capture. Use a browser capture and save it in overlord/docs/."
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
