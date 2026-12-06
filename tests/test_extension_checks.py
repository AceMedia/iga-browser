import unittest

from iga_browser.diagnostics import valid_fields
from iga_browser.extension_checks import ad_result, comparison, parse_address, vpn_message


class ExtensionCheckTests(unittest.TestCase):
    def test_ad_check_requires_a_working_control_and_reference(self):
        self.assertIn("was blocked", ad_result("yes:undefined", "yes:yes"))
        self.assertIn("ad loaded", ad_result("yes:yes", "yes:yes"))
        self.assertIn("Inconclusive", ad_result("undefined:undefined", "yes:yes"))
        self.assertIn("Inconclusive", ad_result("yes:undefined", "yes:undefined"))

    def test_routing_requires_active_proxy_control_and_distinct_public_addresses(self):
        regular, reference = "198.51.100.22", "192.0.2.42"
        result = comparison(parse_address(regular), parse_address(reference))
        self.assertEqual(result, "different")
        self.assertEqual(comparison(parse_address(regular), parse_address(regular)), "same")
        self.assertEqual(comparison(parse_address("The page did not load"), parse_address(reference)), "unavailable")
        self.assertIn("Routing confirmed", vpn_message("active", result))
        self.assertIn("same address", vpn_message("active", "same"))
        self.assertIn("could not complete", vpn_message("active", "unavailable"))
        self.assertIn("inactive", vpn_message("inactive", result))
        self.assertIn("Inconclusive", vpn_message("unknown", result))

    def test_routing_event_accepts_only_classifications(self):
        safe = {"proxy": "active", "regular": "received", "reference": "load_failed", "comparison": "unavailable"}
        self.assertTrue(valid_fields("extension_route", safe))
        self.assertFalse(valid_fields("extension_route", dict(safe, regular="198.51.100.22")))
        self.assertFalse(valid_fields("extension_route", dict(safe, address="198.51.100.22")))
