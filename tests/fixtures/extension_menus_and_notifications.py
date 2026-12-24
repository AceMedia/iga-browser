"""Extension context menus and notifications, run in a process of their own because they need Qt widgets."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

TAB = {"id": 7, "url": "https://example.com/page", "title": "Example"}


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class ExtensionContextMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from iga_browser.extension_context_menus import ExtensionContextMenus

        self.events = []
        self.enabled = {"ext-a", "ext-b"}
        self.menus = ExtensionContextMenus(lambda *event: self.events.append(event), lambda ext: ext in self.enabled)

    def shown(self, tab=TAB):
        """The extension part of a page's context menu as nested (text, children or None) pairs."""
        from PyQt6.QtWidgets import QMenu

        self.menu = QMenu()
        self.menus.append(self.menu, tab)

        def walk(menu):
            return [("---", None) if action.isSeparator() else
                    (action.text(), walk(action.menu()) if action.menu() else None)
                    for action in menu.actions() if action.isVisible()]
        return walk(self.menu)

    def test_items_appear_under_the_extension_and_report_clicks_without_the_address(self):
        self.menus.run("contextMenus.create", [{"id": "save", "title": "Save page"}], "ext-a", "Saver")
        self.menus.run("contextMenus.create", [{"id": "more", "title": "More"}], "ext-a", "Saver")
        self.menus.run("contextMenus.create", [{"id": "deep", "title": "Deep", "parentId": "more"}], "ext-a", "Saver")
        self.menus.run("contextMenus.create", [{"id": "line", "type": "separator"}], "ext-a", "Saver")
        self.assertEqual(self.shown(), [("Saver", [("Save page", None), ("More", [("Deep", None)]), ("---", None)])])

        self.menu.actions()[0].menu().actions()[0].trigger()
        self.assertEqual(self.events, [("ext-a", "contextMenus.onClicked",
                                        {"menuItemId": "save", "pageUrl": TAB["url"]}, {"id": 7, "title": "Example"})])

    def test_items_follow_patterns_contexts_visibility_and_the_extension_being_enabled(self):
        self.menus.run("contextMenus.create", [{"id": 1, "title": "Everywhere"}], "ext-a", "A")
        self.menus.run("contextMenus.create", [
            {"id": 2, "title": "Other site", "documentUrlPatterns": ["https://other.example/*"]}], "ext-a", "A")
        self.menus.run("contextMenus.create", [{"id": 3, "title": "Links only", "contexts": ["link"]}], "ext-a", "A")
        self.menus.run("contextMenus.create", [{"id": 4, "title": "Hidden", "visible": False}], "ext-a", "A")
        self.menus.run("contextMenus.create", [{"id": 1, "title": "From B", "contexts": ["all"]}], "ext-b", "B")
        self.assertEqual(self.shown(), [("A", [("Everywhere", None)]), ("B", [("From B", None)])])
        self.assertEqual(self.shown(dict(TAB, url="https://other.example/x"))[0],
                         ("A", [("Everywhere", None), ("Other site", None)]))
        # IGA's own pages and local files get no extension items.
        for address in ("iga://settings", "file:///C:/notes.txt", "about:blank", ""):
            self.assertEqual(self.shown(dict(TAB, url=address)), [], address)

        self.enabled.discard("ext-a")
        self.assertEqual(self.shown(), [("B", [("From B", None)])])

    def test_update_remove_and_remove_all(self):
        self.menus.run("contextMenus.create", [{"id": "one", "title": "One"}], "ext-a", "A")
        self.menus.run("contextMenus.create", [{"id": "two", "title": "Two"}], "ext-a", "A")
        self.menus.run("contextMenus.update", ["one", {"title": "Renamed", "enabled": False}], "ext-a", "A")
        self.assertEqual(self.shown(), [("A", [("Renamed", None), ("Two", None)])])
        self.assertFalse(self.menu.actions()[0].menu().actions()[0].isEnabled())
        self.menus.run("contextMenus.remove", ["one"], "ext-a", "A")
        self.assertEqual(self.shown(), [("A", [("Two", None)])])
        # One extension cannot touch another's items.
        with self.assertRaises(ValueError):
            self.menus.run("contextMenus.remove", ["two"], "ext-b", "B")
        self.menus.run("contextMenus.removeAll", [], "ext-b", "B")
        self.assertEqual(self.shown(), [("A", [("Two", None)])])
        self.menus.run("contextMenus.removeAll", [], "ext-a", "A")
        self.assertEqual(self.shown(), [])

    def test_malformed_items_are_refused_when_made_not_when_the_menu_opens(self):
        self.menus.run("contextMenus.create", [{"id": "ok", "title": "Fine"}], "ext-a", "A")
        bad = ({"id": "x", "title": 5}, {"id": "x", "enabled": "yes"}, {"id": "x", "visible": 1},
               {"id": "x", "documentUrlPatterns": [1]}, {"id": "x", "documentUrlPatterns": "https://*/*"},
               {"id": "x", "contexts": "page"}, {"id": "x", "parentId": ["ok"]}, {"id": ["x"]}, {"id": True},
               {"title": "No ID"}, {"id": "ok", "title": "Same ID"}, "text", None)
        for options in bad:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.menus.run("contextMenus.create", [options], "ext-a", "A")
        for arguments in ([], [{"id": "a"}, {"id": "b"}]):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                self.menus.run("contextMenus.create", arguments, "ext-a", "A")
        for arguments in (["ok", {"enabled": "no"}], ["ok", {"documentUrlPatterns": [None]}], ["ok", {"id": "new"}],
                          ["ok", "text"], ["ok"], [["ok"], {}], ["missing", {}], []):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                self.menus.run("contextMenus.update", arguments, "ext-a", "A")
        with self.assertRaises(ValueError):
            self.menus.run("contextMenus.explode", ["ok"], "ext-a", "A")
        # Nothing a refused request carried reached the menu.
        self.assertEqual(self.shown(), [("A", [("Fine", None)])])

    def test_one_extension_cannot_make_the_menu_too_deep_or_too_large(self):
        from iga_browser.extension_context_menus import DEEPEST, MOST_ITEMS

        self.menus.run("contextMenus.create", [{"id": 0, "title": "Level 0"}], "ext-a", "A")
        for level in range(1, MOST_ITEMS):
            self.menus.run("contextMenus.create",
                           [{"id": level, "title": f"Level {level}", "parentId": level - 1}], "ext-a", "A")
        with self.assertRaises(ValueError):
            self.menus.run("contextMenus.create", [{"id": "one more", "title": "Too many"}], "ext-a", "A")
        # A chain of 200 nested items still builds, cut off at the deepest level IGA shows.
        depth, level = 0, self.shown()
        while level:
            depth, level = depth + 1, level[0][1]
        self.assertEqual(depth, DEEPEST)


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class ExtensionNotificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from PyQt6.QtWidgets import QWidget
        from iga_browser.extension_notifications import ExtensionNotifications

        self.window = QWidget()
        self.events = []
        self.notes = ExtensionNotifications(self.window, lambda *event: self.events.append(event))

    def tearDown(self):
        for dialog, _options in list(self.notes.current.values()):
            dialog.close()
        self.window.deleteLater()
        self.app.processEvents()

    def texts(self, extension, notification):
        from PyQt6.QtWidgets import QLabel, QPushButton

        dialog = self.notes.current[(extension, notification)][0]
        return ([label.text() for label in dialog.findChildren(QLabel)],
                [button.text().replace("&", "") for button in dialog.findChildren(QPushButton)])

    def press(self, extension, notification, text):
        from PyQt6.QtWidgets import QPushButton

        dialog = self.notes.current[(extension, notification)][0]
        next(button for button in dialog.findChildren(QPushButton) if button.text().replace("&", "") == text).click()
        self.app.processEvents()

    def test_a_notification_shows_plain_text_and_reports_presses(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QLabel

        self.assertEqual(self.notes.run("notifications.getPermissionLevel", [], "ext-a", "A"), "granted")
        made = self.notes.run("notifications.create", ["n1", {
            "title": "<b>Done</b>", "message": "x" * 5000,
            "buttons": [{"title": "Retry"}, {"title": "  "}, {"title": "Third is dropped"}, "junk"]}], "ext-a", "Saver")
        self.assertEqual(made, "n1")
        labels, buttons = self.texts("ext-a", "n1")
        self.assertEqual(labels[:2], ["Saver", "<b>Done</b>"])
        self.assertEqual(len(labels[2]), 2000)
        self.assertEqual(sorted(buttons), ["Close", "Open", "Retry"])
        dialog = self.notes.current[("ext-a", "n1")][0]
        self.assertTrue(all(label.textFormat() == Qt.TextFormat.PlainText for label in dialog.findChildren(QLabel)))

        self.press("ext-a", "n1", "Retry")
        self.assertEqual(self.events, [("ext-a", "notifications.onButtonClicked", "n1", 0),
                                       ("ext-a", "notifications.onClosed", "n1", True)])
        self.assertEqual(self.notes.run("notifications.getAll", [], "ext-a", "A"), {})

    def test_ids_update_clear_and_other_extensions(self):
        generated = self.notes.run("notifications.create", [{"title": "No ID given"}], "ext-a", "A")
        self.assertEqual(len(generated), 32)
        self.notes.run("notifications.create", ["mine", {"title": "First", "message": "Body"}], "ext-a", "A")
        self.assertEqual(self.notes.run("notifications.getAll", [], "ext-a", "A"), {generated: True, "mine": True})
        self.assertEqual(self.notes.run("notifications.getAll", [], "ext-b", "B"), {})

        self.assertIs(self.notes.run("notifications.update", ["mine", {"title": "Second"}], "ext-a", "A"), True)
        self.assertEqual(self.texts("ext-a", "mine")[0], ["A", "Second", "Body"])
        self.assertIs(self.notes.run("notifications.update", ["absent", {"title": "x"}], "ext-a", "A"), False)

        # Another extension cannot see, change or clear it.
        self.assertIs(self.notes.run("notifications.update", ["mine", {"title": "Hijack"}], "ext-b", "B"), False)
        self.assertIs(self.notes.run("notifications.clear", ["mine"], "ext-b", "B"), False)
        self.assertEqual(self.texts("ext-a", "mine")[0], ["A", "Second", "Body"])

        self.events.clear()
        self.assertIs(self.notes.run("notifications.clear", ["mine"], "ext-a", "A"), True)
        self.assertIs(self.notes.run("notifications.clear", ["mine"], "ext-a", "A"), False)
        self.app.processEvents()
        self.assertEqual(self.events, [("ext-a", "notifications.onClosed", "mine", False)])

    def test_open_and_close_report_once_each(self):
        self.notes.run("notifications.create", ["a", {"title": "A"}], "ext-a", "A")
        self.press("ext-a", "a", "Open")
        self.notes.run("notifications.create", ["b", {"title": "B"}], "ext-a", "A")
        self.press("ext-a", "b", "Close")
        self.assertEqual(self.events, [("ext-a", "notifications.onClicked", "a"),
                                       ("ext-a", "notifications.onClosed", "a", True),
                                       ("ext-a", "notifications.onClosed", "b", True)])

    def test_only_text_is_shown(self):
        nested = []
        for _ in range(50):
            nested = [nested]
        self.notes.run("notifications.create", ["odd", {"title": nested, "message": {"a": 1}}], "ext-a", "A")
        self.assertEqual(self.texts("ext-a", "odd")[0], ["A", "", ""])

    def test_invalid_requests_are_refused(self):
        for method, arguments in (("notifications.create", []), ("notifications.create", [5, {}]),
                                  ("notifications.create", ["id", "text"]), ("notifications.create", ["id"]),
                                  ("notifications.create", ["id", {}, "extra"]), ("notifications.explode", ["id", {}]),
                                  ("notifications.clear", []), ("notifications.update", [None, {}])):
            with self.subTest(method=method, arguments=arguments), self.assertRaises(ValueError):
                self.notes.run(method, arguments, "ext-a", "A")
        self.assertEqual(self.notes.current, {})
        self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
