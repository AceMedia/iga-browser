import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from iga_browser import nordvpn_host


class NordVpnHostTests(unittest.TestCase):
    def test_first_profile_pins_nordvpn_without_changing_existing_preferences(self):
        with TemporaryDirectory() as directory:
            profile = Path(directory)
            preferences = profile / "Default" / "Preferences"
            nordvpn_host.seed_profile(profile)
            self.assertEqual(json.loads(preferences.read_text())["extensions"]["pinned_extensions"],
                             [nordvpn_host.NORD_ID])
            preferences.write_text('{"extensions":{"pinned_extensions":[]},"browser":{"theme":"sample"}}')
            nordvpn_host.seed_profile(profile)
            self.assertEqual(json.loads(preferences.read_text()),
                             {"extensions": {"pinned_extensions": []}, "browser": {"theme": "sample"}})

    def test_archive_paths_cannot_escape_the_download_directory(self):
        for name in ("/Release/libcef.dll", "archive/../outside", "C:/Windows/System32/file.exe",
                     r"archive/Release/..\file.exe"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                nordvpn_host._relative(name)

    def test_embedded_browser_blocks_direct_onion_requests(self):
        with TemporaryDirectory() as directory:
            helper = Path(directory) / "helper"
            nordvpn_host._helper(helper)
            manifest = json.loads((helper / "manifest.json").read_text())
            rules = json.loads((helper / "rules.json").read_text())
            self.assertEqual(manifest["declarative_net_request"]["rule_resources"][0]["path"], "rules.json")
            self.assertEqual(rules[0]["action"], {"type": "block"})
            self.assertEqual(rules[0]["condition"], {"requestDomains": ["onion"]})
