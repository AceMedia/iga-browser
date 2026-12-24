import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class BookmarkTests(unittest.TestCase):
    def test_bookmarks_are_stored_renamed_and_removed(self):
        from iga_browser import browser

        with TemporaryDirectory() as folder:
            self.assertEqual(browser.load_bookmarks(folder), [])
            self.assertTrue(browser.add_bookmark(folder, "  First   page ", "https://example.com/a"))
            self.assertTrue(browser.add_bookmark(folder, "", "https://example.com/b"))
            for address in ("file:///C:/secret.txt", "javascript:alert(1)", "about:blank", ""):
                with self.subTest(address=address):
                    self.assertFalse(browser.add_bookmark(folder, "Not a web page", address))
            self.assertEqual(browser.load_bookmarks(folder), [
                {"title": "First page", "url": "https://example.com/a"},
                {"title": "https://example.com/b", "url": "https://example.com/b"}])

            # Adding the same address again renames it and keeps its place.
            self.assertTrue(browser.add_bookmark(folder, "Again", "https://example.com/a"))
            self.assertEqual([mark["title"] for mark in browser.load_bookmarks(folder)],
                             ["Again", "https://example.com/b"])
            self.assertTrue(browser.rename_bookmark(folder, "https://example.com/b", "Second"))
            self.assertFalse(browser.rename_bookmark(folder, "https://example.com/b", "   "))
            self.assertFalse(browser.rename_bookmark(folder, "https://example.com/missing", "Other"))
            self.assertTrue(browser.remove_bookmark(folder, "https://example.com/a"))
            self.assertFalse(browser.remove_bookmark(folder, "https://example.com/a"))
            self.assertEqual(browser.load_bookmarks(folder), [{"title": "Second", "url": "https://example.com/b"}])

    def test_an_unreadable_file_is_empty_and_is_not_overwritten_by_remove_or_rename(self):
        from iga_browser import browser

        with TemporaryDirectory() as folder:
            path = Path(browser.bookmarks_path(folder))
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(browser.load_bookmarks(folder), [])
            self.assertFalse(browser.remove_bookmark(folder, "https://example.com/"))
            self.assertFalse(browser.rename_bookmark(folder, "https://example.com/", "Name"))
            self.assertEqual(path.read_text(encoding="utf-8"), "{not json")

    def test_the_start_page_lists_bookmarks_as_plain_text(self):
        from iga_browser import browser

        html = browser.start_page([{"title": "<b>Bold</b> & co", "url": "https://example.com/?a=1&b=2"}], {})
        self.assertIn("&lt;b&gt;Bold&lt;/b&gt; &amp; co", html)
        self.assertNotIn("<b>Bold</b>", html)
        self.assertIn("No bookmarks yet", browser.start_page([], {}))

    def test_bookmarks_through_the_browser(self):
        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        fixture = Path(__file__).parent / "fixtures" / "bookmarks_smoke.py"
        sys.path.insert(0, str(Path(__file__).parent))
        from qt_install import webengine_framework
        qt_before = webengine_framework()
        run = subprocess.run([sys.executable, str(fixture)], env=env, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=150)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(webengine_framework(), qt_before, "the fixture changed the installed Qt")
        self.assertIn("PASS bookmarks", run.stdout)


if __name__ == "__main__":
    unittest.main()
