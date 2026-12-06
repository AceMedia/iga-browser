import importlib.util
import subprocess
import sys
import unittest
from errno import EXDEV
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from iga_browser import browser, passwords, terminal, tor_browser


class BrowserTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("PyQt6"), "PyQt6 unavailable")
    def test_renderer_recovery_reloads_the_same_tab(self):
        fixture = Path(__file__).with_name("fixtures") / "renderer_recovery.py"
        timeout = 75 if sys.platform == "darwin" else 25
        result = subprocess.run([sys.executable, str(fixture)], capture_output=True, text=True, timeout=timeout)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS renderer recovery", result.stdout)

    def test_same_named_downloads_do_not_replace_existing_files(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            destination = root / "destination"
            destination.mkdir()
            first, second = root / "first", root / "second"
            first.write_bytes(b"first payload")
            second.write_bytes(b"second payload")
            original = destination / "report.txt"
            original.write_bytes(b"existing file")
            saved_first = Path(browser.save_download_file(first, destination, "report.txt."))
            with patch.object(browser.os, "link", side_effect=OSError(EXDEV, "different device")):
                saved_second = Path(browser.save_download_file(second, destination, "report.txt"))
            self.assertEqual(original.read_bytes(), b"existing file")
            self.assertEqual(saved_first.name, "report (2).txt")
            self.assertEqual(saved_first.read_bytes(), b"first payload")
            self.assertEqual(saved_second.name, "report (3).txt")
            self.assertEqual(saved_second.read_bytes(), b"second payload")
            self.assertEqual(browser.safe_name("CON.txt", destination), "_CON.txt")

    def test_ssh_arguments_retain_host_verification_and_reject_option_injection(self):
        from unittest.mock import patch

        with patch.object(terminal, "which", return_value="/usr/bin/ssh"):
            args = terminal.ssh_arguments("[::1]", 2222, "fixture")
            self.assertIn("StrictHostKeyChecking=ask", args)
            self.assertEqual(args[-2:], ["--", "::1"])
            with self.assertRaises(ValueError):
                terminal.ssh_arguments("-oProxyCommand=bad", 22, "fixture")

    def test_tor_proxy_has_no_loopback_bypass(self):
        flags = tor_browser.proxy_flags(9050)
        self.assertIn("--proxy-server=socks5://127.0.0.1:9050", flags)
        self.assertIn("--proxy-bypass-list=<-loopback>", flags)
        self.assertNotIn("direct://", " ".join(flags))

    def test_passwords_are_indexed_by_https_origin(self):
        self.assertEqual(passwords.site_origin("https://example.org:443/sign-in?ticket=123"), "https://example.org")
        self.assertEqual(passwords.site_origin("https://[::1]:8443/login"), "https://[::1]:8443")
        self.assertIsNone(passwords.site_origin("http://example.org/login"))
        self.assertIsNone(passwords.site_origin("https://user@example.org/login"))

    def test_search_verification_preserves_only_the_search_terms(self):
        challenge = ("https://www.google.com/sorry/index?continue="
                     "https%3A%2F%2Fwww.google.com%2Fsearch%3Fq%3Dlocal%2Btest&q=private-token")
        self.assertEqual(browser.google_verification_terms(challenge), "local test")
        notice = browser.google_verification_notice(challenge, {})
        self.assertIn("https://duckduckgo.com/?q=local+test", notice)
        self.assertNotIn("private-token", notice)
        self.assertIsNone(browser.google_verification_terms(challenge.replace("www.google.com", "example.com", 1)))
        self.assertEqual(browser.google_verification_terms(
            challenge.replace("www.google.com%2Fsearch", "example.com%2Fsearch")), "")

    def test_shift_control_t_reopens_rather_than_opening_a_blank_page(self):
        self.assertEqual(browser.key_action("T", ctrl=True, shift=True), "reopen")
        self.assertEqual(browser.key_action("T", ctrl=True), "new")

    def test_private_profile_is_default(self):
        self.assertFalse(browser.use_disk_profile(browser.settings_from({})))
        self.assertTrue(browser.use_disk_profile(browser.settings_from({"iga_keep_site_data": True})))
        self.assertFalse(browser.use_disk_profile(browser.settings_from({
            "iga_keep_site_data": True, "iga_clear_on_close": True
        })))

    def test_explicit_address(self):
        self.assertEqual(browser.external_address("https://example.org/"), "https://example.org/")
        for address in ("file:///tmp/test", "javascript:alert(1)", "bad address"):
            self.assertIsNone(browser.external_address(address))

    def test_cross_site_tracker_filter_and_opt_out(self):
        self.assertTrue(browser.block_tracker("stats.g.doubleclick.net", "example.org"))
        self.assertFalse(browser.block_tracker("stats.g.doubleclick.net", "doubleclick.net"))
        self.assertFalse(browser.block_tracker("doubleclick.net.example.org", "example.org"))
        self.assertFalse(browser.block_tracker("accounts.google.com", "example.org"))
        self.assertFalse(browser.settings_from({})["iga_allow_tracking"])
        self.assertTrue(browser.settings_from({"iga_allow_tracking": True})["iga_allow_tracking"])

    def test_page_limit_and_reopening(self):
        pages = browser.Pages()
        for _ in range(browser.MOST_PAGES - 1):
            self.assertIsNotNone(pages.open()[0])
        self.assertIsNone(pages.open()[0])
        pages.close(pages.current)
        self.assertIsNotNone(pages.open()[0])
