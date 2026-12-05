"""Check the terminal renderer in a disposable Qt process."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


class TerminalGridTests(unittest.TestCase):
    def test_grid_and_saved_appearance(self):
        if importlib.util.find_spec("PyQt6") is None:
            self.skipTest("PyQt6 unavailable")
        fixture = Path(__file__).with_name("fixtures") / "terminal_grid_smoke.py"
        environment = os.environ.copy()
        if sys.platform.startswith("linux"):
            environment.setdefault("QT_QPA_PLATFORM", "offscreen")
        process = subprocess.run([sys.executable, str(fixture)], env=environment,
                                 capture_output=True, text=True, timeout=20)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
