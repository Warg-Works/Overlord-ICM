"""The browser page of the map. Its layout runs in node when there is one."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import codemap  # noqa: E402

PAGE = (Path(codemap.__file__).parent / "map_view.html").read_text(encoding="utf-8")
SCRIPT = PAGE[PAGE.index("<script>") + 8:PAGE.rindex("</script>")]
NODE = shutil.which("node")
LAYOUT = r"""
const box = n => [n.x - n.w / 2, n.y - n.h / 2, n.x + n.w / 2, n.y + n.h / 2]
const frame = f => [f.left, f.top, f.right, f.bottom]
const overlaps = boxes => boxes.flatMap((a, i) => boxes.slice(i + 1).filter(b => Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > 1 && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 1)).length
// Numbers that look random and are the same on every run.
let seed = 7
const next = top => (seed = seed * 16807 % 2147483647) % top
const project = (many, groups) => {
  const nodes = [...Array(many)].map((_, n) => ({ name: "n" + n, group: "g" + (n < groups ? n : next(groups)), room: 40, w: 40 + next(160), h: 40 + next(120) }))
  return [nodes, [...Array(many * 2)].map(() => [nodes[next(many)], nodes[next(many)]]).filter(([a, b]) => a !== b)]
}
const out = { cases: [] }
for (const [many, groups, ordered] of [[0, 1, false], [1, 1, false], [2, 2, true], [19, 6, true], [50, 3, false], [120, 30, false]]) {
  const begin = seed, run = () => { seed = begin; const [nodes, links] = project(many, groups); return [nodes, settled(nodes, links, ordered, 1.2)] }
  const [nodes, frames] = run(), [again] = run()
  const outside = nodes.filter(n => { const f = frames.find(one => one.name === n.group), b = box(n); return b[0] < f.left || b[1] < f.top || b[2] > f.right || b[3] > f.bottom }).length
  out.cases.push({ many, groups, same: JSON.stringify(nodes) === JSON.stringify(again), numbers: nodes.every(n => Number.isFinite(n.x + n.y)), outside,
    nodes: overlaps(nodes.map(box)), frames: overlaps(frames.map(frame)) })
}
out.direct = essential([["a", "b"], ["b", "c"], ["a", "c"], ["c", "d"], ["a", "d"]]).map(pair => pair.join("")).join()
out.circle = essential([["a", "b"], ["b", "a"], ["b", "c"], ["a", "c"]]).map(pair => pair.join("")).join()
const a = { x: 0, y: 0, w: 20, h: 20 }, b = { x: 200, y: 0, w: 20, h: 20 }, c = { x: 100, y: 0, w: 30, h: 30 }
out.straight = bend(a, b, [a, b])
out.around = bend(a, b, [a, b, c])
console.log(JSON.stringify(out))
"""


def function(name):
    start = SCRIPT.index(f"\nfunction {name}(")
    return SCRIPT[start:SCRIPT.index("\n}\n", start) + 3]


class Page(unittest.TestCase):
    def test_it_needs_nothing_from_elsewhere(self):
        addresses = set(re.findall(r"https?://[^\s\"'<>)]+", PAGE)) - {"http://www.w3.org/2000/svg"}
        self.assertEqual(addresses, set())
        self.assertNotRegex(PAGE, r"<link|<script src|@import|\bimport\(|\bfetch\(|innerHTML|Math\.random")

    def test_both_views_are_there(self):
        for part in ('id="layers"', 'id="webs"', "function showWeb("):
            self.assertIn(part, PAGE)


@unittest.skipUnless(NODE, "needs node")
class Layout(unittest.TestCase):
    def run_node(self, code, *options):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "page.js"
            file.write_text(code, encoding="utf-8")
            r = subprocess.run([NODE, *options, str(file)], capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_script_is_valid(self):
        self.run_node(SCRIPT.replace("/*DATA*/null", "{}"), "--check")

    def test_layout(self):
        out = json.loads(self.run_node("".join(map(function, ("arrange", "settled", "essential", "bend"))) + LAYOUT))
        for case in out["cases"]:
            with self.subTest(many=case["many"], groups=case["groups"]):
                self.assertTrue(case["same"], "the same code must give the same picture")
                self.assertTrue(case["numbers"])
                self.assertEqual((case["nodes"], case["frames"], case["outside"]), (0, 0, 0))
        self.assertEqual(out["direct"], "ab,bc,cd")
        self.assertEqual(out["circle"], "ab,ba,ac")  # b reaches c through a
        self.assertIn("Q100.0,0.0", out["straight"])
        self.assertNotIn("Q100.0,0.0", out["around"])


if __name__ == "__main__":
    unittest.main()
