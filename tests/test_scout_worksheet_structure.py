"""Protocol-free scope, reading order and selector contract for the worksheet."""
from html.parser import HTMLParser
from pathlib import Path
from unittest import TestCase


ROOT = Path(__file__).resolve().parents[1]
VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())


class Tree(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.stack = []
        self.ids = {}
        self.labels = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        node = tag, attrs
        lineage = tuple(self.stack) + (node,)
        if key := attrs.get("id"):
            if key in self.ids:
                raise AssertionError("Duplicate ID: " + key)
            self.ids[key] = len(self.ids), lineage
        if tag == "label" and "for" in attrs:
            self.labels[attrs["for"]] = lineage
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        assert self.stack and self.stack[-1][0] == tag
        self.stack.pop()

    def lineage(self, key):
        return self.ids[key][1]

    def has_ancestor(self, key, ancestor):
        return any(data.get("id") == ancestor for _, data in self.lineage(key)[:-1])

    def index(self, key):
        return self.ids[key][0]


class WorksheetContractTests(TestCase):
    def setUp(self):
        self.tree = Tree((ROOT / "web/index.html").read_text(encoding="utf-8"))

    def test_core_controls_are_in_reading_order_and_have_native_labels(self):
        keys = ("batch-map", "batch-team", "regulation-side", "regulation-round")
        self.assertEqual([self.tree.index(k) for k in keys], sorted(self.tree.index(k) for k in keys))
        for key in keys:
            with self.subTest(key=key):
                self.assertTrue(self.tree.has_ancestor(key, "batch-team-controls"))
                self.assertEqual(self.tree.lineage(key)[-1][0], "select")
                self.assertEqual(self.tree.lineage(key)[:-1], self.tree.labels[key])
                self.assertFalse(self.tree.has_ancestor(key, "regulation-filters"))

    def test_worksheet_scope_precedes_findings_replay_and_local_controls_stay_in_place(self):
        self.assertLess(self.tree.index("scout-heading"), self.tree.index("finding"))
        self.assertLess(self.tree.index("finding"), self.tree.index("viewer"))
        self.assertTrue(self.tree.has_ancestor("viewer", "replay-panel"))
        self.assertTrue(self.tree.has_ancestor("replay-back-evidence", "replay-panel"))
        self.assertTrue(self.tree.has_ancestor("scout-button", "library-settings"))
        self.assertTrue(self.tree.has_ancestor("unavailable-capabilities", "capability-details"))
        self.assertFalse(self.tree.has_ancestor("finding", "library-settings"))
        self.assertTrue(self.tree.has_ancestor("regulation-economy", "regulation-filters"))
        self.assertFalse(self.tree.has_ancestor("loadout-setups", "batch-team-controls"))
        self.assertIn("hidden", self.tree.lineage("regulation-side-control")[-1][1])
        self.assertIn("hidden", self.tree.lineage("regulation-round-control")[-1][1])
