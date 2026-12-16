# coding=utf-8
"""
@project: MaxKB
@Author：虎
@file： application_api_key_cache.py
@date：2024/7/25 11:30
@desc:
"""

import time

from django.core.cache import cache
from django.db.models import QuerySet

from application.models import ApplicationApiKey
from common.constants.cache_version import Cache_Version
from common.utils.cache_util import get_cache


def normalize_application_api_key(secret_key) -> str:
    if not isinstance(secret_key, str):
        return ""
    key = secret_key.strip()
    if key.startswith("Bearer "):
        key = key[len("Bearer ") :].strip()
    return key


@get_cache(
    cache_key=Cache_Version.APPLICATION_API_KEY.get_key_func(),
    use_get_data=lambda secret_key, use_get_data: use_get_data,
    version=Cache_Version.APPLICATION_API_KEY.get_version(),
)
def get_application_api_key(secret_key, use_get_data):
    normalized_secret_key = normalize_application_api_key(secret_key)
    application_api_key = (
        QuerySet(ApplicationApiKey).filter(secret_key=normalized_secret_key).first()
        if normalized_secret_key
        else None
    )
    if application_api_key is None:
        return {
            "allow_cross_domain": False,
            "cross_domain_list": [],
            "is_active": False,
            "is_permanent": False,
            "expire_time": None,
        }
    expire_time = application_api_key.expire_time
    return {
        "allow_cross_domain": bool(application_api_key.allow_cross_domain),
        "cross_domain_list": list(application_api_key.cross_domain_list or []),
        "is_active": bool(application_api_key.is_active),
        "is_permanent": bool(application_api_key.is_permanent),
        "expire_time": expire_time.timestamp() if expire_time is not None else None,
    }


def is_application_api_key_valid(application_api_key, now=None) -> bool:
    if not isinstance(application_api_key, dict):
        return False
    if application_api_key.get("is_active") is not True:
        return False
    is_permanent = application_api_key.get("is_permanent")
    if not isinstance(is_permanent, bool):
        return False
    if is_permanent:
        return True
    expire_time = application_api_key.get("expire_time")
    if expire_time is None or isinstance(expire_time, bool):
        return False
    try:
        expire_timestamp = float(expire_time)
    except (TypeError, ValueError):
        return False
    current = time.time() if now is None else now
    return expire_timestamp > current


def del_application_api_key(secret_key):
    cache.delete(
        Cache_Version.APPLICATION_API_KEY.get_key(secret_key=secret_key, use_get_data=True),
        version=Cache_Version.APPLICATION_API_KEY.get_version(),
    )
