"""What v0.11 adds: sources inside of the project, merges and reviews as settings, all milestones, and the start."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tests import test_v10


class Sources(test_v10.Documents):
    def test_no_document_outside_of_the_project_is_opened(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        outside = Path(folder.name).resolve() / "private.md"
        outside.write_text("The password of the theatre is seventeen letters long.\n", encoding="utf-8")
        own = self.root / "docs/outline.md"
        own.parent.mkdir(exist_ok=True)
        own.write_text("Row 37 stands near the pillar of the hall.\n", encoding="utf-8")
        self.spec(level="prototype", files=["docs/outline.md"])
        self.fill()
        link = self.root / "docs/link"
        if os.name == "nt":  # a junction, since Windows allows links only to some users
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), folder.name], check=True, capture_output=True)
        else:
            link.symlink_to(folder.name)
        self.addCleanup(link.rmdir if os.name == "nt" else link.unlink)
        sibling = self.root.parent / f"{self.root.name}-private"
        sibling.mkdir()
        self.addCleanup(shutil.rmtree, sibling)
        (sibling / "more.md").write_text("The password of the bar is one letter long.\n", encoding="utf-8")
        rows = [f"../{sibling.name}/more.md", f"../{outside.parent.name}/private.md", outside.as_posix(), "docs/link/private.md"]
        listed = self.root / "overlord/docs/specification-sources.md"
        listed.write_text(listed.read_text(encoding="utf-8").replace("text |  |", "text | 1 |") + "".join(f"| {row} | the whole text | 1 |\n" for row in rows), encoding="utf-8")
        opened, read = [], Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda path: opened.append(path.resolve()) or read(path)):
            result = self.spec()
        self.assertIn(own.resolve(), opened)
        self.assertFalse({outside, (sibling / "more.md").resolve()} & set(opened))
        self.assertNotIn("password", str(result))
        for row in rows:
            self.assertTrue(any(row in hint and "outside of the project" in hint for hint in result["hints"]), row)
        self.assertEqual(result["open"], [])


if __name__ == "__main__":
    unittest.main()
