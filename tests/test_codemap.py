"""Component maps generated from a Cargo workspace."""
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codemap  # noqa: E402
import work  # noqa: E402
from test_v04 import V04  # noqa: E402

FILES = {
    "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\nexclude = ["crates/old"]\n'
                  '[workspace.dependencies]\nbase = { package = "game-core", path = "crates/game-core" }\nserde = "1"\n',
    "crates/old/Cargo.toml": '[package]\nname = "old"\n',
    "crates/notes/readme.txt": "not a crate",
    "crates/game-core/Cargo.toml": '[package]\nname = "game-core"\ndescription = "Shared | basics."\n',
    "crates/game-core/src/lib.rs": "pub struct Id;\n",
    "crates/world/Cargo.toml": '[package]\nname = "world"\n[dependencies]\nbase = { workspace = true }\n'
                               'serde = { workspace = true }\n[dev-dependencies]\nview = { path = "../view" }\n',
    "crates/world/src/lib.rs": "//! Everything that exists.\n//! More on the same paragraph.\n//!\n//! Details.\n"
                               "mod error;\nmod goods;\nmod shelf;\npub use goods::Good;\n",
    "crates/world/src/error.rs": "pub enum WorldError { A }\n",
    "crates/world/src/goods.rs": "//! Goods.\nuse crate::error::WorldError;\npub struct Good;\npub(crate) fn weigh() {}\n"
                                 "fn hidden() {}\npub const MAX: u32 = 1;\n#[cfg(test)]\nmod tests {\n    use crate::shelf::Shelf;\n}\n",
    "crates/world/src/shelf/mod.rs": "//! Shelves.\nmod row;\nuse crate::{Good, error::{self, WorldError}};\n"
                                     "// crate::nothing::here\npub struct Shelf;\npub async fn fill() {}\n",
    "crates/world/src/shelf/row.rs": "//! One row.\nuse super::Shelf;\nuse super::super::goods::weigh;\n",
    "crates/world/src/tests/inner.rs": "//! Checks inside.\nuse crate::goods::Good;\n",
    "crates/world/tests/shelves.rs": "//! Shelves keep goods.\n",
    "crates/world/tests/common/mod.rs": "",
    "crates/world/examples/shop.rs": "",
    "crates/view/Cargo.toml": '[package]\nname = "view"\n[target.\'cfg(windows)\'.dependencies]\nworld = { path = "../world" }\n'
                              '[dependencies]\nrenamed = { package = "game-core", path = "../game-core" }\n',
    "crates/view/src/main.rs": "//! The window.\nmod paint;\nfn main() { paint::draw(); }\n",
    "crates/view/src/paint.rs": "pub fn draw() {}\n",
}


class Codemap(V04):
    def setUp(self):
        super().setUp()
        for name, text in FILES.items():
            self.write(name, text)
        self.graph = self.root / "overlord" / "tooling" / "graph.md"
        self.map = self.docs / "map"

    def update(self):
        return work.work("map", path=self.info)["map"]

    def components(self):
        return {c.name: c for c in codemap.scan(self.root)}

    def page(self, name):
        return (self.map / f"{name}.md").read_text(encoding="utf-8")

    def test_components_and_their_links(self):
        found = self.components()
        self.assertEqual(sorted(found), ["game-core", "view", "world"])
        self.assertEqual(found["view"].uses, ["game-core", "world"])
        self.assertEqual(found["world"].uses, ["game-core"])  # not its dev-dependency
        self.assertEqual(found["world"].libraries, ["serde"])
        self.assertEqual(found["world"].about, "Everything that exists. More on the same paragraph.")
        self.assertEqual(found["game-core"].about, "Shared | basics.")

    def test_files_items_and_uses(self):
        files = {f.name: f for f in self.components()["world"].files}
        self.assertEqual(sorted(files), ["error.rs", "goods.rs", "lib.rs", "shelf/mod.rs", "shelf/row.rs"])
        self.assertEqual(files["goods.rs"].items, ["Good", "weigh", "MAX"])
        self.assertEqual(files["goods.rs"].uses, ["error.rs"])  # the inline tests do not count
        self.assertEqual(files["shelf/mod.rs"].uses, ["error.rs", "goods.rs"])  # Good through lib.rs
        self.assertEqual(files["shelf/row.rs"].uses, ["goods.rs", "shelf/mod.rs"])
        self.assertEqual({f.name: f.uses for f in self.components()["view"].files}["main.rs"], ["paint.rs"])
        self.assertEqual([t.name for t in self.components()["world"].tests],
                         ["examples/shop.rs", "src/tests/inner.rs", "tests/shelves.rs"])

    def test_pages(self):
        r = self.update()
        page = self.page("world")
        for text in ("# world\n", "Everything that exists.", "`crates/world`", "[game-core](game-core.md)", "[view](view.md)",
                     "| `goods.rs` | Goods. | Good, weigh, MAX | error |", "`tests/shelves.rs`: Shelves keep goods.", "```mermaid"):
            self.assertIn(text, page)
        self.assertEqual(r["undescribed"], ["crates/view/src/paint.rs", "crates/world/src/error.rs"])
        self.assertIn("Shared \\| basics.", self.graph.read_text(encoding="utf-8"))
        broken = [(f.name, link) for f in [self.graph, *self.map.glob("*.md")]
                  for link in re.findall(r"\]\(([^)#]+)\)", f.read_text(encoding="utf-8"))
                  if not (f.parent / link).exists()]
        self.assertEqual(broken, [])

    def test_second_run_changes_nothing_even_with_crlf(self):
        self.assertTrue(self.update()["changed"])
        self.assertNotIn("changed", self.update())
        page = self.map / "world.md"
        page.write_bytes(page.read_bytes().replace(b"\n", b"\r\n"))
        self.assertNotIn("changed", self.update())
        self.write("crates/world/src/goods.rs", FILES["crates/world/src/goods.rs"] + "fn more() { let x = 1; }\n")
        self.assertNotIn("changed", self.update())  # a body is not structure

    def test_removed_component_loses_its_page_and_notes_stay(self):
        self.update()
        (self.map / "notes.md").write_text("mine", encoding="utf-8")
        (self.root / "crates/view/Cargo.toml").unlink()
        self.assertIn("view.md", self.update()["changed"])
        self.assertFalse((self.map / "view.md").exists())
        self.assertEqual((self.map / "notes.md").read_text(encoding="utf-8"), "mine")

    def test_layers_and_planned_parts(self):
        text = self.graph.read_text(encoding="utf-8")
        start, end = text.index("## Layers"), text.index("## Planned")
        self.graph.write_text(text[:start] + "## Layers\n\n- **Screen**: view, `sound` (planned)\n- World: world\n- **Edge** (planned): `edge` (planned)\n\n" + text[end:],
                              encoding="utf-8")
        r = self.update()
        self.assertEqual(r["without_layer"], ["game-core"])
        text = self.graph.read_text(encoding="utf-8")
        self.assertRegex(text, r'subgraph \w+\["Screen"\]')
        self.assertRegex(text, r'subgraph \w+\["Edge \(planned\)"\]')  # no markdown left in a layer's name
        self.assertNotIn("Edge**", (self.map / "index.html").read_text(encoding="utf-8"))
        self.assertRegex(text, r'\["sound"\]:::planned')
        self.assertIn("| sound | Planned | Screen |", text)
        self.assertIn("- **Layer:** Screen", self.page("view"))
        self.assertIn("- **Screen**: view, `sound` (planned)", text)
        self.assertIn("sound", (self.map / "index.html").read_text(encoding="utf-8"))

    def test_old_graph_gets_the_block_at_its_end(self):
        self.graph.write_text("# Project Architecture\n\nBy hand.\n", encoding="utf-8")
        self.update()
        self.update()
        text = self.graph.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Project Architecture\n\nBy hand.\n"))
        self.assertEqual(text.count(codemap.START), 1)
        self.graph.write_text(text.replace(codemap.END, ""), encoding="utf-8")
        self.assertIn("marker", work.work("map", path=self.info)["error"])

    def test_page_by_hand_is_not_overwritten(self):
        self.map.mkdir(exist_ok=True)
        (self.map / "world.md").write_text("mine", encoding="utf-8")
        self.assertIn("world.md", work.work("map", path=self.info)["error"])

    def test_diagrams_use_only_known_forms(self):
        text = self.graph.read_text(encoding="utf-8")
        self.graph.write_text(text.replace("<!-- Example:", "- **A \"B\" [c]**: view, sound (planned)\n\n<!-- Example:"), encoding="utf-8")
        self.update()
        block = self.graph.read_text(encoding="utf-8").partition(codemap.START)[2]
        for body in re.findall(r"```mermaid\n(.*?)```", block + self.page("world"), re.S):
            head, *lines = body.rstrip("\n").split("\n")
            self.assertRegex(head, r"^flowchart (TB|LR)$")
            named, used, depth = set(), set(), 0
            for line in map(str.strip, lines):
                if node := re.fullmatch(r'(n_\w+)\["[^"\[\]]+"\](:::planned)?', line):
                    self.assertNotIn(node[1], named)
                    named.add(node[1])
                elif arrow := re.fullmatch(r"(n_\w+) --> (n_\w+)", line):
                    used.update(arrow.groups())
                elif re.fullmatch(r'subgraph layer\d+\["[^"\[\]]+"\]', line):
                    depth += 1
                elif line == "end":
                    depth -= 1
                else:
                    self.assertEqual(line, "classDef planned stroke-dasharray: 5 5")
            self.assertEqual((used - named, depth), (set(), 0))

    def test_gate_refreshes_and_never_fails_on_the_map(self):
        self.green()
        self.assertIn("world.md", self.gate("M1.1.1")["map"]["changed"])
        self.write("Cargo.toml", "[workspace\n")
        self.check("M1.1", "check_x.py")
        r = self.gate("M1.1")
        self.assertNotIn("error", r)
        self.assertIn("Cargo.toml", r["map"]["error"])

    def test_a_gate_says_nothing_of_a_map_before_there_is_code(self):
        for file in self.root.rglob("*"):
            if file.suffix in {".py", ".toml", ".rs"} and "overlord" not in file.relative_to(self.root).parts:
                file.unlink()
        self.write("tests/test_page.py", "import unittest\n")  # a language of the map, and nothing but tests
        self.assertEqual(work._refresh_map(self.info, self.info.read_text(encoding="utf-8")), {})  # an error beside a passed gate reads as if it had failed
        self.assertIn("code was found", work.work("map", path=self.info)["error"])  # whoever asks for the map is told

    def test_other_projects_keep_their_graph(self):
        for file in self.root.rglob("*"):
            if file.suffix in {".py", ".toml", ".rs"} and "overlord" not in file.relative_to(self.root).parts:
                file.unlink()
        self.write("main.rb", "puts 1")
        before = self.graph.read_bytes()
        error = work.work("map", path=self.info)["error"]
        for language in ("Rust", "Python", "TypeScript", "Go", "C++", "Java", "SQL"):
            self.assertIn(language, error)
        self.assertEqual(work._refresh_map(self.info, self.info.read_text(encoding="utf-8")), {})
        self.assertEqual(self.graph.read_bytes(), before)

    def test_html_cannot_be_broken_by_descriptions(self):
        self.write("crates/view/src/main.rs", "//! </script><script>alert(1)</script>\n")
        self.update()
        self.assertNotIn("<script>alert", (self.map / "index.html").read_text(encoding="utf-8"))


TYPES = {
    "Cargo.toml": '[workspace]\nmembers = ["base", "shop"]\n',
    "base/Cargo.toml": '[package]\nname = "base"\n',
    "base/src/lib.rs": "pub trait Module { fn start(&self); fn stop(&self) {} }\n",
    "shop/Cargo.toml": '[package]\nname = "shop"\n[dependencies]\nbase = { path = "../base" }\n',
    "shop/src/lib.rs": "mod goods;\nmod store;\npub use goods::Good;\n",
    "shop/src/goods.rs": """
/// What can be traded.
/// More.
#[derive(Clone, Debug)]
pub struct Good {
    /// In grams.
    pub weight: u32,
    #[serde(default = "x")]
    pub(crate) kind: Kind,
    names: std::collections::HashMap<String, Vec<u8>>,
}
impl Good {
    pub fn new() -> Self { let a = '{'; Good::other() }
    pub(crate) async fn weigh(&self) -> u32 { 1 }
    fn hidden(&self) {}
}
pub enum Kind { Food { days: u32, of: Grade }, Tool(Grade), None }
pub struct Grade(pub u8);
pub struct Alone;
""",
    "shop/src/store.rs": """
use crate::Good;
use crate::goods::Grade;
use base::Module;
use other::Kind;
pub struct Store<T: Clone> where T: Send {
    goods: Vec<Good>,
    best: Option<Box<Good>>,
    grade: std::sync::Arc<Grade>,
    foreign: Kind,
    also: other::Good,
    run: fn(u8, Good) -> Vec<Grade>,
    next: Option<Box<Store<T>>>,
}
pub trait Shelf { fn put(&mut self, good: Good); }
impl<T: Clone> Shelf for Store<T> {
    fn put(&mut self, good: Good) {}
}
impl<T> Module for Store<T> { fn start(&self) {} }
impl<T> std::fmt::Display for Store<T> {}
#[cfg(test)]
mod tests { struct Hidden; }
""",
}


class Types(V04):
    def setUp(self):
        super().setUp()
        for name, text in TYPES.items():
            self.write(name, text)

    def types(self):
        return {t.name: t for c in codemap.scan(self.root) if c.name == "shop" for t in c.types}

    def test_kinds_members_and_descriptions(self):
        found = self.types()
        self.assertEqual({n: t.kind for n, t in found.items()}, {
            "Good": "struct", "Kind": "enum", "Grade": "struct", "Alone": "struct", "Store": "struct", "Shelf": "trait"})
        good = found["Good"]
        self.assertEqual((good.file, good.public, good.about), ("goods.rs", True, "What can be traded. More."))
        self.assertEqual(good.fields, [("weight", "u32"), ("kind", "Kind"), ("names", "String to u8[]")])
        self.assertEqual(good.functions, ["new", "weigh"])
        self.assertEqual(found["Kind"].fields, [("Food", ""), ("Tool", ""), ("None", "")])
        self.assertEqual(found["Grade"].fields, [("0", "u8")])
        self.assertEqual(found["Shelf"].functions, ["put"])
        self.assertEqual(dict(found["Store"].fields)["best"], "Good?")

    def test_links(self):
        found = self.types()
        self.assertEqual(found["Good"].holds, {"Kind": ""})
        self.assertEqual(found["Kind"].holds, {"Grade": ""})
        # Kind and other::Good come from another crate, and a type does not link to itself.
        self.assertEqual(found["Store"].holds, {"Good": "many", "Grade": ""})
        self.assertEqual(found["Store"].implements, ["Shelf"])
        self.assertEqual(found["Store"].outside, ["implements Module (base)"])

    def test_page_shows_a_class_diagram(self):
        self.assertNotIn("error", work.work("map", path=self.info))
        page = (self.docs / "map" / "shop.md").read_text(encoding="utf-8")
        self.assertIn("## Main types", page)
        self.assertNotIn("flowchart", page)
        body = re.search(r"```mermaid\nclassDiagram\n(.*?)```", page, re.S)[1]
        for line in ('Store *-- "many" Good : holds', "Kind *-- Grade : one of", "Store ..|> Shelf : implements",
                     "<<enumeration>>", "<<trait>>", "weight: u32", "new()"):
            self.assertIn(line, body)
        self.assertNotIn("Alone", body)
        for line in map(str.strip, body.strip().split("\n")):  # only forms that Mermaid documents
            self.assertRegex(line, r'^(class \w+( \{)?|\}|<<\w+>>|\w+(: [^{}<>~()]+)?|\w+\(\)|and \d+ more'
                                   r'|\w+ (\*--|\.\.\|>)( "[a-z]+")? \w+ : (holds|one of|implements))$')

    def test_a_large_crate_shows_its_main_types_only(self):
        many = "".join(f"pub struct T{n} {{ next: T{n + 1}, hub: Hub }}\n" for n in range(40))
        self.write("shop/src/goods.rs", TYPES["shop/src/goods.rs"] + many + "pub struct T40;\npub struct Hub;\n")
        page = codemap._page(next(c for c in codemap.scan(self.root) if c.name == "shop"))
        self.assertLessEqual(len(re.findall(r"^ +class \w+", page, re.M)), codemap.MAIN_TYPES)
        self.assertRegex(page, r"The \d+ most connected of 48 types")

    def test_browser_data_has_every_type_and_is_split_into_lines(self):
        work.work("map", path=self.info)
        view = (self.docs / "map" / "index.html").read_text(encoding="utf-8")
        import json
        data = json.loads(re.search(r"^const data = (.*?)^const parts", view, re.M | re.S)[1])
        self.assertEqual(len(data["components"]["shop"]["types"]), 6)
        self.assertLess(max(map(len, view.splitlines())), 1500)


class Drawing(unittest.TestCase):
    def test_implied_arrows_are_left_out(self):
        edges = {("a", "b"), ("b", "c"), ("a", "c"), ("c", "d"), ("a", "d")}
        self.assertEqual(codemap.essential(edges), [("a", "b"), ("b", "c"), ("c", "d")])

    def test_cycles_keep_everything_reachable(self):
        edges = {("a", "b"), ("b", "a"), ("b", "c"), ("a", "c")}
        kept = codemap.essential(edges)
        self.assertIn(("a", "b"), kept)
        self.assertIn(("b", "a"), kept)
        self.assertEqual(len(kept), 3)


if __name__ == "__main__":
    unittest.main()
