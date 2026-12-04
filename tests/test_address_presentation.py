import unittest
from iga_browser import browser


class AddressPresentationTests(unittest.TestCase):
    def test_https_scheme_is_shown_with_muted_colour(self):
        runs = browser.address_runs('https://example.org/path')
        self.assertEqual(runs, ('https://', 'example.org', '/path'))
        label = browser.address_label(*runs, {'text': '#eeeeee', 'muted': '#888888'})
        self.assertIn('color:#888888">https://', label)
        self.assertIn('color:#eeeeee">example.org', label)

    def test_http_scheme_remains_visible(self):
        self.assertEqual(browser.address_runs('http://example.org/'), ('http://', 'example.org', '/'))


if __name__ == '__main__':
    unittest.main()
