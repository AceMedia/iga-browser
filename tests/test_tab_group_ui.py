"""Check real browser tab grouping without touching the user's profile."""
import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path


class TabGroupUiTests(unittest.TestCase):
    def test_grouping_preserves_live_views_and_private_profile(self):
        if importlib.util.find_spec('PyQt6') is None:
            self.skipTest('PyQt6 unavailable')
        env = os.environ.copy()
        if sys.platform.startswith('linux'):
            env['QTWEBENGINE_DISABLE_SANDBOX'] = '1'
        fixture = Path(__file__).parent / 'fixtures' / 'groups_smoke.py'
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, str(fixture), str(root)], env=env,
                             capture_output=True, text=True, timeout=40)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn('PASS: group, reorder, ungroup and private-tab lifecycle', run.stdout)
