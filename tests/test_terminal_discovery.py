"""Check local shell selection without changing the machine's WSL installation."""
import subprocess
import unittest
from unittest.mock import patch

from iga_browser import terminal


class WindowsShellDiscoveryTests(unittest.TestCase):
    def discover(self, stdout, returncode=0):
        result = subprocess.CompletedProcess([], returncode, stdout, b"")
        with patch.object(terminal.sys, "platform", "win32"), \
             patch.object(terminal, "which", return_value="wsl.exe"), \
             patch.object(terminal.subprocess, "CREATE_NO_WINDOW", 0, create=True), \
             patch.object(terminal.subprocess, "run", return_value=result):
            return terminal.local_shell()

    def test_no_configured_distribution_falls_back_to_ssh(self):
        self.assertIsNone(self.discover(b""))
        self.assertIsNone(self.discover(b"\xff\xfe\r\x00\n\x00"))
        self.assertIsNone(self.discover(b"error", 1))

    def test_installed_distribution_selects_wsl(self):
        self.assertEqual(self.discover("Ubuntu-24.04\r\n".encode("utf-16-le")),
                         (["wsl.exe"], "WSL"))


if __name__ == "__main__":
    unittest.main()
