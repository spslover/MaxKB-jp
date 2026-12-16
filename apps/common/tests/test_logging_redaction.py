import logging

from django.test import SimpleTestCase

from common.utils.logger import SensitiveDataFilter, redact_sensitive_text


class SensitiveDataFilterTests(SimpleTestCase):
    def test_redacts_common_credential_patterns(self):
        cases = [
            ("Authorization: Bearer abcdefghijklmnop", "Authorization: Bearer ***", "abcdefghijklmnop"),
            ("Authorization: Basic dXNlcjpwYXNz", "Authorization: Basic ***", "dXNlcjpwYXNz"),
            ('{"password": "s3cr3t-value", "name": "demo"}', '"password": "***"', "s3cr3t-value"),
            ("api_key=my-secret-api-key&page=1", "api_key=***&page=1", "my-secret-api-key"),
            ("redis://:redis-secret@127.0.0.1:6379/0", "redis://:***@127.0.0.1:6379/0", "redis-secret"),
            ("postgres://user:db-pass@db:5432/maxkb", "postgres://user:***@db:5432/maxkb", "db-pass"),
            (
                "Bearer eyJhbGciOiJIUzI1NiJ9.payload.signature1234567890",
                "Bearer ***",
                "signature1234567890",
            ),
            ("using key sk-1234567890abcdefghijklmnop", "using key ***", "sk-1234567890abcdefghijklmnop"),
        ]
        for raw, expected, secret in cases:
            with self.subTest(raw=raw):
                redacted = redact_sensitive_text(raw)
                self.assertIn(expected, redacted)
                self.assertNotIn(secret, redacted)

    def test_leaves_non_sensitive_messages_untouched(self):
        message = "AI chat node token statistics failed: connection reset"
        self.assertEqual(redact_sensitive_text(message), message)

    def test_filter_redacts_message_format_arguments(self):
        record = logging.LogRecord(
            "max_kb",
            logging.ERROR,
            __file__,
            1,
            "login failed user=%s payload=%s",
            ("alice", '{"password": "top-secret", "api_key": "key-123456"}'),
            None,
        )
        self.assertTrue(SensitiveDataFilter().filter(record))
        message = record.getMessage()
        self.assertNotIn("top-secret", message)
        self.assertNotIn("key-123456", message)
        self.assertIn("alice", message)

    def test_filter_redacts_mapping_arguments(self):
        record = logging.LogRecord(
            "max_kb",
            logging.INFO,
            __file__,
            1,
            "request %(username)s config=%(config)s",
            {"username": "bob", "config": {"api_key": "secret-key", "model": "gpt"}},
            None,
        )
        SensitiveDataFilter().filter(record)
        message = record.getMessage()
        self.assertIn("bob", message)
        self.assertIn("gpt", message)
        self.assertNotIn("secret-key", message)
