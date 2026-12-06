import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from iga_browser.extensions import read_manifest


class ChromeExtensionTests(unittest.TestCase):
    def test_declared_apis_match_the_installer_capabilities(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "manifest.json"
            for version, permission, message in (
                (2, "tabs", "Manifest V3"),
                (3, "proxy", "proxy"),
                (3, "declarativeNetRequest", "declarativeNetRequest"),
            ):
                with self.subTest(version=version, permission=permission):
                    path.write_text(json.dumps({"manifest_version": version, "name": "Example",
                                                "permissions": [permission]}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, message):
                        read_manifest(folder)
                    if version == 3:
                        self.assertEqual(read_manifest(folder, network_apis=True), ("Example", (permission,)))

    @unittest.skipUnless(importlib.util.find_spec("PyQt6"), "Qt is not installed")
    def test_settings_install_uses_regular_tabs_and_persists_the_extension(self):
        if not sys.platform.startswith("win"):
            self.skipTest("Native extension profile has been verified on Windows")
        fixture = Path(__file__).with_name("fixtures") / "native_extensions_smoke.py"
        process = subprocess.run([sys.executable, str(fixture)], capture_output=True, encoding="utf-8",
                                 errors="replace", timeout=85)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
