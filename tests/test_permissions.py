import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
class PermissionTests(unittest.TestCase):
    def test_site_permission_requests_are_refused(self):
        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        fixture = Path(__file__).parent / "fixtures" / "permission_denial.py"
        run = subprocess.run([sys.executable, str(fixture)], env=env, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("PASS notifications, location, camera and microphone were refused", run.stdout)


if __name__ == "__main__":
    unittest.main()
