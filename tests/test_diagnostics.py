import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from iga_browser import diagnostics


class DiagnosticsTests(unittest.TestCase):
    def test_opt_in_storage_and_bounded_history(self):
        with TemporaryDirectory() as directory, patch.object(diagnostics, "MAX_EVENTS", 3):
            log = diagnostics.Recorder(Path(directory))
            log.record("update", state="check")
            self.assertFalse(log.path.exists())
            log.set_enabled(True)
            log.record("update", state="check")
            log.record("update", state="available")
            log.record("update", state="staged")
            log.record("update", state="setup_ok")
            self.assertEqual([item["state"] for item in log.events], ["available", "staged", "setup_ok"])
            log.set_enabled(False)
            log.record("update", state="check")
            reopened = diagnostics.Recorder(Path(directory))
            self.assertEqual(list(reopened.events), list(log.events))
            reopened.clear()
            self.assertFalse(log.path.exists())

    def test_raw_page_data_cannot_enter_the_log_or_export(self):
        with TemporaryDirectory() as directory:
            log = diagnostics.Recorder(Path(directory), enabled=True)
            stripped = {"provider": "other", "state": "failed", "domain": 2, "code": -105}
            log.record("page", **stripped, url="https://example.org/private/path")
            log.record("update", state="untrusted installer path")
            log.record("page", **{**stripped, "code": True})
            self.assertFalse(log.path.exists())
            log.record("page", **stripped)
            contents = json.loads(log.path.read_text(encoding="utf-8"))
            contents["events"][0]["private_address"] = "http://example.onion"
            log.path.write_text(json.dumps(contents), encoding="utf-8")
            exported = diagnostics.Recorder(Path(directory)).text()
            self.assertNotIn("example", exported)
            self.assertEqual(json.loads(exported)["events"], [])

    def test_only_known_media_services_are_named(self):
        self.assertEqual(diagnostics.provider("https://music.youtube.com/watch?v=private"), "youtube_music")
        self.assertEqual(diagnostics.provider("https://youtube.com.example.org/"), "other")
        self.assertEqual(diagnostics.provider("https://open.spotify.com/track/private"), "spotify")
        self.assertIsNone(diagnostics.provider("http://example.onion./private"))
        self.assertIsNone(diagnostics.provider("file:///private"))
