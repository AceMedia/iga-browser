"""Experimental diagnostic: does this Qt build safely run an MV3 extension?"""
import os, subprocess, sys, unittest
from pathlib import Path

class ExtensionProbeTests(unittest.TestCase):
    def test_extension_runs_only_in_regular_profile(self):
        fixture = Path(__file__).parent / 'fixtures' / 'extension_probe.py'
        run = subprocess.run([sys.executable, str(fixture)], capture_output=True, text=True, timeout=40,
                             env=os.environ.copy())
        self.assertEqual(run.returncode, 0, f'exit={run.returncode}\n{run.stdout}\n{run.stderr}')
        self.assertIn('PASS regular content script, private excluded', run.stdout)
