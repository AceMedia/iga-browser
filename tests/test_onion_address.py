import unittest
from iga_browser import browser


class OnionAddressTests(unittest.TestCase):
    def test_onion_hosts_and_lookalikes(self):
        for host in ('site.onion', 'Sub.Site.ONION.'):
            self.assertTrue(browser.onion_host(host), host)
        for host in ('site.onion.example', 'notonion', 'onion', '', None):
            self.assertFalse(browser.onion_host(host), host)

    def test_scheme_free_onion_uses_http(self):
        self.assertEqual(browser.to_url('example.onion/path'), ('url', 'http://example.onion/path'))
        self.assertEqual(browser.to_url('https://example.onion/'), ('url', 'https://example.onion/'))


if __name__ == '__main__':
    unittest.main()
