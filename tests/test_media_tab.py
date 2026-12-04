"""Exercise media tab controls with locally generated audio and artwork."""
import importlib.util, os, subprocess, sys, unittest
from pathlib import Path

class MediaTabTests(unittest.TestCase):
    def test_media_tab(self):
        if importlib.util.find_spec('PyQt6') is None:
            self.skipTest('PyQt6 unavailable')
        env=os.environ.copy()
        if sys.platform != 'darwin':env['QT_QPA_PLATFORM']='offscreen'
        else:env.pop('QT_QPA_PLATFORM',None)
        if sys.platform.startswith('linux'):env['QTWEBENGINE_DISABLE_SANDBOX']='1'
        fixture=Path(__file__).parent/'fixtures'/'media_smoke.py'
        run=subprocess.run([sys.executable,str(fixture)],env=env,capture_output=True,text=True,timeout=45)
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        self.assertIn('PASS media tab',run.stdout)
