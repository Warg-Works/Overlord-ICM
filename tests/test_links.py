import re
import unittest
from pathlib import Path
from urllib.parse import unquote

REPO = Path(__file__).resolve().parents[1]
OVERLORD = REPO / "overlord"
LINK = re.compile(r"\]\(([^)\s]+)\)")


class LinkTests(unittest.TestCase):
    def test_relative_links_resolve(self):
        broken = []
        for md in sorted(p for place in (OVERLORD, REPO / ".opencode", REPO / ".agents", REPO / ".claude", REPO / "docs", REPO / "README.md", REPO / "CONTRIBUTING.md")
                         for p in ([place] if place.is_file() else place.rglob("*.md"))):
            if {OVERLORD / "docs", OVERLORD / "templates"} & set(md.parents):  # links of a template count where it is copied to
                continue
            for raw in LINK.findall(md.read_text(encoding="utf-8")):
                if raw.startswith(("http", "#", "mailto:")):
                    continue
                target = unquote(raw.split("#")[0].strip("<>"))
                if target and not (md.parent / target).exists():
                    broken.append(f"{md.relative_to(REPO)} -> {raw}")
        self.assertEqual([], broken)


if __name__ == "__main__":
    unittest.main()
