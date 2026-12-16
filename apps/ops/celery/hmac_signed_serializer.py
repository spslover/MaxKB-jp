import hashlib
import hmac
import logging
import os
import pickle

import uuid_utils.compat as uuid
from kombu.serialization import register

_ephemeral_fallback_key = None
_logger = logging.getLogger("max_kb")


def _split_env_keys(name):
    raw = os.environ.get(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def get_hmac_secret_keys():
    """Return signing/verification keys in priority order (newest key signs)."""
    keys = []
    for env_name in (
        "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEY",
        "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEYS",
        "MAXKB_HMAC_SIGNED_SERIALIZER_PREVIOUS_KEYS",
    ):
        keys.extend(_split_env_keys(env_name))
    if keys:
        return list(dict.fromkeys(keys))

    try:
        from xpack import get_md5

        xpack_key = get_md5()
        if xpack_key:
            return [str(xpack_key)]
    except ImportError:
        pass

    secret_key = os.environ.get("MAXKB_SECRET_KEY", "").strip()
    if not secret_key:
        try:
            from django.conf import settings

            if settings.configured and getattr(settings, "SECRET_KEY", ""):
                secret_key = str(settings.SECRET_KEY).strip()
        except Exception:
            pass
    if secret_key:
        return [secret_key]

    global _ephemeral_fallback_key
    if _ephemeral_fallback_key is None:
        _ephemeral_fallback_key = str(uuid.uuid7())
        _logger.warning("HMAC serializer secret is not configured; using a process-local fallback key")
    return [_ephemeral_fallback_key]


def secure_dumps(obj):
    data = pickle.dumps(obj)
    key = get_hmac_secret_keys()[0].encode()
    signature = hmac.new(key, data, hashlib.sha256).digest()
    return signature + data


def secure_loads(signed_data):
    if len(signed_data) < 32:
        raise ValueError("Invalid signed data packet")
    signature = signed_data[:32]
    payload = signed_data[32:]
    for key in get_hmac_secret_keys():
        expected_signature = hmac.new(key.encode(), payload, hashlib.sha256).digest()
        if hmac.compare_digest(signature, expected_signature):
            return pickle.loads(payload)
    raise ValueError("Security Alert: Task signature mismatch! Potential tampering detected.")


def register_hmac_signed_serializer():
    register(
        "hmac_signed_serializer",
        secure_dumps,
        secure_loads,
        content_type="application/x-python-hmac-signed-serialize",
        content_encoding="binary",
    )
