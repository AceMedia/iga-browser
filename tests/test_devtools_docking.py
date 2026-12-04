"""Exercise DevTools docking and theme in a disposable browser process."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest

class DeveloperToolsTests(unittest.TestCase):
    def test_docking_and_theme(self):
        if importlib.util.find_spec("PyQt6") is None:
            self.skipTest("PyQt6 unavailable")
        env = os.environ.copy()
        if sys.platform != "darwin":
            env["QT_QPA_PLATFORM"] = "offscreen"
        else:
            env.pop("QT_QPA_PLATFORM", None)
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        fixture = Path(__file__).parent / "fixtures" / "devtools_smoke.py"
        run = subprocess.run([sys.executable, str(fixture)], env=env, capture_output=True, text=True, timeout=75)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("PASS dock and theme", run.stdout)
