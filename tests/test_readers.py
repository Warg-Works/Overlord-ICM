"""Component maps of projects in Python, JavaScript, TypeScript, Go, C, C++, Java and SQL."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlord" / "tooling"))
import codemap  # noqa: E402
from readers import base  # noqa: E402


class Reader(unittest.TestCase):
    files = {}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write(self.files)

    def write(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def scan(self, name="Shop"):
        return {c.name: c for c in codemap.scan(self.root, name)}

    def types(self, component):
        return {t.name: t for t in self.scan()[component].types}

    def uses(self, component):
        return {f.name: f.uses for f in self.scan()[component].files}

    def about(self, component):
        return {f.name: f.about for f in self.scan()[component].files}


class Python(Reader):
    files = {
        "pyproject.toml": '[project]\nname = "shop-api"\ndescription = "Sells things."\ndependencies = ["fastapi"]\n',
        "src/shop/__init__.py": "",
        "src/shop/main.py": '"""Starts the server."""\nimport os\nfrom fastapi import FastAPI\nfrom shop.api import routes\nfrom .store import Store\n\n'
                            "app = FastAPI()\n\ndef run():\n    routes.setup(Store())\n",
        "src/shop/store/__init__.py": "from .orders import Order, Store\n__all__ = ['Order', 'Store']\n",
        "src/shop/store/goods.py": '"""Goods and their prices.\n\nMore text.\n"""\nfrom dataclasses import dataclass\nfrom enum import Enum\n\n'
                                   'class Grade(Enum):\n    LOW = 1\n    HIGH = 2\n\n@dataclass\nclass Good:\n    """One thing to sell."""\n'
                                   "    name: str\n    grade: Grade | None = None\n    _hidden: int = 0\n",
        "src/shop/store/orders.py": "# Orders and who keeps them.\nfrom __future__ import annotations\nfrom typing import Optional, Protocol\nimport abc\n"
                                    "from .goods import Good\n\nLIMIT = 10\n\nclass Keeper(Protocol):\n    def keep(self, order: Order) -> None: ...\n\n"
                                    "class Order:\n    def __init__(self, goods: list[Good], note: Optional[str] = None):\n        self.goods = goods\n"
                                    "        self.note = note\n        self.count = 0\n        self._by_name: dict[str, Good] = {}\n\n"
                                    "    def total(self) -> int:\n        return 0\n\n    def _secret(self): ...\n\n"
                                    "class Store(Keeper):\n    def __init__(self):\n        self.first = Order([])\n\n    async def keep(self, order): ...\n",
        "src/shop/api/__init__.py": '"""The web interface."""\n',
        "src/shop/api/routes.py": "import shop.store.goods\nfrom shop.store import Order\n\nclass Basket(Order):\n    extra: 'shop.store.goods.Good'\n\ndef setup(store): ...\n",
        "src/shop/api/broken.py": "def oops(:\n",
        **{f"src/shop/api/r{n}.py": '"""Route."""\n' for n in range(6)},
        "tests/test_orders.py": '"""Orders add up."""\nfrom shop.store import Order\n',
        "tests/conftest.py": "",
    }

    def test_components(self):
        found = self.scan()
        self.assertEqual(sorted(found), ["api", "shop-api", "store"])
        self.assertEqual((found["api"].path, found["api"].about), ("src/shop/api", "The web interface."))
        self.assertEqual(found["shop-api"].about, "Sells things.")
        self.assertEqual((found["api"].uses, found["shop-api"].uses, found["store"].uses), (["store"], ["api", "store"], []))
        self.assertEqual(found["store"].used_by, ["api", "shop-api"])
        self.assertEqual(found["shop-api"].libraries, ["fastapi"])
        self.assertEqual(found["store"].language, "Python")
        self.assertEqual([(t.name, t.about) for t in found["store"].tests], [("tests/test_orders.py", "Orders add up.")])

    def test_files(self):
        files = {f.name: f for f in self.scan()["store"].files}
        self.assertEqual(files["goods.py"].about, "Goods and their prices.")
        self.assertEqual(files["orders.py"].about, "Orders and who keeps them.")
        self.assertEqual(files["orders.py"].items, ["LIMIT", "Keeper", "Order", "Store"])
        self.assertEqual(files["orders.py"].uses, ["goods.py"])
        self.assertIn("broken.py", {f.name for f in self.scan()["api"].files})

    def test_types(self):
        found = self.types("store")
        self.assertEqual((found["Grade"].kind, found["Grade"].fields), ("enum", [("LOW", ""), ("HIGH", "")]))
        self.assertEqual(found["Good"].about, "One thing to sell.")
        self.assertEqual(found["Good"].fields, [("name", "str"), ("grade", "Grade?")])
        self.assertEqual(found["Good"].holds, {"Grade": ""})
        self.assertEqual(found["Order"].fields, [("goods", "Good[]"), ("note", "str?"), ("count", "int"), ("by_name", "str to Good")])
        self.assertEqual((found["Order"].holds, found["Order"].functions), ({"Good": "many"}, ["total"]))
        self.assertEqual((found["Keeper"].kind, found["Store"].extends), ("interface", ["Keeper"]))
        self.assertEqual(found["Store"].holds, {"Order": ""})
        self.assertEqual(self.types("api")["Basket"].outside, ["extends Order (store)", "holds Good (store)"])


class PythonModels(Reader):
    files = {
        "app/models.py": "from django.db import models\n\nclass Customer(models.Model):\n    name = models.CharField(max_length=9)\n\n"
                         "class Order(models.Model):\n    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)\n"
                         "    friends = models.ManyToManyField('Customer')\n    class Meta:\n        ordering = []\n",
        "app/views.py": "import app.models\n",
    }

    def test_models(self):
        found = {t.name: t for c in self.scan().values() for t in c.types}
        self.assertEqual(found["Customer"].fields, [("name", "CharField")])
        self.assertEqual(found["Order"].fields, [("customer", "Customer"), ("friends", "Customer")])
        self.assertEqual(found["Order"].holds, {"Customer": "many"})


class TypeScript(Reader):
    files = {
        "package.json": '{"name": "shop", "private": true, "workspaces": ["packages/*"]}',
        "packages/web/package.json": '{"name": "@shop/web", "description": "The storefront.", "dependencies": {"react": "19", "@shop/core": "*"}}',
        "packages/web/tsconfig.json": '{\n  // shared\n  "compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["./src/*"],}},\n}',
        "packages/web/vite.config.ts": "export default {}",
        "packages/web/src/App.tsx": "/** Shows the shop. */\nimport React, { useState } from 'react'\nimport { Basket, type Good } from '@shop/core'\n"
                                    "import { Card } from '@/components/Card'\nimport './app.css'\n\n"
                                    "interface AppProps extends Base { goods: Good[]; onPick?: (good: Good) => void }\n"
                                    "type Base = { title: string }\n\n"
                                    "export default function App({ goods }: AppProps) {\n  const re = /[\"'{]/g\n  return <p>Don't {`a ${goods.length} // no`}</p>\n}\n",
        "packages/web/src/components/Card.tsx": "'use client'\n// One card.\nimport type { Good } from '@shop/core/goods'\n"
                                                "export const Card = ({ good }: { good: Good }) => <div>{good.name}</div>\n",
        "packages/web/src/App.test.tsx": "import App from './App'\n",
        "packages/core/package.json": '{"name": "@shop/core"}',
        "packages/core/src/index.ts": "export * from './goods.js'\nexport { Basket as default, Basket } from './basket'\n",
        "packages/core/src/goods.ts": "/**\n * What the shop sells.\n * @module goods\n */\nexport type Grade = 'low' | 'high'\nexport enum Size { Small, Big = 1 << 2, Huge = 'x' }\n"
                                      "export type Id = string\nexport interface Good {\n  readonly id: Id\n  grade: Grade | null\n  tags?: Set<string>\n  price(): number\n}\n",
        "packages/core/src/basket.ts": "import { Good, Size as S } from './goods'\n\nexport interface Keeper<T> { keep(thing: T): void }\n\n"
                                       "/** What a customer picked. */\nexport class Basket<T extends Good = Good> implements Keeper<Good> {\n"
                                       "  static limit = 5\n  #secret = 1\n  private goods: Map<string, Good> = new Map()\n  size = new Holder()\n"
                                       "  constructor(private readonly kind: S, plain: number) {\n    if (plain < 3) { this.other = 1 }\n  }\n"
                                       "  keep(thing: Good): void { for (let i = 0; i < 3; i++) { run(i) } }\n  clear = () => { this.goods.clear() }\n"
                                       "  private hide() {}\n  get total(): number { return 1 }\n}\nclass Holder {}\n",
    }

    def test_components(self):
        found = self.scan()
        self.assertEqual(sorted(found), ["core", "web"])
        self.assertEqual((found["web"].path, found["web"].language), ("packages/web/src", "TypeScript"))
        self.assertEqual((found["web"].about, found["web"].uses), ("The storefront.", ["core"]))
        self.assertEqual(found["web"].libraries, ["react"])
        self.assertEqual([t.name for t in found["web"].tests], ["packages/web/src/App.test.tsx"])

    def test_files(self):
        self.assertEqual(self.about("web"), {"App.tsx": "Shows the shop.", "components/Card.tsx": "One card."})
        self.assertEqual(self.about("core")["goods.ts"], "What the shop sells.")
        self.assertEqual(self.uses("web")["App.tsx"], ["components/Card.tsx"])
        self.assertEqual(self.uses("core"), {"basket.ts": ["goods.ts"], "goods.ts": [], "index.ts": ["basket.ts", "goods.ts"]})
        files = {f.name: f.items for f in self.scan()["core"].files}
        self.assertEqual(files["goods.ts"], ["Grade", "Size", "Id", "Good"])
        self.assertEqual(files["basket.ts"], ["Keeper", "Basket"])

    def test_types(self):
        found = self.types("core")
        self.assertEqual((found["Grade"].kind, found["Grade"].fields), ("enum", [("low", ""), ("high", "")]))
        self.assertEqual(found["Size"].fields, [("Small", ""), ("Big", ""), ("Huge", "")])
        self.assertNotIn("Id", found)
        self.assertEqual(found["Good"].fields, [("id", "Id"), ("grade", "Grade?"), ("tags", "string[]?")])
        self.assertEqual((found["Good"].functions, found["Good"].holds), (["price"], {"Grade": ""}))
        basket = found["Basket"]
        self.assertEqual((basket.about, basket.kind), ("What a customer picked.", "class"))
        self.assertEqual(basket.implements, ["Keeper"])
        self.assertEqual(dict(basket.fields)["goods"], "string to Good")
        self.assertEqual(dict(basket.fields)["kind"], "S")
        self.assertIn("other", dict(basket.fields))
        self.assertEqual(basket.functions, ["keep", "clear", "total"])
        self.assertEqual(basket.holds, {"Good": "many", "Holder": "", "Size": ""})
        props = self.types("web")["AppProps"]
        self.assertEqual(props.fields, [("goods", "Good[]"), ("onPick", "function?")])
        self.assertEqual((props.extends, props.outside), (["Base"], ["holds Good (core)"]))


class JavaScript(Reader):
    files = {
        "package.json": '{"name": "tool", "description": "A small tool.", "main": "index.js"}',
        "index.js": "#!/usr/bin/env node\n/* eslint-disable */\n// Starts the tool.\nconst { read } = require('./lib/read')\nconst path = require('path')\n"
                    "const chalk = require('chalk')\nmodule.exports = { run, read }\nfunction run() { return read(path) }\n",
        "lib/read.js": "class File {\n  constructor(name) {\n    this.name = name\n    this.next = new File(name)\n    this.log = new Log()\n  }\n  open() {}\n}\n"
                       "class Log {}\nexports.read = name => new File(name)\nexports.File = File\n",
        "lib/view.jsx": "import { read } from './read.js'\nexport function View() { return <a href='x'>It's {read('a')} and a / b</a> }\nexport const Row = () => <b/>\n",
        "dist/bundle.js": "nothing()",
        "vendor/jquery.js": "x()",
        "lib/big.min.js": "x()",
    }

    def test_it(self):
        found = self.scan()
        self.assertEqual(list(found), ["tool"])
        tool = found["tool"]
        self.assertEqual((tool.about, tool.language), ("Starts the tool.", "JavaScript"))
        files = {f.name: f for f in tool.files}
        self.assertEqual(files["index.js"].about, "Starts the tool.")
        self.assertEqual(sorted(files), ["index.js", "lib/read.js", "lib/view.jsx"])
        self.assertEqual(files["index.js"].uses, ["lib/read.js"])
        self.assertEqual(files["index.js"].items, ["run", "read"])
        self.assertEqual(files["lib/read.js"].items, ["read", "File"])
        self.assertEqual((files["lib/view.jsx"].items, files["lib/view.jsx"].uses), (["View", "Row"], ["lib/read.js"]))
        self.assertIn("chalk", tool.libraries)
        file = {t.name: t for t in tool.types}["File"]
        self.assertEqual((file.fields, file.functions, file.holds), ([("name", ""), ("next", "File"), ("log", "Log")], ["open"], {"Log": ""}))


class Go(Reader):
    files = {
        "go.mod": "module github.com/acme/shop/v2\n\ngo 1.22\n",
        "cmd/shop/main.go": "// Command shop starts the server.\npackage main\n\nimport (\n\t\"fmt\"\n\n\tst \"github.com/acme/shop/v2/internal/store\"\n"
                            "\t\"github.com/go-chi/chi/v5\"\n)\n\nfunc main() { fmt.Println(st.New(), chi.NewRouter()) }\n",
        "internal/store/doc.go": "// Package store keeps orders.\n//\n// More.\npackage store\n",
        "internal/store/store.go": "package store\n\nimport \"github.com/acme/shop/v2/internal/goods\"\n\n// Keeper keeps orders.\ntype Keeper interface {\n"
                                   "\tKeep(o Order) error\n\tCount() int\n}\n\n// Store is the\n// main store.\ntype Store struct {\n\torders map[string]*Order `json:\"x\"`\n"
                                   "\tfirst, last *Order // both ends\n\tbase\n\tinner struct {\n\t\tdeep int\n\t}\n\tonSave func(Order) error\n}\n\n"
                                   "func New() *Store { return &Store{} }\n\nfunc (s *Store) Keep(o Order) error { s.hide(); return nil }\nfunc (Store) Count() int { return 1 }\n"
                                   "func (s *Store) hide() {}\n\ntype base struct{}\n\nvar _ = goods.Good{}\n",
        "internal/store/order.go": "package store\n\nimport \"github.com/acme/shop/v2/internal/goods\"\n\ntype (\n\tOrder struct {\n\t\tGoods []goods.Good\n\t\tState State\n\t}\n"
                                   "\tState int\n)\n\nconst (\n\tOpen State = iota\n\tClosed\n)\n",
        "internal/store/view.go": "package store\n\ntype View struct {\n\tOrder string\n}\n\nfunc (v View) Keeper() { x := map[string]int{State: 1}; _ = v.Store }\n",
        "internal/store/store_test.go": "package store\n\nfunc TestKeep() { New() }\n",
        "internal/goods/goods.go": "// Copyright 2026 Acme. All rights reserved.\n\n// Package goods has prices.\npackage goods\n\ntype Good struct{ Name string }\n"
                                   "type List[T any] struct {\n\titems []T\n}\n",
        **{f"internal/goods/g{n}.go": "package goods\n" for n in range(6)},
    }

    def test_components(self):
        found = self.scan()
        self.assertEqual(sorted(found), ["goods", "shop", "store"])
        self.assertEqual([found[n].about for n in ("store", "goods", "shop")], ["Keeps orders.", "Has prices.", "Starts the server."])
        self.assertEqual((found["shop"].uses, found["store"].uses), (["store"], ["goods"]))
        self.assertEqual(found["shop"].libraries, ["github.com/go-chi/chi"])
        self.assertEqual([t.name for t in found["store"].tests], ["internal/store/store_test.go"])
        self.assertEqual(self.uses("store")["store.go"], ["order.go"])
        self.assertEqual(self.uses("store")["view.go"], [])  # names of fields and methods are no links

    def test_build_tags_define_a_name_twice(self):
        self.write({f"internal/store/os_{name}.go": f"//go:build {name}\n\npackage store\n\nfunc Open() {{}}\n" for name in ("linux", "windows")})
        files = {f.name: f for f in self.scan()["store"].files}
        self.assertEqual((files["os_linux.go"].items, files["os_windows.go"].items), (["Open"], ["Open"]))
        self.assertEqual(files["os_windows.go"].uses, [])

    def test_two_folders_with_one_name(self):
        self.write({f"pkg/{name}/f{n}.go": "package x\n" for name in ("store", "log") for n in range(9)})
        self.assertEqual(sorted(self.scan()), ["goods", "internal/store", "log", "pkg/store", "shop"])

    def test_types(self):
        found = self.types("store")
        self.assertEqual(sorted(found), ["Keeper", "Order", "State", "Store", "View", "base"])
        store = found["Store"]
        self.assertEqual(store.fields, [("orders", "string to Order"), ("first", "Order"), ("last", "Order"), ("base", "embedded"),
                                        ("inner", "object"), ("onSave", "function")])
        self.assertEqual((store.functions, store.holds), (["Keep", "Count"], {"Order": "many", "base": ""}))
        self.assertEqual((store.implements, store.about), (["Keeper"], "Store is the main store."))
        self.assertEqual((found["State"].kind, found["State"].fields), ("enum", [("Open", ""), ("Closed", "")]))
        self.assertEqual(found["Order"].outside, ["holds Good (goods)"])
        self.assertEqual((found["Keeper"].functions, found["base"].public), (["Keep", "Count"], False))
        self.assertEqual(self.types("goods")["List"].fields, [("items", "T[]")])


class Cpp(Reader):
    files = {
        "CMakeLists.txt": 'cmake_minimum_required(VERSION 3.20)\nproject(shop VERSION 1.0 DESCRIPTION "A shop." LANGUAGES CXX)\n',
        "include/shop/good.hpp": "#pragma once\n// Goods and grades.\n#include <string>\n#include <fmt/core.h>\n\nnamespace shop {\n\n"
                                 "enum class Grade : int { Low = 1 << 2, High };\n\n/// One thing to sell.\nstruct Good {\n    std::string name;\n    Grade grade{Grade::Low};\n"
                                 "    int sizes[4] = {1, 2};\n    bool operator==(const Good& other) const;\n};\n\n}  // namespace shop\n",
        "include/shop/store.hpp": "#ifndef SHOP_STORE_HPP\n#define SHOP_STORE_HPP\n/**\n * @file store.hpp\n * @brief Keeps the goods.\n */\n#include \"shop/good.hpp\"\n#include <map>\n#include <memory>\n"
                                  "#define SHOP_LIMIT 10\n\nnamespace shop::detail { class Hidden; }\nnamespace shop {\nclass Good;\n\nclass Keeper {\npublic:\n    virtual ~Keeper() = default;\n"
                                  "    virtual void keep(const Good& good) = 0;\n};\n\ntemplate <typename T, typename U = std::map<int, T>>\nclass SHOP_API Store final : public Keeper, private Base<T> {\n"
                                  "    int secret_ = 1;\n    void hide();\npublic:\n    explicit Store(int n) : secret_(n) {}\n    void keep(const Good& good) override { if (good.name.empty()) { return; } }\n"
                                  "    [[nodiscard]] int count() const noexcept { return 1; }\nprivate:\n    std::map<std::string, std::unique_ptr<Good>> goods_;\n    const Grade *first = nullptr, *last;\n"
                                  "    static int shared;\n    struct Later;\n    Good* spare_ GUARDED_BY(lock_);\n    virtual void run(void (*done)(int), int n) EXCLUSIVE(lock_);\n};\n\nint open_store(const char* name);\ninline int twice(int x) { return x * 2; }\n}\n#endif\n",
        "src/store.cpp": "#include \"shop/store.hpp\"\nnamespace shop {\nstatic int helper() { return 1; }\nint open_store(const char* name) { auto s = R\"(}{)\"; return 1'000; }\n"
                         "void Store::hide() {}\n}\n",
        "src/main.cpp": "// Starts the shop.\n#include \"shop/store.hpp\"\nint main() { return 0; }\n",
        "build/gen.cpp": "int nothing();\n",
        "tests/store_test.cpp": "// Stores keep.\n#include \"shop/store.hpp\"\n",
    }

    def test_components(self):
        found = self.scan()
        self.assertEqual(list(found), ["shop"])
        shop = found["shop"]
        self.assertEqual((shop.about, shop.language, shop.path), ("A shop.", "C++", "."))
        self.assertEqual(shop.libraries, ["fmt"])
        self.assertEqual(self.uses("shop")["src/store.cpp"], ["include/shop/store.hpp"])
        self.assertEqual(self.uses("shop")["include/shop/store.hpp"], ["include/shop/good.hpp"])
        self.assertEqual(self.about("shop"), {"include/shop/good.hpp": "Goods and grades.", "include/shop/store.hpp": "Keeps the goods.",
                                              "src/main.cpp": "Starts the shop.", "src/store.cpp": ""})
        files = {f.name: f.items for f in shop.files}
        self.assertEqual(files["include/shop/store.hpp"], ["Keeper", "Store", "open_store", "twice", "SHOP_LIMIT"])
        self.assertEqual(files["src/store.cpp"], [])  # the header lists open_store
        self.assertEqual([t.name for t in shop.tests], ["tests/store_test.cpp"])

    def test_types(self):
        found = self.types("shop")
        self.assertEqual(sorted(found), ["Good", "Grade", "Keeper", "Store"])
        self.assertEqual((found["Grade"].kind, found["Grade"].fields), ("enum", [("Low", ""), ("High", "")]))
        self.assertEqual((found["Good"].about, found["Good"].holds), ("One thing to sell.", {"Grade": ""}))
        self.assertEqual(found["Good"].fields, [("name", "string"), ("grade", "Grade"), ("sizes", "int[]")])
        self.assertEqual((found["Keeper"].kind, found["Keeper"].functions), ("interface", ["keep"]))
        store = found["Store"]
        self.assertEqual((store.extends, store.functions), (["Keeper"], ["keep", "count"]))
        self.assertEqual(store.fields, [("secret_", "int"), ("goods_", "string to Good"), ("first", "Grade"), ("last", "Grade"), ("spare_", "Good")])
        self.assertEqual(store.holds, {"Good": "many", "Grade": ""})


class C(Reader):
    files = {
        "Makefile": "all:\n",
        "src/list.h": "#ifndef LIST_H\n#define LIST_H\n/* A linked list. */\n#ifdef __cplusplus\nextern \"C\" {\n#endif\n\ntypedef struct node {\n    struct node *next;\n    void *data;\n} node_t;\n\n"
                      "typedef struct {\n    node_t *head;\n    struct node *spare;\n    unsigned int count : 4;\n    int (API_CALL *compare)(const void *, const void *);\n} list_t;\n\ntypedef enum { LIST_OK, LIST_FULL } list_status;\n\n"
                      "API_PUBLIC(list_t *) list_new(void);\nvoid list_free(list_t *list);\n\n#ifdef __cplusplus\n}\n#endif\n#endif\n",
        "src/list.c": "#include \"list.h\"\n#include <stdlib.h>\n\nstatic void tidy(void) {}\n\nlist_t *list_new(void)\n{\n    return calloc(1, sizeof(list_t));\n}\n",
    }

    def test_it(self):
        found = self.scan("My Lists")
        self.assertEqual(list(found), ["my-lists"])
        lists = found["my-lists"]
        self.assertEqual((lists.language, lists.path), ("C", "src"))
        files = {f.name: f for f in lists.files}
        self.assertEqual((files["list.h"].about, files["list.c"].uses, files["list.c"].items), ("A linked list.", ["list.h"], []))
        self.assertEqual(files["list.h"].items, ["node", "list_t", "list_status", "list_new", "list_free"])
        types = {t.name: t for t in lists.types}
        self.assertEqual(types["list_t"].fields, [("head", "node_t"), ("spare", "node"), ("count", "int"), ("compare", "function")])
        self.assertEqual(types["list_t"].holds, {"node": ""})
        self.assertEqual(types["list_status"].fields, [("LIST_OK", ""), ("LIST_FULL", "")])


class Java(Reader):
    files = {
        "pom.xml": "<project><parent><artifactId>boot</artifactId></parent><artifactId>shop</artifactId><description>A shop.</description></project>",
        "src/main/java/com/acme/shop/App.java": "package com.acme.shop;\n\nimport com.acme.shop.store.*;\nimport org.springframework.boot.SpringApplication;\n\n/** Starts the shop. */\n"
                                                "@SpringBootApplication(scan = {\"a\", \"b\"})\npublic class App {\n    private final Store store = new Store();\n    public static void main(String[] args) { new Store(); }\n}\n",
        "src/main/java/com/acme/shop/store/Store.java": "/*\n * Copyright 2026 Acme\n */\npackage com.acme.shop.store;\n\nimport com.acme.shop.goods.Good;\nimport java.util.*;\n\n/**\n * Keeps goods.\n * @author someone\n */\n"
                                                        "public class Store extends Base<Good> implements Keeper<Good>, Comparable<Store> {\n    public static final int LIMIT = 3;\n    @Inject @Named(\"x\") private Map<String, List<Good>> goods = new HashMap<>();\n"
                                                        "    private Optional<Good> best, worst;\n    public Optional<Good> getBest() { return best; }\n    protected int[] sizes = {1, 2};\n\n    public Store() { this.best = null; }\n\n    @Override\n    public void keep(Good good) { if (good == null) { return; } }\n"
                                                        "    void hidden() {}\n    private static class Inner { int x; }\n    public <T> T find(T wanted) { return wanted; }\n}\n",
        "src/main/java/com/acme/shop/store/Keeper.java": "package com.acme.shop.store;\n\npublic interface Keeper<T extends Comparable<T>> {\n    int MAX = 3;\n    void keep(T thing);\n    default int count() { return 1; }\n}\n",
        "src/main/java/com/acme/shop/store/Base.java": "package com.acme.shop.store;\nabstract class Base<T> { }\n",
        "src/main/java/com/acme/shop/goods/Good.java": "package com.acme.shop.goods;\n\npublic record Good(@NotNull String name, Grade grade, List<Good> parts) {\n    public int price() { return 1; }\n}\n",
        "src/main/java/com/acme/shop/goods/Grade.java": "package com.acme.shop.goods;\n\npublic enum Grade implements Supplier<String> {\n    LOW(1 << 2, \"a;b\") { int x() { return 1; } },\n    @Deprecated HIGH(2);\n\n    private final int worth;\n    Grade(int worth) { this.worth = worth; }\n    public int worth() { return worth; }\n}\n",
        **{f"src/main/java/com/acme/shop/goods/G{n}.java": f"package com.acme.shop.goods;\nclass G{n} {{}}\n" for n in range(5)},
        "src/test/java/com/acme/shop/store/StoreTest.java": "package com.acme.shop.store;\n\n/** Stores keep. */\nclass StoreTest { Store store; }\n",
    }

    def test_components(self):
        found = self.scan()
        self.assertEqual(sorted(found), ["goods", "shop", "store"])
        self.assertEqual((found["shop"].about, found["shop"].uses), ("A shop.", ["store"]))
        self.assertEqual(found["shop"].libraries, ["org.springframework.boot"])
        self.assertEqual(found["store"].uses, ["goods"])
        self.assertEqual([t.name for t in found["store"].tests], ["src/test/java/com/acme/shop/store/StoreTest.java"])
        self.assertEqual(self.about("store")["Store.java"], "Keeps goods.")
        self.assertEqual(self.uses("store")["Store.java"], ["Base.java", "Keeper.java"])

    def test_types(self):
        store = self.types("store")["Store"]
        self.assertEqual((store.extends, store.implements), (["Base"], ["Keeper"]))
        self.assertEqual(store.fields, [("goods", "String to Good[]"), ("best", "Good?"), ("worst", "Good?"), ("sizes", "int[]")])
        self.assertEqual((store.functions, store.outside), (["keep", "find"], ["holds Good (goods)"]))
        keeper = self.types("store")["Keeper"]
        self.assertEqual((keeper.functions, keeper.fields), (["keep", "count"], []))
        goods = self.types("goods")
        self.assertEqual((goods["Good"].kind, goods["Good"].fields), ("record", [("name", "String"), ("grade", "Grade"), ("parts", "Good[]")]))
        self.assertEqual((goods["Good"].holds, goods["Good"].functions), ({"Grade": ""}, ["price"]))
        self.assertEqual((goods["Grade"].fields, goods["Grade"].functions), ([("LOW", ""), ("HIGH", ""), ("worth", "int")], ["worth"]))


class Sql(Reader):
    files = {
        "db/migrations/1_first.sql": "-- People and what they buy.\n-- +goose Up\nCREATE TYPE order_state AS ENUM ('open', 'it''s done');\n"
                                     "-- Everyone with an account.\nCREATE TABLE IF NOT EXISTS public.\"customers\" (\n    id BIGSERIAL PRIMARY KEY,\n    email varchar(200) NOT NULL UNIQUE,\n"
                                     "    tags text[],\n    born timestamp with time zone DEFAULT now() CHECK (born > '1900-01-01' AND id < 5),\n    old int\n);\n-- +goose Down\nDROP TABLE customers;\n",
        "db/migrations/2_orders.sql": "create table orders (\n  id uuid not null default gen_random_uuid(),\n  customer_id bigint not null references customers (id) on delete cascade,\n"
                                      "  state order_state NOT NULL,\n  total numeric(10, 2),\n  primary key (id)\n);\nCREATE TABLE lines (order_id uuid, good text, CONSTRAINT fk FOREIGN KEY (order_id) REFERENCES orders(id));\n"
                                      "CREATE INDEX on lines (good);\nCREATE TABLE junk (id int);\n",
        "db/migrations/10_change.sql": "ALTER TABLE customers ADD COLUMN name text NOT NULL, DROP COLUMN old;\nALTER TABLE ONLY lines ADD CONSTRAINT x FOREIGN KEY (good) REFERENCES goods;\n"
                                       "ALTER TABLE orders RENAME COLUMN total TO amount;\nALTER TABLE orders ALTER COLUMN amount SET NOT NULL;\nDROP TABLE junk;\nCREATE TABLE goods (id text PRIMARY KEY);\n"
                                       "CREATE VIEW big_orders AS SELECT * FROM orders o JOIN customers c ON true;\nCOMMENT ON TABLE orders IS 'What was bought; and when.';\n"
                                       "CREATE FUNCTION touch() RETURNS trigger AS $$ BEGIN DELETE FROM lines; END; $$ LANGUAGE plpgsql;\n",
        "db/migrations/10_change.down.sql": "DROP TABLE goods;\n",
        "db/queries/orders.sql": "-- name: GetOrder :one\nSELECT * FROM orders WHERE id = $1;\n",
        "app.py": '"""Asks the database."""\nQUERY = "SELECT * FROM orders"\n',
        "other.py": '"""Takes things from orders."""\n',
        "more.py": "", "evenmore.py": "",
    }

    def test_database(self):
        found = self.scan()
        self.assertEqual(sorted(found), ["database", "shop"])
        database = found["database"]
        self.assertEqual((database.about, database.language), ("The PostgreSQL database: 4 tables and 1 view.", "PostgreSQL"))
        self.assertEqual((database.path, found["shop"].uses, database.used_by), ("db", ["database"], ["shop"]))
        files = {f.name: f for f in database.files}
        self.assertEqual([f.name for f in database.files], ["migrations/1_first.sql", "migrations/2_orders.sql", "migrations/10_change.sql", "queries/orders.sql"])
        self.assertEqual(files["migrations/1_first.sql"].about, "People and what they buy.")
        self.assertEqual(files["migrations/2_orders.sql"].uses, ["migrations/10_change.sql", "migrations/1_first.sql"])
        self.assertEqual(files["queries/orders.sql"].items, ["GetOrder"])
        self.assertIn("touch", files["migrations/10_change.sql"].items)

    def test_tables(self):
        found = self.types("database")
        self.assertEqual(sorted(found), ["big_orders", "customers", "goods", "lines", "order_state", "orders"])
        self.assertEqual(found["customers"].about, "Everyone with an account.")
        self.assertEqual(found["customers"].fields, [("id", "bigserial key"), ("email", "varchar"), ("tags", "text[]?"), ("born", "timestamptz?"), ("name", "text")])
        self.assertEqual(found["orders"].fields, [("id", "uuid key"), ("customer_id", "bigint"), ("state", "order_state"), ("amount", "numeric")])
        self.assertEqual(found["orders"].holds, {"customers": "", "order_state": ""})
        self.assertEqual(found["orders"].about, "What was bought; and when.")
        self.assertEqual(found["lines"].holds, {"orders": "", "goods": ""})
        self.assertEqual((found["big_orders"].kind, found["big_orders"].holds), ("view", {"orders": "", "customers": ""}))
        self.assertEqual(found["order_state"].fields, [("open", ""), ("it''s done", "")])

    def test_page(self):
        page = codemap._page(self.scan()["database"])
        for line in ("## Main tables", "orders --> customers : refers to", "orders --> order_state : uses", "big_orders --> orders : reads",
                     "id: uuid key", "<<view>>", "class customers {"):
            self.assertIn(line, page)


class LooseTables(Reader):
    files = {"schema.sql": "-- note\nCREATE TABLE note (id int);\nCREATE TABLE style (id int, note int REFERENCES note(id));\nCREATE TABLE alone (id int);\n"}

    def test_tables_without_links_and_reserved_words(self):
        database = self.scan()["database"]
        self.assertEqual((database.files[0].about, database.path), ("", "."))
        page = codemap._page(database)
        for line in ("class alone {", "class note_ {", "style_ --> note_ : refers to", "All tables"):
            self.assertIn(line, page)


class MySql(Reader):
    files = {"db/mysql/1_first.sql": "CREATE TABLE a (id int PRIMARY KEY);\nCREATE TABLE b (a_id int REFERENCES a (id));\n"}

    def test_mysql_makes_the_index_of_a_foreign_key_itself(self):
        self.assertEqual(self.scan()["database"].doubts, [])
        (self.root / "db/mysql/1_first.sql").rename(self.root / "db/1_first.sql")
        self.assertIn("has no index", " ".join(self.scan()["database"].doubts))


class SqliteInCode(Reader):
    files = {
        "pyproject.toml": '[project]\nname = "notes"\n',
        "notes/db.py": 'import sqlite3\nSCHEMA = """\nCREATE TABLE IF NOT EXISTS notes (\n  id INTEGER PRIMARY KEY AUTOINCREMENT,\n  body TEXT NOT NULL, -- the text\n  folder REFERENCES folders(id)\n);\n'
                       'CREATE VIRTUAL TABLE search USING fts5(body, content=notes);\n"""\nMORE = "CREATE TABLE folders (" \\\n    "id INTEGER PRIMARY KEY, " \\\n    "name TEXT)"\n',
        "tests/test_db.py": 'X = "CREATE TABLE only_here (id)"\n',
    }

    def test_it(self):
        found = self.scan()
        self.assertEqual(sorted(found), ["database", "notes"])
        self.assertEqual(found["database"].about, "The SQLite database: 3 tables.")
        self.assertEqual(found["notes"].uses, ["database"])
        types = {t.name: t for t in found["database"].types}
        self.assertEqual(types["notes"].fields, [("id", "integer key"), ("body", "text"), ("folder", "")])
        self.assertEqual(types["notes"].holds, {"folders": ""})
        self.assertEqual(types["folders"].fields, [("id", "integer key"), ("name", "text?")])
        self.assertEqual(types["search"].fields, [("body", "")])


class Mixed(Reader):
    files = {
        "web/package.json": '{"name": "web"}',
        "web/src/index.ts": "export class Page {}\n",
        "server/go.mod": "module example.com/server\n",
        "server/main.go": "package main\n\nconst q = `INSERT INTO visits (id) VALUES (1)`\n\nfunc main() {}\n",
        "server/schema.sql": "CREATE TABLE visits (id INTEGER PRIMARY KEY) STRICT;\n",
        "engine/Cargo.toml": '[package]\nname = "engine"\n',
        "engine/src/lib.rs": "//! Fast parts.\npub struct Engine;\n",
        "jobs/pyproject.toml": '[project]\nname = "web"\n',
        "jobs/run.py": '"""Runs at night."""\n',
        "release.py": "",
    }

    def test_one_map(self):
        found = self.scan()
        self.assertEqual(sorted(found), ["database", "engine", "server", "web", "web-js"])
        self.assertEqual({c.language for c in found.values()}, {"SQLite", "Rust", "Go", "TypeScript", "Python"})
        self.assertEqual(found["server"].uses, ["database"])
        self.assertEqual((found["engine"].path, found["engine"].source), ("engine", "engine/src"))

    def test_helper_scripts_are_left_out(self):
        self.assertNotIn("release.py", {f"{c.source}/{f.name}".strip("/") for c in self.scan().values() for f in c.files})


class Masking(unittest.TestCase):
    def test_offsets_stay(self):
        for style, text in (("js", "a('x{') // {\n/* ( */ `a${b + `}`}c` /[/]{/ x"), ("go", "`a\n{` '{' // x"), ("c", 'R"x({)x" 1\'000 \'{\''),
                            ("java", '"""\n{ " {\n""" "{"'), ("sql", "'it''s {' -- {\n$f$ { $f$")):
            masked = base.mask(text, style)
            self.assertEqual(len(masked), len(text), style)
            self.assertNotIn("{", masked, style)
            self.assertEqual(masked.count("\n"), text.count("\n"), style)

    def test_division_is_no_regular_expression(self):
        self.assertEqual(base.mask("x = a / b; y = '(' / c", "js"), "x = a / b; y = ' ' / c")

    def test_comments_that_describe_nothing(self):
        self.assertEqual(base.prose("/* Copyright 2026 A.\n * Licensed under MIT.\n */"), "")
        self.assertEqual(base.prose("// eslint-disable-next-line\n// Draws the map."), "Draws the map.")
        self.assertEqual(base.prose("// ---------\n// Draws.\n// ---------"), "Draws.")

    def test_the_shared_folder_ends_at_the_first_difference(self):
        self.assertEqual(base.common(["a/x/1.py", "b/x/2.py"]), "")
        self.assertEqual(base.common(["a/x/1.py", "a/y/2.py"]), "a")


class Pages(Reader):
    files = TypeScript.files

    def test_page_names_and_signs(self):
        for name in ("api/routes", "api"):
            self.assertRegex(codemap._file(name), r"^[\w.-]+\.md$")
        page = codemap._page(self.scan()["core"])
        self.assertIn("- **Language:** TypeScript", page)
        self.assertIn("In `packages/core/src`.", page)
        self.assertIn("Basket ..|> Keeper : implements", page)
        diagram = page.split("```mermaid")[1].split("```")[0]
        for line in diagram.splitlines():
            if line.startswith("        ") and not line.strip().startswith("<<"):
                self.assertNotRegex(line.replace("()", ""), r"[{}<>~()]")


class OddInput(Reader):
    """Broken or strange files may be read badly, but they must not stop a gate."""
    odd = {"a.cpp": "class " + "[[]]" * 60 + " a b c {};\n", "b.go": "package b\n" + "type A struct {\n" * 3000, "c.ts": "export" + " " * 20000 + "\n" + "type A = a: b;\n" * 3000,
             "d.ts": "x = " + "`${" * 3000, "e.py": "'CREATE TABLE a ('\n" * 3000, "F.java": "\n" * 20000 + "class F<", "g.sql": "CREATE TABLE a (id int);\n" + "CREATE TABLE b (" * 3000}

    def test_it_ends(self):
        code = "import pathlib, sys; sys.path.insert(0, sys.argv[1]); import codemap; print(*[c.language for c in codemap.scan(pathlib.Path(sys.argv[2]))])"
        tool = Path(codemap.__file__).parent
        for name, text in self.odd.items():  # each is a project of its own, or it would be left out as a helper script
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                Path(folder, name).write_text(text, encoding="utf-8")
                done = subprocess.run([sys.executable, "-B", "-c", code, str(tool), folder], capture_output=True, text=True, timeout=15)
                self.assertTrue(done.stdout.strip(), done.stderr[-300:])


class Undescribed(Reader):
    files = {"pyproject.toml": "", **{f"{part}/f{n}.py": f"def run{n}(): ...\n" for part in ("one", "two") for n in range(20)}}

    def test_only_nearby_and_never_endless(self):
        info = self.root / "overlord" / "tooling" / "info.md"
        self.write({"overlord/tooling/info.md": "", "overlord/tooling/graph.md": "# Graph\n", "overlord/docs/x": ""})
        first = codemap.update(info)["undescribed"]
        self.assertEqual((len(first), first[-1]), (codemap.UNDESCRIBED + 1, "and 28 more"))
        self.write({"two/f0.py": "def other(): ...\n", **{f"two/f{n}.py": '"""Runs."""\ndef run(): ...\n' for n in range(1, 20)}})
        self.assertEqual(codemap.update(info, nearby=True)["undescribed"], ["two/f0.py"])


if __name__ == "__main__":
    unittest.main()
