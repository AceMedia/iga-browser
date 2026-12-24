import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class DownloadAndSessionTests(unittest.TestCase):
    def run_fixture(self, name, passed, timeout):
        sys.path.insert(0, str(Path(__file__).parent))
        from qt_install import webengine_framework

        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        qt_before = webengine_framework()
        run = subprocess.run([sys.executable, str(Path(__file__).parent / "fixtures" / name)], env=env,
                             capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(webengine_framework(), qt_before, "the fixture changed the installed Qt")
        self.assertIn(passed, run.stdout)

    def test_download_choices(self):
        from iga_browser.browser import download_next, folder_entries, panel_spec

        self.assertEqual(download_next("going", None, False), "wait")
        self.assertEqual(download_next("done", None, False), "wait")
        self.assertEqual(download_next("done", "/home/me/Downloads", False), "move")
        self.assertEqual(download_next("cancelled", "/home/me/Downloads", False), "delete")
        self.assertEqual(download_next("failed", None, False), "delete")
        self.assertIsNone(download_next("done", "/home/me/Downloads", True))

        prompt = panel_spec("download", name="report.txt", folder="/home/me/Downloads")
        self.assertEqual(prompt["text"], "Save report.txt to /home/me/Downloads?")
        self.assertEqual([button for button, _words in prompt["buttons"]], ["save", "choose", "cancel"])

        rows = folder_entries("/home/me", ["Work", ".cache", "notes.txt", "archive"],
                              lambda path: not path.endswith(".txt"))
        self.assertEqual([words for words, _path in rows], [".. (up one folder)", "archive/", "Work/"])
        self.assertEqual(rows[0][1], "/home")
        self.assertEqual(folder_entries("/", [], lambda path: True), [])

    def test_a_real_download_is_saved_and_a_second_is_cancelled(self):
        self.run_fixture("download_smoke.py", "PASS download", 150)

    def test_tabs_are_saved_reopened_lazily_and_can_be_declined(self):
        self.run_fixture("session_restore.py", "PASS session restore", 360)

    def test_extension_context_menus_and_notifications(self):
        # Qt widgets: run apart from the other unit tests, which share one process.
        self.run_fixture("extension_menus_and_notifications.py", "", 120)


if __name__ == "__main__":
    unittest.main()
