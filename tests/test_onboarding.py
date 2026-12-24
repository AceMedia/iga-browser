import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class OnboardingTests(unittest.TestCase):
    def test_first_launch_setup_and_browser_tour(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from qt_install import webengine_framework

        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        qt_before = webengine_framework()
        run = subprocess.run([sys.executable, str(Path(__file__).parent / "fixtures" / "onboarding_and_tour.py")],
                             env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=420)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(webengine_framework(), qt_before, "the fixture changed the installed Qt")
        self.assertIn("PASS setup and tour", run.stdout)


if __name__ == "__main__":
    unittest.main()
