import sys
import threading
import unittest
from unittest import mock

from iga_browser.terminal import CleanupTracker


class TerminalCleanupTests(unittest.TestCase):
    def test_wait_tracks_cleanup_and_uses_bounded_deadline(self):
        released = threading.Event()
        entered = threading.Event()
        process = mock.Mock()
        def terminate(**kwargs):
            entered.set()
            released.wait(5)
        process.terminate.side_effect = terminate
        tracker = CleanupTracker()
        tracker.close(process)
        self.assertTrue(entered.wait(2))
        self.assertFalse(tracker.wait(0.01))
        released.set()
        self.assertTrue(tracker.wait(2))
        process.terminate.assert_called_once_with(force=True)
        process.close.assert_called_once_with(force=True)

    def test_close_runs_even_if_terminate_fails(self):
        process = mock.Mock()
        process.terminate.side_effect = OSError('already gone')
        tracker = CleanupTracker()
        tracker.close(process)
        self.assertTrue(tracker.wait(2))
        process.close.assert_called_once_with(force=True)

    @unittest.skipIf(sys.platform == 'win32', 'Unix PTY fixture')
    def test_owned_pty_stops_without_touching_unrelated_process(self):
        import subprocess
        try:
            from ptyprocess import PtyProcessUnicode
        except ImportError:
            self.skipTest('ptyprocess is unavailable')
        other = subprocess.Popen(['sleep', '60'])
        try:
            owned = PtyProcessUnicode.spawn(['/bin/sh', '-c', 'exec sleep 60'])
            tracker = CleanupTracker()
            tracker.close(owned)
            self.assertTrue(tracker.wait(5))
            self.assertFalse(owned.isalive())
            self.assertIsNone(other.poll())
        finally:
            other.terminate()
            other.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
