import tempfile
import unittest
from pathlib import Path

from iga_browser import tor_browser


class TorStatusTests(unittest.TestCase):
    def test_connection_status_round_trip_and_clamping(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(tor_browser.connection_status(folder), 'Tor is starting.')
            tor_browser.publish_status(folder, 'connecting', 32)
            self.assertEqual(tor_browser.connection_status(folder), 'Tor is connecting: 32%.')
            tor_browser.publish_status(folder, 'connecting', 102)
            self.assertEqual(tor_browser.connection_status(folder), 'Tor is connecting: 100%.')
            tor_browser.publish_status(folder, 'connected', 100)
            self.assertEqual(tor_browser.connection_status(folder), 'Tor is connected.')
            tor_browser.publish_status(folder, 'disconnected')
            self.assertEqual(tor_browser.connection_status(folder), 'Tor is disconnected.')
            Path(folder, 'tor-status.json').write_text('{invalid')
            self.assertEqual(tor_browser.connection_status(folder), 'Tor is starting.')


if __name__ == '__main__':
    unittest.main()
