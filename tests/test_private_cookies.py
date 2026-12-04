import importlib.util, os, subprocess, sys, unittest
from pathlib import Path

class PrivateCookieTests(unittest.TestCase):
    def test_private_cookie_setting_and_session_isolation(self):
        if importlib.util.find_spec('PyQt6') is None:
            self.skipTest('PyQt6 unavailable')
        env = os.environ.copy()
        if sys.platform.startswith('linux'):
            env['QTWEBENGINE_DISABLE_SANDBOX'] = '1'
        fixture = Path(__file__).parent / 'fixtures' / 'private_cookies.py'
        for arguments in ([], ['--allow']):
            with self.subTest(tracking_allowed=bool(arguments)):
                run = subprocess.run([sys.executable, str(fixture), *arguments], env=env, capture_output=True, text=True, timeout=75)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertIn('PASS private cookies respect setting and session isolation', run.stdout)

if __name__ == '__main__':
    unittest.main()
