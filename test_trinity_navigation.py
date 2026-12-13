"""No network calls to price providers. Run with python -m unittest test_trinity_navigation."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
import trinity_free_quotes as api


class QuoteRefreshTests(unittest.TestCase):
    def setUp(self):
        for key in ("CACHE", "ATTEMPT"):
            p = patch.object(api, key, {})
            p.start()
            self.addCleanup(p.stop)
        for key in ("yahoo", "google"):
            p = patch.object(api, key, return_value={})
            setattr(self, key, p.start())
            self.addCleanup(p.stop)

    def test_cache_and_provider_failure_never_advance_refresh(self):
        now = datetime.now(api.IST)
        self.google.return_value = {"ABC": {"price": 45, "quoteAt": now.isoformat()}}
        one = api.quotes(["ABC", "DEF"])
        self.assertEqual(list(one["quotes"]), ["ABC"])
        receipt = one["quotes"]["ABC"]["receivedAt"]
        self.assertLessEqual(now, api.stamp(receipt))
        self.assertLessEqual(api.stamp(receipt), api.stamp(one["servedAt"]))
        self.assertEqual(api.quotes(["ABC"])["quotes"]["ABC"]["receivedAt"], receipt)
        self.google.assert_called_once()
        api.ATTEMPT.clear()
        self.google.return_value = {}
        self.yahoo.side_effect = TimeoutError
        self.assertEqual(api.quotes(["ABC"])["quotes"]["ABC"]["receivedAt"], receipt)

    def test_old_and_regressing_quotes(self):
        now = datetime.now(api.IST)
        api.CACHE["ABC"] = {"price": 34, "quoteAt": now.isoformat(), "receivedAt": now.isoformat()}
        old = (now-timedelta(days=8)).isoformat()
        self.google.return_value = {k: {"price": 14, "quoteAt": old} for k in ["ABC","DEF"]}
        self.assertEqual(api.quotes(["ABC","DEF"])["quotes"], {"ABC":api.CACHE["ABC"]})
        self.assertEqual(api.CACHE["ABC"]["price"],34)

    def test_dashboard_assets(self):
        for name in ["trinity_navigation.js","trinity_status.js","trinity_navigation.css"]:
            self.assertTrue(api.static_path("/"+name).is_file())
        self.assertIsNone(api.static_path("/trinity_free_quotes.py"))
        page = api.static_path("/").read_text(encoding="utf-8-sig")
        for marker in ['<script src="rs_leadership_data.js"></script>', '  function renderDate(dateId) {', 'id="tmCmp"', 'id="tmEmerging"']:
            self.assertEqual(page.count(marker),1)
        for marker in ["SAMPLE DATA","70.02%","monthly_dashboard","previewStorage"]:
            self.assertNotIn(marker,page)
