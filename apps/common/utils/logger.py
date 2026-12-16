from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler
import os
import logging
import re

maxkb_logger = logging.getLogger("max_kb")


class DailyTimedRotatingFileHandler(TimedRotatingFileHandler):
    def rotator(self, source, dest):
        """Override the original method to rotate the log file daily."""
        dest = self._get_rotate_dest_filename(source)
        if os.path.exists(source) and not os.path.exists(dest):
            # 存在多个服务进程时, 保证只有一个进程成功 rotate
            os.rename(source, dest)

    @staticmethod
    def _get_rotate_dest_filename(source):
        date_yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        path = [os.path.dirname(source), date_yesterday, os.path.basename(source)]
        filename = os.path.join(*path)
        os.makedirs(os.path.dirname(filename), 0o700, exist_ok=True)
        return filename


_SENSITIVE_KEY_NAMES = (
    "password",
    "passwd",
    "pwd",
    "passphrase",
    "secret",
    "client_secret",
    "token",
    "access_token",
    "refresh_token",
    "api[_-]?key",
    "secret[_-]?key",
    "access[_-]?key(?:_id)?",
    "private[_-]?key",
    "auth[_-]?token",
    "credential",
)
_SENSITIVE_KEY = "(?:" + "|".join(_SENSITIVE_KEY_NAMES) + ")"
_AUTH_HEADER_RE = re.compile(r'(?i)(\bauthorization\s*[:=]\s*)(?:(Bearer|Basic|Token)\s+)?[^\s,;}"\']+')
_BEARER_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]{8,}")
_URL_CREDENTIALS_RE = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)([^/\s:@]*):([^@/\s]+)@")
_QUOTED_SECRET_RE = re.compile(r'(?i)(["\']?' + _SENSITIVE_KEY + r'["\']?\s*[:=]\s*)(["\'])([^"\']*)(\2)')
_UNQUOTED_SECRET_RE = re.compile(r'(?i)(["\']?' + _SENSITIVE_KEY + r'["\']?\s*[:=]\s*)([^\s,;}"\'&]+)')
_COMMON_TOKEN_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"
)
_SENSITIVE_KEY_RE = re.compile(r"(?i)^" + _SENSITIVE_KEY + r"$")


def redact_sensitive_text(text):
    """Mask credentials and tokens in a log message while keeping useful context."""
    if not isinstance(text, str) or not text:
        return text
    text = _AUTH_HEADER_RE.sub(
        lambda match: f"{match.group(1)}{match.group(2) + ' ' if match.group(2) else ''}***",
        text,
    )
    text = _BEARER_RE.sub(r"\1 ***", text)
    text = _URL_CREDENTIALS_RE.sub(r"\1\2:***@", text)
    text = _QUOTED_SECRET_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}***{match.group(4)}", text)
    text = _UNQUOTED_SECRET_RE.sub(r"\1***", text)
    text = _COMMON_TOKEN_RE.sub("***", text)
    return text


def _redact_value(key, value):
    if key is not None and _SENSITIVE_KEY_RE.match(str(key)):
        return "***"
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        return {item_key: _redact_value(item_key, item_value) for item_key, item_value in value.items()}
    if isinstance(value, list):
        return [_redact_value(None, item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(None, item) for item in value)
    return value


class SensitiveDataFilter(logging.Filter):
    """Logging filter that removes plaintext credentials from messages and args."""

    def filter(self, record):
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {key: _redact_value(key, value) for key, value in record.args.items()}
            elif isinstance(record.args, tuple):
                record.args = tuple(_redact_value(None, value) for value in record.args)
        if isinstance(record.exc_text, str):
            record.exc_text = redact_sensitive_text(record.exc_text)
        return True
