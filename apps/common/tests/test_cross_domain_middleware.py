from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from common.middleware.cross_domain_middleware import CrossDomainMiddleware


class CrossDomainMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.middleware = CrossDomainMiddleware(lambda request: HttpResponse())
        self.factory = RequestFactory()
        self.origin = "https://client.example.com"

    def preflight(self, origin=None, method="POST", headers="Authorization, Content-Type"):
        extra = {}
        if origin is not None:
            extra["HTTP_ORIGIN"] = origin
        if method is not None:
            extra["HTTP_ACCESS_CONTROL_REQUEST_METHOD"] = method
        if headers is not None:
            extra["HTTP_ACCESS_CONTROL_REQUEST_HEADERS"] = headers
        return self.factory.options("/chat/api/application/app/chat/completions", **extra)

    def test_preflight_echoes_origin_instead_of_wildcard(self):
        response = self.middleware.process_request(self.preflight(origin=self.origin))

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
        response = self.middleware.process_request(
            self.preflight(origin=self.origin, headers="Authorization, X-Evil-Header")
        )

        self.assertIsNotNone(response)
        allowed_headers = {h.strip().lower() for h in response["Access-Control-Allow-Headers"].split(",")}
        self.assertIn("authorization", allowed_headers)
        self.assertNotIn("x-evil-header", allowed_headers)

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
                response = self.middleware.process_request(self.preflight(origin=origin))
                self.assertTrue(response is None or "Access-Control-Allow-Origin" not in response)

    def test_disallowed_preflight_method_is_not_answered(self):
        response = self.middleware.process_request(self.preflight(origin=self.origin, method="TRACE"))
        self.assertTrue(response is None or "Access-Control-Allow-Origin" not in response)

    def test_normal_requests_are_not_short_circuited(self):
        request = self.factory.get("/chat/api/application/app/chat/completions", HTTP_ORIGIN=self.origin)
        self.assertIsNone(self.middleware.process_request(request))

    def api_key_response(
        self, allow_cross_domain=True, cross_domain_list=None, origin=None, auth="Bearer application-key"
    ):
        if cross_domain_list is None:
            cross_domain_list = [self.origin]
        request = self.factory.get(
            "/chat/api/application/app/chat/completions",
            HTTP_AUTHORIZATION=auth,
            HTTP_ORIGIN=origin or self.origin,
        )
        response = HttpResponse("ok")
        api_key = {"allow_cross_domain": allow_cross_domain, "cross_domain_list": cross_domain_list}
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
        response = self.api_key_response(allow_cross_domain=False)
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_response_allows_any_origin_by_echoing_valid_origin_when_list_is_empty(self):
        response = self.api_key_response(cross_domain_list=[])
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
            return_value={"allow_cross_domain": False, "cross_domain_list": []},
        ):
            self.middleware.process_response(request, response)
        self.assertNotIn("Access-Control-Allow-Origin", response)
