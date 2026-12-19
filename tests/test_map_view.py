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
// There is no canvas in node, so every letter is as wide as the next one.
const wide = text => text.length * 7, font = () => "", out = { cases: [] }
// Numbers that look random and are the same on every run.
let seed = 7
const next = top => (seed = seed * 16807 % 2147483647) % top
const project = (many, groups) => {
  const hubs = [...Array(many)].map((_, n) => ({ id: "n" + n, label: "component-" + n, kind: "part", fan: [...Array(next(30))].map((_, m) => ({ id: n + "." + m, kind: "file", weight: next(10) / 10 })) }))
  const sets = [...Array(groups)].map((_, n) => ({ name: "g" + n, members: hubs.filter((_, m) => m % groups === n) })).filter(set => set.members.length)
  const pairs = [...Array(many * 2)].map(() => [hubs[next(many)], hubs[next(many)]]).filter(([a, b]) => a !== b)
  tie(hubs, pairs)
  return arrange({ hubs, sets, lines: steps(hubs, pairs).map(([a, b]) => ({ a, b, arrow: true })) })
}
// Pairs of one color that touch, and that touch the same one. Two touch when nothing stands between them.
const twice = sets => {
  const gap = (a, b) => Math.max(0, Math.min(...a.members.flatMap(one => b.members.map(other => Math.hypot(one.x - other.x, one.y - other.y) - one.most - other.most))))
  const touch = (a, b) => a !== b && sets.every(c => c === a || c === b || gap(a, c) ** 2 + gap(c, b) ** 2 >= gap(a, b) ** 2)
  const pairs = sets.flatMap((a, i) => sets.slice(i + 1).filter(b => a.hue === b.hue).map(b => [a, b]))
  const slot = set => Number(set.hue.match(/\d+/)?.[0]) - 1, kin = sets.flatMap((a, i) => sets.slice(i + 1).filter(b => alike.has([slot(a), slot(b)].sort().join("")) && touch(a, b)))
  return [pairs.filter(([a, b]) => touch(a, b)).length, pairs.filter(([a, b]) => sets.some(c => touch(a, c) && touch(c, b))).length, kin.length]
}
for (const [many, groups] of [[0, 1], [1, 1], [2, 2], [19, 6], [48, 5], [60, 16], [15, 15], [40, 40]]) {
  const begin = seed, run = () => { seed = begin; return project(many, groups) }, made = run(), all = [...made.all.values()]
  const places = one => JSON.stringify([...one.all.values()].map(({ x, y, r }) => [x, y, r]))
  out.cases.push({ many, groups, same: places(made) === places(run()), numbers: all.every(one => Number.isFinite(one.x + one.y + one.r)),
    touching: all.flatMap((a, i) => all.slice(i + 1).filter(b => Math.hypot(a.x - b.x, a.y - b.y) < a.r + b.r)).length, outside: all.filter(one => Math.abs(one.x) > made.wide / 2 + 9 || Math.abs(one.y) > made.high / 2 + 9).length,
    colors: twice(made.sets) })
}
const linked = text => { const all = new Map(); const pairs = text.split(" ").map(pair => [...pair].map(id => all.get(id) || all.set(id, { id, label: id }).get(id))); tie([...all.values()], pairs); return [[...all.values()], pairs] }
const named = pairs => pairs.map(pair => pair.map(one => one.id).join("")).join()
out.direct = named(steps(...linked("ab bc ac cd ad")))
out.circle = named(steps(...linked("ab bc ca")))
out.clusters = clusters(...linked("ab bc ca de ef fd cd")).map(({ members }) => members.map(one => one.id).sort().join("")).sort()
out.floors = floors(linked("ab bc ac cd xy")[0]).map(([, list]) => list.map(one => one.id).sort().join(""))
const a = { x: 0, y: 0, r: 10 }, b = { x: 200, y: 0, r: 10 }
out.straight = bend(a, b, [a, b])
out.around = bend(a, b, [a, b, { x: 100, y: 0, r: 15 }])
// Floors of boxes, and all ways between them: straight pieces that cross no box.
const rows = [[0, 150, 300], [40, 210], [0, 100, 200, 330], [60]].map((lefts, n) => lefts.map(x => [x, n * 100, x + 80, n * 100 + 60])), boxes = rows.flat()
out.crossed = boxes.flatMap(from => boxes.filter(to => to !== from).flatMap(to => [6, -6].filter(aside => {
  const way = path(rows, from, to, aside)
  return way.slice(1).some(([x2, y2], n) => { const [x1, y1] = way[n]; return (x1 !== x2 && y1 !== y2) || boxes.some(box => Math.max(x1, x2) > box[0] && Math.min(x1, x2) < box[2] && Math.max(y1, y2) > box[1] && Math.min(y1, y2) < box[3]) })
}))).length
out.rounded = rounded(path(rows, boxes[0], boxes.at(-1), 6))
console.log(JSON.stringify(out))
"""
RESIZED = r"""
// The chosen hub lies right under the panel of a small window.
const svg = { clientWidth: 0, clientHeight: 0 }, box = (left, top, right, bottom) => ({ getBoundingClientRect: () => ({ left, top, right, bottom, width: right - left, height: bottom - top }) })
const web = { svg, world: { setAttribute() {} }, scene: { wide: 400, high: 300 }, lit: { roles: new Map([[{ shape: box(500, 100, 520, 120) }, "own"]]) } }
const eye = { x: 0, y: 0, k: 1, fit: 1, whole: true, flight: 0 }, calm = { matches: true }, looked = () => {}, cancelAnimationFrame = () => {}, requestAnimationFrame = () => 1
const getComputedStyle = () => ({ position: "absolute" }), detail = box(400, 0, 600, 300), board = box(0, 0, 600, 300), seen = []
const size = (wide, high) => { svg.clientWidth = wide; svg.clientHeight = high; resized(); seen.push([eye.x, eye.y, eye.k, eye.whole]) }
overall(); seen.push(eye.k > 0)
size(1000, 700)
web.lit.roles.clear()
size(600, 400)
move(50, 0)
size(1000, 700)
console.log(JSON.stringify(seen))
"""
PARTS = ("judge", "tie", "clusters", "steps", "measure", "fits", "arrange", "place", "tangle", "paintSets", "beside", "fan", "bend", "floors", "path", "rounded")


def function(name):
    start = SCRIPT.index(f"\nfunction {name}(")
    return SCRIPT[start:SCRIPT.index("\n}\n", start) + 3]


def constant(name):
    return re.search(rf"^const {name} = .*$", SCRIPT, re.MULTILINE).group() + "\n"


class Page(unittest.TestCase):
    def test_it_needs_nothing_from_elsewhere(self):
        addresses = set(re.findall(r"https?://[^\s\"'<>)]+", PAGE)) - {"http://www.w3.org/2000/svg"}
        self.assertEqual(addresses, set())
        self.assertNotRegex(PAGE, r"<link|<script src|@import|\bimport\(|\bfetch\(|(inner|outer)HTML|insertAdjacentHTML|setHTML|document\.write|DOMParser|createContextualFragment|Math\.random")

    def test_both_views_are_there(self):
        for part in ('id="layers"', 'id="webs"', "function showLayers(", "function showWeb("):
            self.assertIn(part, PAGE)

    def test_the_app_hears_where_one_is_and_its_shortcuts(self):
        self.assertIn('parent.postMessage({ map: location.hash }, "*")', SCRIPT)
        self.assertIn('parent.postMessage({ keys: event.code }, "*")', SCRIPT)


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
        out = json.loads(self.run_node("".join(map(constant, ("far", "control", "alike"))) + "".join(map(function, PARTS)) + LAYOUT))
        for case in out["cases"]:
            with self.subTest(many=case["many"], groups=case["groups"]):
                self.assertTrue(case["same"], "the same code must give the same picture")
                self.assertTrue(case["numbers"])
                touching, apart, kin = case["colors"]
                self.assertEqual((case["touching"], case["outside"], touching), (0, 0, 0))
                if case["many"] == case["groups"]:  # groups that lie apart: no color twice two steps apart either
                    self.assertEqual(apart, 0)
                if case["groups"] <= 3:  # the first three colors are far apart from each other
                    self.assertEqual(kin, 0)
        self.assertEqual(out["direct"], "ab,bc,cd")
        self.assertEqual(out["circle"], "ab,bc")  # a circle is cut once
        self.assertEqual(out["clusters"], ["abc", "def"])
        self.assertEqual(out["floors"], ["ax", "by", "c", "d"])  # everything stands above what it uses
        self.assertEqual(out["straight"], 0)
        self.assertNotEqual(out["around"], 0)
        self.assertEqual(out["crossed"], 0, "a line must not run through a card")
        self.assertNotIn("NaN", out["rounded"])

    def test_the_web_fits_again_when_the_window_changes_its_size(self):
        names = ("uncover", "fitting", "look", "glide", "overall", "move", "resized")
        late, covered, smaller, moved = json.loads(self.run_node("".join(map(function, names)) + RESIZED))
        self.assertTrue(late)  # without a size the picture stays the right way around
        self.assertNotEqual(covered[0], 0)  # out from under the panel
        self.assertTrue(covered[3])  # which is no move of the user's
        self.assertEqual(smaller, [0, 0, 1.1, True])
        self.assertEqual(moved, [50, 0, 1.1, False])  # where the user looks it stays
        self.assertIn("new ResizeObserver(", SCRIPT)  # also when only the board changes


if __name__ == "__main__":
    unittest.main()
