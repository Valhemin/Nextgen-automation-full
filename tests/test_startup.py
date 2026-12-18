import unittest
from unittest.mock import Mock, patch

import requests
from Main import SplashScreen
from src.utils import BrowserManager


class StartupTests(unittest.TestCase):
    def test_layout_has_a_slot_for_every_profile_even_on_small_screens(self):
        profiles = [{"id": str(i)} for i in range(10)]
        with patch.object(BrowserManager, "get_screen_size", return_value=(1024, 720)):
            layout = BrowserManager.calculate_window_layout(profiles, max_workers=6)
        self.assertEqual([item["id"] for item in layout], [p["id"] for p in profiles])

    @patch("requests.get")
    def test_license_check_requires_explicit_success_and_active_license(self, get):
        screen = Mock(license_url="https://license.example/api/v1/license/check")
        response = get.return_value
        response.status_code = 200
        response.json.return_value = {"EC": 0, "DT": {"active": True}}
        self.assertTrue(SplashScreen.validate_license(screen, "sample"))
        self.assertEqual(get.call_args.kwargs["json"], {"license_key": "sample"})
        for data in ({"EC": -1}, {"EC": 0, "DT": {"active": False}}, {}, None):
            response.json.return_value = data
            self.assertFalse(SplashScreen.validate_license(screen, "sample"))
        get.side_effect = requests.Timeout()
        self.assertFalse(SplashScreen.validate_license(screen, "sample"))

    @patch("requests.get")
    def test_no_license_key_sent_over_remote_http(self, get):
        screen = Mock(license_url="http://example.org/check")
        self.assertFalse(SplashScreen.validate_license(screen, "123"))
        get.assert_not_called()
