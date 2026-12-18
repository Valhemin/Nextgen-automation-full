import unittest
from unittest.mock import Mock, patch

import requests
from src.apis import gpm_login_api as gpm


class GpmProfileTests(unittest.TestCase):
    def setUp(self):
        self.api = gpm.GPMLoginAPI()
        self.get = self.enterContext(patch.object(gpm.requests, "get"))
        self.get.return_value.json.return_value = {
            "success": True,
            "data": {"driver_path": "driver", "remote_debugging_address": "mock"},
        }
        self.factory = self.enterContext(patch.object(gpm, "UndetectChromeDriver"))
        self.first, self.second = Mock(), Mock()
        self.factory.side_effect = [self.first, self.second]

    def test_overlapping_sessions_quit_only_their_own_driver(self):
        self.api.start("A")
        self.api.start("B")
        self.api.stop("A")
        self.first.quit.assert_called_once()
        self.second.quit.assert_not_called()
        self.api.stop("B")
        self.api.stop("B")
        self.second.quit.assert_called_once()

    def test_quits_even_if_gpm_close_fails(self):
        self.api.start("A")
        self.get.side_effect = requests.Timeout()
        with self.assertRaises(requests.Timeout):
            self.api.stop("A")
        self.first.quit.assert_called_once()

    def test_start_failure_releases_open_profile(self):
        self.first.GetByGpm.side_effect = RuntimeError("initial page failed")
        with self.assertLogs(level="ERROR"):
            self.assertIsNone(self.api.start("A"))
        self.first.quit.assert_called_once()
        self.assertTrue(self.get.call_args.args[0].endswith("/close/A"))

    def test_duplicate_start_keeps_original_driver(self):
        self.api.start("A")
        self.assertIsNone(self.api.start("A"))
        self.factory.assert_called_once()
        self.api.stop("A")
        self.first.quit.assert_called_once()
