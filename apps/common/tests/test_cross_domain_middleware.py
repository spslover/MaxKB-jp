from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from common.middleware.cross_domain_middleware import CrossDomainMiddleware


class CrossDomainMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.middleware = CrossDomainMiddleware(lambda request: HttpResponse())
        self.factory = RequestFactory()
        self.origin = "https://client.example.com"

    def allowed_api_key(self, **overrides):
        api_key = {
            "allow_cross_domain": True,
            "cross_domain_list": [self.origin],
            "is_active": True,
            "is_permanent": True,
            "expire_time": None,
        }
        api_key.update(overrides)
        return api_key

    def preflight(self, origin=None, method="POST", headers="Authorization, Content-Type", auth="Bearer application-key"):
        extra = {}
        if origin is not None:
            extra["HTTP_ORIGIN"] = origin
        if method is not None:
            extra["HTTP_ACCESS_CONTROL_REQUEST_METHOD"] = method
        if headers is not None:
            extra["HTTP_ACCESS_CONTROL_REQUEST_HEADERS"] = headers
        if auth is not None:
            extra["HTTP_AUTHORIZATION"] = auth
        return self.factory.options("/chat/api/application/app/chat/completions", **extra)

    def run_preflight(self, request, api_key=None):
        if api_key is None:
            api_key = self.allowed_api_key()
        with patch("common.middleware.cross_domain_middleware.get_application_api_key", return_value=api_key):
            return self.middleware.process_request(request)

    def assertNoCorsAllowOrigin(self, response):
        self.assertTrue(response is None or "Access-Control-Allow-Origin" not in response)

    def test_preflight_echoes_origin_instead_of_wildcard(self):
        response = self.run_preflight(self.preflight(origin=self.origin))

        self.assertIsNotNone(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Access-Control-Allow-Origin"], self.origin)
        self.assertNotEqual(response["Access-Control-Allow-Origin"], "*")
        self.assertIn("Origin", response["Vary"])
        self.assertIn("POST", response["Access-Control-Allow-Methods"])
        allowed_headers = {h.strip().lower() for h in response["Access-Control-Allow-Headers"].split(",")}
        self.assertIn("authorization", allowed_headers)
        self.assertIn("content-type", allowed_headers)

    def test_preflight_ignores_untracked_headers(self):
        response = self.run_preflight(
            self.preflight(origin=self.origin, headers="Authorization, X-Evil-Header")
        )

        self.assertIsNotNone(response)
        allowed_headers = {h.strip().lower() for h in response["Access-Control-Allow-Headers"].split(",")}
        self.assertIn("authorization", allowed_headers)
        self.assertNotIn("x-evil-header", allowed_headers)

    def test_preflight_without_authorization_is_not_answered(self):
        response = self.middleware.process_request(self.preflight(origin=self.origin, auth=None))
        self.assertNoCorsAllowOrigin(response)

    def test_preflight_rejects_non_application_authorization(self):
        for auth in ("", "Basic dXNlcjpwYXNz", "Bearer system-api-key"):
            with self.subTest(auth=auth):
                response = self.run_preflight(self.preflight(origin=self.origin, auth=auth))
                self.assertNoCorsAllowOrigin(response)

    def test_preflight_rejects_disabled_expired_or_incomplete_api_key(self):
        cases = [
            self.allowed_api_key(is_active=False),
            self.allowed_api_key(is_permanent=False, expire_time=1),
            self.allowed_api_key(is_permanent=False, expire_time=None),
            {"allow_cross_domain": True, "cross_domain_list": [self.origin]},
            {
                "allow_cross_domain": True,
                "cross_domain_list": [self.origin],
                "is_active": True,
                "is_permanent": "yes",
                "expire_time": None,
            },
        ]
        for api_key in cases:
            with self.subTest(api_key=api_key):
                response = self.run_preflight(self.preflight(origin=self.origin), api_key=api_key)
                self.assertNoCorsAllowOrigin(response)

    def test_preflight_allows_unexpired_non_permanent_api_key(self):
        import time

        api_key = self.allowed_api_key(is_permanent=False, expire_time=time.time() + 3600)
        response = self.run_preflight(self.preflight(origin=self.origin), api_key=api_key)
        self.assertIsNotNone(response)
        self.assertEqual(response["Access-Control-Allow-Origin"], self.origin)

    def test_preflight_rejects_unlisted_origin_even_with_valid_key(self):
        api_key = self.allowed_api_key(cross_domain_list=["https://other.example.com"])
        response = self.run_preflight(self.preflight(origin=self.origin), api_key=api_key)
        self.assertNoCorsAllowOrigin(response)

    def test_preflight_rejects_invalid_cross_domain_list_entries_for_origin(self):
        api_key = self.allowed_api_key(cross_domain_list=["javascript:alert(1)"])
        response = self.run_preflight(self.preflight(origin=self.origin), api_key=api_key)
        self.assertNoCorsAllowOrigin(response)

    def test_options_without_cors_preflight_headers_is_not_answered_with_wildcard(self):
        for request in (
            self.factory.options("/chat/api/application/app/chat/completions"),
            self.preflight(origin=None),
            self.preflight(origin=self.origin, method=None),
        ):
            with self.subTest(request=request):
                response = self.middleware.process_request(request)
                if response is not None:
                    self.assertNotEqual(response.get("Access-Control-Allow-Origin"), "*")

    def test_invalid_or_null_origin_is_not_echoed(self):
        for origin in (
            "null",
            "javascript:alert(1)",
            "https://evil.example.com/path",
            "https://a.example.com\r\nX-Injected: 1",
        ):
            with self.subTest(origin=origin):
                response = self.run_preflight(self.preflight(origin=origin))
                self.assertNoCorsAllowOrigin(response)

    def test_disallowed_preflight_method_is_not_answered(self):
        response = self.run_preflight(self.preflight(origin=self.origin, method="TRACE"))
        self.assertNoCorsAllowOrigin(response)

    def test_normal_requests_are_not_short_circuited(self):
        request = self.factory.get("/chat/api/application/app/chat/completions", HTTP_ORIGIN=self.origin)
        self.assertIsNone(self.middleware.process_request(request))

    def api_key_response(self, api_key=None, origin=None, auth="Bearer application-key"):
        request = self.factory.get(
            "/chat/api/application/app/chat/completions",
            HTTP_AUTHORIZATION=auth,
            HTTP_ORIGIN=origin or self.origin,
        )
        response = HttpResponse("ok")
        if api_key is None:
            api_key = self.allowed_api_key()
        with patch("common.middleware.cross_domain_middleware.get_application_api_key", return_value=api_key):
            return self.middleware.process_response(request, response)

    def test_response_echoes_origin_when_api_key_allows_listed_origin(self):
        response = self.api_key_response()
        self.assertEqual(response["Access-Control-Allow-Origin"], self.origin)
        self.assertIn("Origin", response["Vary"])
        self.assertIn("POST", response["Access-Control-Allow-Methods"])
        self.assertIn("Authorization", response["Access-Control-Allow-Headers"])

    def test_response_rejects_unlisted_origin_without_cors_headers(self):
        response = self.api_key_response(origin="https://evil.example.com")
        self.assertNotIn("Access-Control-Allow-Origin", response)
        self.assertNotIn("Access-Control-Allow-Methods", response)
        self.assertNotIn("Access-Control-Allow-Headers", response)

    def test_response_does_not_enable_cors_when_key_disallows_cross_domain(self):
        response = self.api_key_response(api_key=self.allowed_api_key(allow_cross_domain=False))
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_response_rejects_inactive_or_expired_key(self):
        cases = [
            self.allowed_api_key(is_active=False),
            self.allowed_api_key(is_permanent=False, expire_time=1),
            {"allow_cross_domain": True, "cross_domain_list": [self.origin]},
        ]
        for api_key in cases:
            with self.subTest(api_key=api_key):
                response = self.api_key_response(api_key=api_key)
                self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_response_allows_any_origin_by_echoing_valid_origin_when_list_is_empty(self):
        response = self.api_key_response(api_key=self.allowed_api_key(cross_domain_list=[]))
        self.assertEqual(response["Access-Control-Allow-Origin"], self.origin)
        self.assertNotEqual(response["Access-Control-Allow-Origin"], "*")
        self.assertIn("Origin", response["Vary"])

    def test_response_skips_invalid_origin(self):
        response = self.api_key_response(origin="null")
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_response_handles_missing_or_disabled_api_key_gracefully(self):
        request = self.factory.get(
            "/chat/api/application/app/chat/completions",
            HTTP_AUTHORIZATION="Bearer application-missing",
            HTTP_ORIGIN=self.origin,
        )
        response = HttpResponse("ok")
        with patch(
            "common.middleware.cross_domain_middleware.get_application_api_key",
            return_value={
                "allow_cross_domain": False,
                "cross_domain_list": [],
                "is_active": False,
                "is_permanent": False,
                "expire_time": None,
            },
        ):
            self.middleware.process_response(request, response)
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_response_skips_when_cache_lookup_raises(self):
        request = self.factory.get(
            "/chat/api/application/app/chat/completions",
            HTTP_AUTHORIZATION="Bearer application-key",
            HTTP_ORIGIN=self.origin,
        )
        response = HttpResponse("ok")
        with patch(
            "common.middleware.cross_domain_middleware.get_application_api_key",
            side_effect=RuntimeError("cache unavailable"),
        ):
            self.middleware.process_response(request, response)
        self.assertNotIn("Access-Control-Allow-Origin", response)
