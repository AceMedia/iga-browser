import importlib.util, os, subprocess, sys, unittest
from pathlib import Path

class OnionSafetyTests(unittest.TestCase):
    def test_onion_handoff_and_regular_profile_blocking(self):
        if importlib.util.find_spec('PyQt6') is None:
            self.skipTest('PyQt6 unavailable')
        env = os.environ.copy()
        if sys.platform.startswith('linux'):
            env['QTWEBENGINE_DISABLE_SANDBOX'] = '1'
        fixture = Path(__file__).parent / 'fixtures' / 'onion_safety.py'
        for arguments in ([], ['--tracking-allowed']):
            with self.subTest(tracking_allowed=bool(arguments)):
                run = subprocess.run([sys.executable, str(fixture), *arguments], env=env, capture_output=True, text=True, timeout=25)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertIn('PASS onion navigation and resource isolation', run.stdout)

if __name__ == '__main__':
    unittest.main()
