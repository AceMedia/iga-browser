import unittest
from types import MethodType, SimpleNamespace

from iga_browser.extension_tabs import ExtensionTabs


class ExtensionTabTests(unittest.TestCase):
    def test_host_permission_only_exposes_the_approved_url(self):
        tabs = [
            {"id": 1, "url": "https://allowed.example/", "title": "Allowed",
             "pendingUrl": "https://other.example/", "active": True},
            {"id": 2, "url": "https://other.example/", "title": "Other", "active": False},
        ]
        bridge = SimpleNamespace(window_id=1, tabs=lambda: tabs)
        bridge.visible_details = MethodType(ExtensionTabs.visible_details, bridge)

        def query(options, readable):
            return ExtensionTabs.dispatch(bridge, "tabs.query", [options], "extension", False, readable)

        readable = {"1": "https://allowed.example/"}
        allowed, hidden = query({}, readable)
        self.assertEqual(allowed["url"], tabs[0]["url"])
        self.assertEqual(allowed["title"], "Allowed")
        self.assertNotIn("pendingUrl", allowed)
        self.assertNotIn("url", hidden)
        self.assertNotIn("title", hidden)
        self.assertEqual(query({"url": "https://other.example/*"}, readable), [])
        tabs[0]["url"] = "https://new.example/"
        self.assertNotIn("url", query({"active": True}, readable)[0])
