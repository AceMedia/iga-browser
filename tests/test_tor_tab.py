import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class TorTabTests(unittest.TestCase):
    def test_isolated_tab_navigation_and_cleanup(self):
        fixture = Path(__file__).parent / "fixtures" / "tor_tab_controls.py"
        result = subprocess.run([sys.executable, str(fixture)], capture_output=True,
                                encoding="utf-8", errors="replace", timeout=80)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS: Tor tab routing", result.stdout)


if __name__ == "__main__":
    unittest.main()
