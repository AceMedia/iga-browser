"""Check profile-specific activation over a real local socket."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class SingleInstanceTests(unittest.TestCase):
    def test_existing_process_is_notified_without_opening_a_new_profile(self):
        try:
            from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer
        except ModuleNotFoundError:
            self.skipTest('PyQt6 unavailable')
        from iga_browser import single_instance

        app = QCoreApplication.instance() or QCoreApplication([])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            woke = []
            loop = QEventLoop()
            server = single_instance.listen(root, app, lambda: (woke.append(True), loop.quit()))
            self.assertIsNotNone(server)
            self.assertNotEqual(single_instance.server_name(root), single_instance.server_name(root / 'other'))
            package_root = str(Path(single_instance.__file__).resolve().parent.parent)
            code = ('import sys; sys.path.insert(0, sys.argv[2]); '
                    'from iga_browser.single_instance import activate_existing; '
                    'sys.exit(0 if activate_existing(sys.argv[1]) else 1)')
            child = subprocess.Popen([sys.executable, '-c', code, str(root), package_root])
            QTimer.singleShot(5000, loop.quit)
            loop.exec()
            self.assertEqual(child.wait(timeout=5), 0)
            self.assertEqual(woke, [True])
            server.close()
            self.assertFalse(single_instance.activate_existing(root))


if __name__ == '__main__':
    unittest.main()
