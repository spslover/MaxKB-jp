# coding=utf-8
"""
@project: MaxKB
@Author：虎虎
@file： cross_domain_middleware.py
@date：2024/5/8 13:36
@desc:
"""

import re

from django.http import HttpResponse
from django.utils.cache import patch_vary_headers
from django.utils.deprecation import MiddlewareMixin

from common.cache_data.application_api_key_cache import get_application_api_key

ALLOWED_CORS_METHODS = ("GET", "POST", "DELETE", "PUT")
ALLOWED_CORS_HEADERS = (
    "Origin",
    "X-Requested-With",
    "Content-Type",
    "Accept",
    "Authorization",
    "token",
)
_ALLOWED_HEADER_MAP = {header.lower(): header for header in ALLOWED_CORS_HEADERS}
_ORIGIN_PATTERN = re.compile(r"^https?://(?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*|\[[0-9A-Fa-f:]+\])(?::\d{1,5})?$")


def normalize_origin(origin):
    if not isinstance(origin, str):
        return None
    origin = origin.strip()
    if not _ORIGIN_PATTERN.fullmatch(origin):
        return None
    return origin


class CrossDomainMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if request.method != "OPTIONS":
            return None
        origin = normalize_origin(request.META.get("HTTP_ORIGIN"))
        requested_method = (request.META.get("HTTP_ACCESS_CONTROL_REQUEST_METHOD") or "").strip().upper()
        if origin is None or requested_method not in ALLOWED_CORS_METHODS:
            return None
        requested_headers = request.META.get("HTTP_ACCESS_CONTROL_REQUEST_HEADERS") or ""
        allowed_headers = []
        for header in requested_headers.split(","):
            canonical = _ALLOWED_HEADER_MAP.get(header.strip().lower())
            if canonical and canonical not in allowed_headers:
                allowed_headers.append(canonical)
        if not allowed_headers:
            allowed_headers = list(ALLOWED_CORS_HEADERS)
        response = HttpResponse(status=200)
        response["Access-Control-Allow-Origin"] = origin
        response["Access-Control-Allow-Methods"] = requested_method
        response["Access-Control-Allow-Headers"] = ",".join(allowed_headers)
        patch_vary_headers(response, ("Origin",))
        return response

    def process_response(self, request, response):
        auth = request.META.get("HTTP_AUTHORIZATION")
        origin = normalize_origin(request.META.get("HTTP_ORIGIN"))
        if not auth or origin is None:
            return response
        if not any(str(auth).startswith(prefix) for prefix in ("Bearer application-", "Bearer agent-")):
            return response
        try:
            application_api_key = get_application_api_key(str(auth), True)
        except Exception:
            return response
        if not isinstance(application_api_key, dict) or not application_api_key.get("allow_cross_domain", False):
            return response
        cross_domain_list = application_api_key.get("cross_domain_list") or []
        if cross_domain_list:
            allowed_origins = {
                normalized or str(value).strip().rstrip("/")
                for value in cross_domain_list
                if (normalized := normalize_origin(value)) or isinstance(value, str)
            }
            if origin not in allowed_origins:
                return response
        response["Access-Control-Allow-Methods"] = ",".join(ALLOWED_CORS_METHODS)
        response["Access-Control-Allow-Headers"] = ",".join(ALLOWED_CORS_HEADERS)
        response["Access-Control-Allow-Origin"] = origin
        patch_vary_headers(response, ("Origin",))
        return response
