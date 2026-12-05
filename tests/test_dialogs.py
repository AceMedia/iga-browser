"""Verify themed dialogs, origin display and web prompt return values."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


class DialogTests(unittest.TestCase):
    def test_desktop_and_web_prompts(self):
        if importlib.util.find_spec("PyQt6") is None:
            self.skipTest("PyQt6 unavailable")
        fixture = Path(__file__).with_name("fixtures") / "dialogs_smoke.py"
        environment = os.environ.copy()
        if sys.platform.startswith("linux"):
            environment.setdefault("QT_QPA_PLATFORM", "offscreen")
            environment.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
        process = subprocess.run([sys.executable, str(fixture)], env=environment,
                                 capture_output=True, text=True, timeout=28)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
