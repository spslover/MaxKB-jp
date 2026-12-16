import importlib
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from ops.celery import resolve_worker_concurrency
from ops.celery.hmac_signed_serializer import get_hmac_secret_keys, secure_dumps, secure_loads
from ops.celery.logger import CeleryLoggerConsumer

heartbeat_module = importlib.import_module("ops.celery.heartbeat")


class HmacSerializerRotationTests(SimpleTestCase):
    def test_previous_key_verifies_old_messages_and_new_key_signs(self):
        old_key = "old-hmac-secret"
        new_key = "new-hmac-secret"
        env = {
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEY": old_key,
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEYS": "",
            "MAXKB_HMAC_SIGNED_SERIALIZER_PREVIOUS_KEYS": "",
            "MAXKB_SECRET_KEY": "fallback-secret",
        }
        with patch.dict(os.environ, env, clear=False):
            serialized = secure_dumps({"task": "embedding", "id": 1})
            self.assertEqual(secure_loads(serialized), {"task": "embedding", "id": 1})

        rotated = {
            **env,
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEY": new_key,
            "MAXKB_HMAC_SIGNED_SERIALIZER_PREVIOUS_KEYS": old_key,
        }
        with patch.dict(os.environ, rotated, clear=False):
            self.assertEqual(secure_loads(serialized), {"task": "embedding", "id": 1})
            new_serialized = secure_dumps({"task": "retry"})
            self.assertEqual(get_hmac_secret_keys(), [new_key, old_key])
            self.assertEqual(secure_loads(new_serialized), {"task": "retry"})
            tampered = bytearray(new_serialized)
            tampered[-1] ^= 1
            with self.assertRaises(ValueError):
                secure_loads(bytes(tampered))

        retired = {
            **env,
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEY": new_key,
            "MAXKB_HMAC_SIGNED_SERIALIZER_PREVIOUS_KEYS": "",
        }
        with patch.dict(os.environ, retired, clear=False):
            with self.assertRaises(ValueError):
                secure_loads(serialized)

    def test_missing_hmac_secret_fails_closed_instead_of_ephemeral_fallback(self):
        from django.conf import settings

        env = {
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEY": "",
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEYS": "",
            "MAXKB_HMAC_SIGNED_SERIALIZER_PREVIOUS_KEYS": "",
            "MAXKB_SECRET_KEY": "",
        }
        with (
            patch.dict(os.environ, env, clear=False),
            patch.object(settings, "SECRET_KEY", ""),
            patch.dict(sys.modules, {"xpack": None}),
        ):
            with self.assertRaises(RuntimeError):
                get_hmac_secret_keys()
            with self.assertRaises(RuntimeError):
                secure_dumps({"task": "x"})

    def test_multiple_secret_keys_preserve_order_and_deduplicate(self):
        env = {
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEY": "",
            "MAXKB_HMAC_SIGNED_SERIALIZER_SECRET_KEYS": "key-a, key-b,key-a",
            "MAXKB_HMAC_SIGNED_SERIALIZER_PREVIOUS_KEYS": "key-c,key-b",
        }
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(get_hmac_secret_keys(), ["key-a", "key-b", "key-c"])


class CeleryOperationsTests(SimpleTestCase):
    def test_worker_concurrency_env_is_validated(self):
        self.assertEqual(resolve_worker_concurrency({}), 5)
        self.assertEqual(resolve_worker_concurrency({"MAXKB_CELERY_WORKER_CONCURRENCY": "8"}), 8)
        for invalid in ("0", "-2", "abc", "2000", " "):
            with self.subTest(invalid=invalid):
                self.assertEqual(resolve_worker_concurrency({"MAXKB_CELERY_WORKER_CONCURRENCY": invalid}), 5)

    def test_invalid_worker_concurrency_is_logged(self):
        with patch("ops.celery.maxkb_logger") as logger:
            self.assertEqual(resolve_worker_concurrency({"MAXKB_CELERY_WORKER_CONCURRENCY": "abc"}), 5)
            self.assertEqual(resolve_worker_concurrency({"MAXKB_CELERY_WORKER_CONCURRENCY": "0"}), 5)
            self.assertEqual(resolve_worker_concurrency({"MAXKB_CELERY_WORKER_CONCURRENCY": "2000"}), 5)
        self.assertEqual(logger.warning.call_count, 3)

    def test_heartbeat_sanitizes_worker_name_against_path_traversal(self):
        sender = SimpleNamespace(eventer=SimpleNamespace(hostname="../../evil@host"))
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            heartbeat_dir = base / "hb"
            heartbeat_dir.mkdir()
            with patch.dict(os.environ, {"MAXKB_WORKER_HEARTBEAT_DIR": str(heartbeat_dir)}):
                heartbeat_module.heartbeat(sender)
            created = [path for path in base.rglob("*") if path.is_file()]
            self.assertEqual(len(created), 1)
            self.assertEqual(created[0].parent, heartbeat_dir)
            self.assertNotIn("/", created[0].name)
            self.assertNotIn("\\", created[0].name)

    def test_heartbeat_files_use_configured_directory(self):
        sender = SimpleNamespace(eventer=SimpleNamespace(hostname="worker1@example"))
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"MAXKB_WORKER_HEARTBEAT_DIR": directory}):
                heartbeat_module.heartbeat(sender)
                heartbeat_module.worker_ready(sender)
                base = Path(directory)
                self.assertTrue((base / "worker_heartbeat_worker1").exists())
                self.assertTrue((base / "worker_ready_worker1").exists())
                heartbeat_module.worker_shutdown(sender)
                self.assertFalse((base / "worker_heartbeat_worker1").exists())
                self.assertFalse((base / "worker_ready_worker1").exists())

    def test_celery_log_consumer_rejects_pickle(self):
        consumer = CeleryLoggerConsumer.__new__(CeleryLoggerConsumer)
        consumer.connection = MagicMock()
        fake_consumer_cls = MagicMock()
        consumer.get_consumers(fake_consumer_cls, None)
        self.assertEqual(fake_consumer_cls.call_args.kwargs["accept"], ["json"])
