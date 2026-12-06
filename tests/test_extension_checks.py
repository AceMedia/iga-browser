import unittest

from iga_browser.extension_checks import ad_result, vpn_result


class ExtensionCheckTests(unittest.TestCase):
    def test_ad_check_requires_a_working_control_and_reference(self):
        self.assertIn("was blocked", ad_result("yes:undefined", "yes:yes"))
        self.assertIn("ad loaded", ad_result("yes:yes", "yes:yes"))
        self.assertIn("Inconclusive", ad_result("undefined:undefined", "yes:yes"))
        self.assertIn("Inconclusive", ad_result("yes:undefined", "yes:undefined"))

    def test_routing_requires_active_proxy_control_and_distinct_public_addresses(self):
        regular, reference = "198.51.100.22", "192.0.2.42"
        self.assertIn("Routing confirmed", vpn_result("active", regular, reference))
        self.assertIn("same address", vpn_result("active", regular, regular))
        self.assertIn("could not complete", vpn_result("active", "The page did not load", reference))
        self.assertIn("inactive", vpn_result("inactive", regular, reference))
        self.assertIn("Inconclusive", vpn_result("unknown", regular, reference))
        self.assertNotIn(regular, vpn_result("active", regular, reference))
        self.assertNotIn(reference, vpn_result("active", regular, reference))
