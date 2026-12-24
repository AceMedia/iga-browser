import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class FindAndZoomTests(unittest.TestCase):
    def test_keys_map_to_actions(self):
        from iga_browser.browser import key_action

        for key, action in (("L", "address"), ("t", "new"), ("W", "close"), ("R", "reload"), ("F", "find"),
                            ("+", "zoom_in"), ("=", "zoom_in"), ("-", "zoom_out"), ("0", "zoom_reset"),
                            ("Tab", "next"), ("Backtab", "previous")):
            with self.subTest(key=key):
                self.assertEqual(key_action(key, ctrl=True), action)
        self.assertEqual(key_action("T", ctrl=True, shift=True), "reopen")
        self.assertEqual(key_action("Tab", ctrl=True, shift=True), "previous")
        self.assertEqual(key_action("Left", alt=True), "back")
        self.assertEqual(key_action("Right", alt=True), "forward")
        # A plain key, an unknown key, and Ctrl+Alt (AltGr on many keyboards) are left to the page.
        self.assertIsNone(key_action("F"))
        self.assertIsNone(key_action("Q", ctrl=True))
        self.assertIsNone(key_action("F", ctrl=True, alt=True))

    def test_zoom_moves_one_level_and_stops_at_the_ends(self):
        from iga_browser.browser import ZOOMS, zoom_step

        self.assertEqual(zoom_step(1.0, 1), 1.1)
        self.assertEqual(zoom_step(1.0, -1), 0.9)
        self.assertEqual(zoom_step(2.5, 0), 1.0)
        self.assertEqual(zoom_step(ZOOMS[-1], 1), ZOOMS[-1])
        self.assertEqual(zoom_step(ZOOMS[0], -1), ZOOMS[0])
        # A level between two steps moves to the nearest step in that direction.
        self.assertEqual(zoom_step(1.2, 1), 1.25)
        self.assertEqual(zoom_step(1.2, -1), 1.1)

    def test_find_zoom_and_page_shortcuts_in_the_browser(self):
        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        fixture = Path(__file__).parent / "fixtures" / "find_and_zoom.py"
        sys.path.insert(0, str(Path(__file__).parent))
        from qt_install import webengine_framework
        qt_before = webengine_framework()
        run = subprocess.run([sys.executable, str(fixture)], env=env, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=150)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(webengine_framework(), qt_before, "the fixture changed the installed Qt")
        self.assertIn("PASS find, zoom and page shortcuts", run.stdout)


if __name__ == "__main__":
    unittest.main()
