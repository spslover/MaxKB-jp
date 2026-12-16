from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from common.cache_data.application_api_key_cache import (
    del_application_api_key,
    get_application_api_key,
    is_application_api_key_valid,
    normalize_application_api_key,
)

LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "maxkb-application-api-key-cache-tests",
    }
}


@override_settings(CACHES=LOCMEM_CACHE)
class ApplicationApiKeyCacheTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.row = SimpleNamespace(
            allow_cross_domain=False,
            cross_domain_list=[],
            is_active=True,
            is_permanent=True,
            expire_time=None,
        )
        self.qs_patch = patch("common.cache_data.application_api_key_cache.QuerySet")
        self.mock_qs = self.qs_patch.start()
        self.addCleanup(self.qs_patch.stop)
        self.mock_qs.return_value.filter.return_value.first.return_value = self.row

    def test_normalize_secret_key_strips_bearer_prefix(self):
        self.assertEqual(normalize_application_api_key("Bearer agent-abc"), "agent-abc")
        self.assertEqual(normalize_application_api_key("agent-abc"), "agent-abc")
        self.assertEqual(normalize_application_api_key("  Bearer  agent-abc  "), "agent-abc")
        self.assertEqual(normalize_application_api_key(None), "")

    def test_get_application_api_key_caches_and_queries_raw_secret_key(self):
        first = get_application_api_key("Bearer agent-abc", True)
        second = get_application_api_key("agent-abc", True)
        self.assertEqual(first, second)
        self.assertEqual(first["is_active"], True)
        self.assertEqual(first["allow_cross_domain"], False)
        self.mock_qs.return_value.filter.assert_called_once_with(secret_key="agent-abc")

    def test_del_application_api_key_invalidates_bearer_and_raw_cache_entries(self):
        get_application_api_key("Bearer agent-abc", True)
        self.row.allow_cross_domain = True
        del_application_api_key("agent-abc")
        refreshed = get_application_api_key("Bearer agent-abc", True)
        self.assertTrue(refreshed["allow_cross_domain"])
        self.assertEqual(self.mock_qs.return_value.filter.call_count, 2)

        self.row.allow_cross_domain = False
        del_application_api_key("Bearer agent-abc")
        refreshed_again = get_application_api_key("agent-abc", True)
        self.assertFalse(refreshed_again["allow_cross_domain"])
        self.assertEqual(self.mock_qs.return_value.filter.call_count, 3)

    def test_get_application_api_key_use_get_data_false_refreshes_cache(self):
        get_application_api_key("Bearer agent-abc", True)
        self.row.allow_cross_domain = True
        refreshed = get_application_api_key("Bearer agent-abc", False)
        self.assertTrue(refreshed["allow_cross_domain"])
        cached = get_application_api_key("agent-abc", True)
        self.assertTrue(cached["allow_cross_domain"])

    def test_missing_key_returns_inactive_payload(self):
        self.mock_qs.return_value.filter.return_value.first.return_value = None
        result = get_application_api_key("Bearer application-missing", True)
        self.assertFalse(result["allow_cross_domain"])
        self.assertFalse(result["is_active"])
        self.assertEqual(result["cross_domain_list"], [])

    def test_is_application_api_key_valid_fails_closed(self):
        now = 1000.0
        self.assertFalse(is_application_api_key_valid(None))
        self.assertFalse(is_application_api_key_valid({}))
        self.assertFalse(is_application_api_key_valid({"is_active": False, "is_permanent": True}))
        self.assertTrue(is_application_api_key_valid({"is_active": True, "is_permanent": True}))
        self.assertFalse(
            is_application_api_key_valid({"is_active": True, "is_permanent": False, "expire_time": 999}, now=now)
        )
        self.assertFalse(
            is_application_api_key_valid({"is_active": True, "is_permanent": False, "expire_time": 1000}, now=now)
        )
        self.assertTrue(
            is_application_api_key_valid({"is_active": True, "is_permanent": False, "expire_time": 1001}, now=now)
        )
        self.assertFalse(
            is_application_api_key_valid({"is_active": True, "is_permanent": "yes", "expire_time": 1001}, now=now)
        )
        self.assertFalse(
            is_application_api_key_valid({"is_active": True, "is_permanent": False, "expire_time": None}, now=now)
        )
