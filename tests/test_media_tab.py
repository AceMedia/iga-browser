"""Exercise media tab controls with locally generated audio and artwork."""
import importlib.util, os, subprocess, sys, unittest
from pathlib import Path

class MediaTabTests(unittest.TestCase):
    def check_media_tab(self, private=False):
        if importlib.util.find_spec('PyQt6') is None:
            self.skipTest('PyQt6 unavailable')
        env=os.environ.copy();env['QT_QPA_PLATFORM']='offscreen'
        if sys.platform.startswith('linux'):env['QTWEBENGINE_DISABLE_SANDBOX']='1'
        fixture=Path(__file__).parent/'fixtures'/'media_smoke.py'
        run=subprocess.run([sys.executable,str(fixture), *(['--private'] if private else [])],env=env,capture_output=True,text=True,timeout=150)  # the fixture ends itself 35 s after IGA has started; a slow runner needs the rest to start and stop it
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        self.assertIn('PASS media tab',run.stdout)

    def test_media_tab(self):
        self.check_media_tab()

    def test_private_media_tab(self):
        self.check_media_tab(private=True)

    def test_video_thumbnail_fallback(self):
        if importlib.util.find_spec('PyQt6') is None:
            self.skipTest('PyQt6 unavailable')
        env = os.environ.copy()
        env['QT_QPA_PLATFORM'] = 'offscreen'
        if sys.platform.startswith('linux'):
            env['QTWEBENGINE_DISABLE_SANDBOX'] = '1'
        fixture = Path(__file__).parent / 'fixtures' / 'video_thumbnail.py'
        run = subprocess.run([sys.executable, str(fixture)], env=env, capture_output=True, text=True, timeout=150)  # as above: the fixture ends itself 20 s after IGA has started
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn('PASS video frame fallback', run.stdout)
