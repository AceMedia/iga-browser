import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class FullScreenTests(unittest.TestCase):
    def test_states_follow_the_page_escape_and_f11(self):
        from iga_browser import browser

        self.assertEqual([browser.next_fullscreen(state, "toggle") for state in (0, 1, 2)], [1, 2, 0])
        self.assertEqual([browser.next_fullscreen(state, "back") for state in (0, 1, 2)], [0, 0, 1])
        self.assertEqual([browser.next_fullscreen(state, "page_on") for state in (0, 1)], [2, 2])
        self.assertEqual([browser.next_fullscreen(2, "page_off", before) for before in (0, 1, 2)], [0, 1, 0])
        self.assertEqual([browser.f11_action(state) for state in (0, 1, 2)], ["toggle", "back", "back"])
        self.assertEqual(browser.chrome_view(True, 2)["iga_row"], False)
        self.assertEqual(browser.chrome_view(True, 1), {
            "window_full": True, "app_tabs": False, "status_bar": False, "iga_row": True, "edge_to_edge": True})

    def test_page_full_screen_in_the_browser(self):
        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        fixture = Path(__file__).parent / "fixtures" / "page_fullscreen.py"
        sys.path.insert(0, str(Path(__file__).parent))
        from qt_install import webengine_framework
        qt_before = webengine_framework()
        run = subprocess.run([sys.executable, str(fixture)], env=env, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=150)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(webengine_framework(), qt_before, "the fixture changed the installed Qt")
        self.assertIn("PASS page full screen", run.stdout)


if __name__ == "__main__":
    unittest.main()
