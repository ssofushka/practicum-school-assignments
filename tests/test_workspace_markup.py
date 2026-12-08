"""Check the profile/workspace separation and navigation targets in real HTML."""
import unittest
from html.parser import HTMLParser
from pathlib import Path


class Structure(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.stack = []
        self.parents = {}
        self.links = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        ident = attrs.get("id")
        if ident:
            if ident in self.parents:
                raise AssertionError(f"Duplicate ID: {ident}")
            self.parents[ident] = [item[1] for item in self.stack if item[1]]
            if tag == "a":
                self.links[ident] = attrs.get("href")
        if tag not in self.VOID:
            self.stack.append((tag, ident))

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1][0] != tag:
            raise AssertionError(f"Unexpected closing tag: {tag}")
        self.stack.pop()


class WorkspaceMarkupTests(unittest.TestCase):
    def test_workspace_sections_are_not_nested_in_account(self):
        structure = Structure()
        structure.feed((Path(__file__).resolve().parents[1] / "frontend/index.html").read_text())
        self.assertEqual(structure.stack, [])
        for ident in ("groups-panel", "group-progress-panel", "my-results-panel", "review-panel"):
            self.assertNotIn("account-panel", structure.parents[ident])
        self.assertNotIn("groups-panel", structure.parents["group-progress-panel"])
        self.assertIn("account-signed-in", structure.parents["password-form"])
        self.assertIn("group-progress-panel", structure.parents["report-group-select"])
        self.assertIn("review-panel", structure.parents["review-assignment"])
        for link, target in (("nav-groups", "groups-panel"), ("nav-reports", "group-progress-panel"),
                             ("nav-my-results", "my-results-panel")):
            self.assertEqual(structure.links[link], "#" + target)
            self.assertIn(target, structure.parents)
