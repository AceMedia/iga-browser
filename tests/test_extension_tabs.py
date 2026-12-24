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

    def test_focusing_the_window_returns_the_window_without_tabs(self):
        calls = []
        window = SimpleNamespace(raise_=lambda: calls.append("raise"),
                                 activateWindow=lambda: calls.append("activate"))
        bridge = SimpleNamespace(window_id=1, window=window, tabs=lambda: [{"id": 1, "url": "https://a.example/"}],
                                 window_details=lambda tabs, populate=False: {"id": 1, "listed": tabs})

        def update(*arguments):
            return ExtensionTabs.dispatch(bridge, "windows.update", list(arguments), "extension", False)

        self.assertEqual(update(1, {"focused": True}), {"id": 1, "listed": []})
        self.assertEqual(calls, ["raise", "activate"])
        self.assertEqual(update(1, {}), {"id": 1, "listed": []})
        self.assertEqual(calls, ["raise", "activate"])
        with self.assertRaises(ValueError):
            update(2, {"focused": True})
        with self.assertRaises(ValueError):
            update(1, {"state": "minimized"})
