import importlib.util
import os
import pathlib
import sys
import types
import unittest
from unittest import mock

from maxkb import conf


STRONG_SECRET_KEY = "test-strong-secret-key-for-validation-0123456789abcdef"
VALID_CREDENTIALS = {
    "DB_PASSWORD": "strong-db-password",
    "REDIS_PASSWORD": "strong-redis-password",
    "S3_ACCESS_KEY": "strong-s3-access-key",
    "S3_SECRET_KEY": "strong-s3-secret-key",
}


def production_config(**overrides):
    data = {
        "DEBUG": False,
        "SECRET_KEY": STRONG_SECRET_KEY,
        "ALLOWED_HOSTS": "example.com",
        **VALID_CREDENTIALS,
    }
    data.update(overrides)
    return conf.Config(data)


class EnvIsolatedTestCase(unittest.TestCase):
    def setUp(self):
        self._secret_key = os.environ.pop("MAXKB_SECRET_KEY", None)

    def tearDown(self):
        if self._secret_key is not None:
            os.environ["MAXKB_SECRET_KEY"] = self._secret_key
        else:
            os.environ.pop("MAXKB_SECRET_KEY", None)


class DebugFlagTests(EnvIsolatedTestCase):
    def test_debug_defaults_to_false(self):
        self.assertFalse(conf.Config().get_debug())

    def test_debug_parses_false_string(self):
        self.assertFalse(conf.Config({"DEBUG": "false"}).get_debug())

    def test_debug_parses_true_string(self):
        self.assertTrue(conf.Config({"DEBUG": "true"}).get_debug())


class SecretKeyTests(EnvIsolatedTestCase):
    def test_configured_secret_key_is_used(self):
        self.assertEqual(production_config().get_secret_key(), STRONG_SECRET_KEY)

    def test_missing_secret_key_is_rejected_in_production(self):
        with self.assertRaises(conf.ConfigValidationError):
            production_config(SECRET_KEY="").get_secret_key()

    def test_legacy_default_secret_key_is_rejected_in_production(self):
        with self.assertRaises(conf.ConfigValidationError):
            production_config(SECRET_KEY=conf.LEGACY_INSECURE_SECRET_KEY).get_secret_key()

    def test_debug_generates_stable_ephemeral_secret_key(self):
        config = conf.Config({"DEBUG": True})
        with self.assertLogs("maxkb.conf", level="WARNING"):
            first = config.get_secret_key()
        second = config.get_secret_key()
        self.assertTrue(first)
        self.assertNotEqual(first, conf.LEGACY_INSECURE_SECRET_KEY)
        self.assertEqual(first, second)


class AllowedHostsTests(EnvIsolatedTestCase):
    def test_default_allowed_hosts_restrict_to_localhost(self):
        self.assertEqual(conf.Config().get_allowed_hosts(), ["localhost", "127.0.0.1", "[::1]"])

    def test_allowed_hosts_parses_comma_separated_values(self):
        config = conf.Config({"ALLOWED_HOSTS": "example.com, api.example.com ,"})
        self.assertEqual(config.get_allowed_hosts(), ["example.com", "api.example.com"])

    def test_allowed_hosts_accepts_list_from_yaml(self):
        self.assertEqual(conf.Config({"ALLOWED_HOSTS": ["example.com"]}).get_allowed_hosts(), ["example.com"])


class DefaultCredentialTests(EnvIsolatedTestCase):
    def test_default_credentials_are_not_hardcoded(self):
        for key, insecure in conf.INSECURE_CREDENTIAL_DEFAULTS.items():
            with self.subTest(key=key):
                self.assertNotEqual(conf.Config.defaults.get(key), insecure)
                self.assertEqual(conf.ConfigManager().config.get(key), "")


class StartupValidationTests(EnvIsolatedTestCase):
    def test_valid_production_configuration_passes(self):
        production_config().validate_security()

    def test_validation_rejects_missing_secret_key_in_production(self):
        with self.assertRaises(conf.ConfigValidationError):
            production_config(SECRET_KEY="").validate_security()

    def test_validation_rejects_wildcard_allowed_hosts_in_production(self):
        with self.assertRaisesRegex(conf.ConfigValidationError, "ALLOWED_HOSTS"):
            production_config(ALLOWED_HOSTS="*").validate_security()

    def test_validation_rejects_legacy_default_credentials_in_production(self):
        for key, value in conf.INSECURE_CREDENTIAL_DEFAULTS.items():
            with self.subTest(key=key):
                with self.assertRaisesRegex(conf.ConfigValidationError, key):
                    production_config(**{key: value}).validate_security()

    def test_validation_rejects_empty_credentials_in_production(self):
        for key in ("DB_PASSWORD", "REDIS_PASSWORD", "S3_ACCESS_KEY", "S3_SECRET_KEY"):
            with self.subTest(key=key):
                with self.assertRaisesRegex(conf.ConfigValidationError, key):
                    production_config(**{key: ""}).validate_security()

    def test_validation_allows_debug_with_local_defaults(self):
        with self.assertLogs("maxkb.conf", level="WARNING"):
            conf.Config({"DEBUG": True}).validate_security()


APPS_DIR = pathlib.Path(__file__).resolve().parents[2]
LOCAL_MODEL_SETTINGS_PATH = APPS_DIR / "maxkb" / "settings" / "base" / "model.py"


def production_local_model_config(**overrides):
    data = {
        **conf.Config.defaults,
        "DEBUG": False,
        "SECRET_KEY": STRONG_SECRET_KEY,
        "ALLOWED_HOSTS": "example.com",
        **VALID_CREDENTIALS,
    }
    data.update(overrides)
    return conf.Config(data)


def load_local_model_settings(config):
    fake_modules = {}
    for name in ("maxkb", "maxkb.settings", "maxkb.settings.base"):
        package = types.ModuleType(name)
        package.__path__ = []
        fake_modules[name] = package
    const_module = types.ModuleType("maxkb.const")
    const_module.CONFIG = config
    const_module.PROJECT_DIR = str(APPS_DIR.parent)
    fake_modules["maxkb.const"] = const_module
    translation = types.ModuleType("django.utils.translation")
    translation.gettext_lazy = lambda value: value
    fake_modules["django"] = types.ModuleType("django")
    fake_modules["django.utils"] = types.ModuleType("django.utils")
    fake_modules["django.utils.translation"] = translation
    locale_helper_module = types.ModuleType("common.locale.config_helper")

    class LocaleConfigHelper:
        @staticmethod
        def get_languages(current_config, project_dir):
            return [("en-US", "English")]

    locale_helper_module.LocaleConfigHelper = LocaleConfigHelper
    fake_modules["common"] = types.ModuleType("common")
    fake_modules["common.locale"] = types.ModuleType("common.locale")
    fake_modules["common.locale.config_helper"] = locale_helper_module
    with mock.patch.dict(sys.modules, fake_modules):
        spec = importlib.util.spec_from_file_location("maxkb.settings.base.model", LOCAL_MODEL_SETTINGS_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


class LocalModelSettingsTests(EnvIsolatedTestCase):
    def test_configured_secret_key_and_allowed_hosts_are_applied(self):
        module = load_local_model_settings(production_local_model_config(ALLOWED_HOSTS="local.example.com, 127.0.0.1"))
        self.assertEqual(module.SECRET_KEY, STRONG_SECRET_KEY)
        self.assertEqual(module.ALLOWED_HOSTS, ["local.example.com", "127.0.0.1"])
        self.assertFalse(module.DEBUG)

    def test_missing_secret_key_aborts_local_model_settings_load(self):
        with self.assertRaises(conf.ConfigValidationError):
            load_local_model_settings(production_local_model_config(SECRET_KEY=""))

    def test_legacy_secret_key_aborts_local_model_settings_load(self):
        with self.assertRaises(conf.ConfigValidationError):
            load_local_model_settings(production_local_model_config(SECRET_KEY=conf.LEGACY_INSECURE_SECRET_KEY))

    def test_wildcard_allowed_hosts_aborts_local_model_settings_load(self):
        with self.assertRaisesRegex(conf.ConfigValidationError, "ALLOWED_HOSTS"):
            load_local_model_settings(production_local_model_config(ALLOWED_HOSTS="*"))

    def test_debug_uses_safe_defaults(self):
        config = conf.Config({**conf.Config.defaults, "DEBUG": "true"})
        with self.assertLogs("maxkb.conf", level="WARNING"):
            module = load_local_model_settings(config)
        self.assertTrue(module.SECRET_KEY)
        self.assertNotEqual(module.SECRET_KEY, conf.LEGACY_INSECURE_SECRET_KEY)
        self.assertEqual(module.ALLOWED_HOSTS, ["localhost", "127.0.0.1", "[::1]"])
