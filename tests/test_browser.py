import unittest

from iga_browser import browser


class BrowserTests(unittest.TestCase):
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

    def test_page_limit_and_reopening(self):
        pages = browser.Pages()
        for _ in range(browser.MOST_PAGES - 1):
            self.assertIsNotNone(pages.open()[0])
        self.assertIsNone(pages.open()[0])
        pages.close(pages.current)
        self.assertIsNotNone(pages.open()[0])
