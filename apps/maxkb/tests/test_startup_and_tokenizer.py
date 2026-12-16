import builtins
import importlib.util
import os
import pathlib
import tempfile
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from maxkb import conf


class TokenizerConfigTests(SimpleTestCase):
    def test_tiktoken_cache_dir_defaults_to_project_model_directory(self):
        expected = os.path.join(conf.PROJECT_DIR, "model", "tokenizer", "openai-tiktoken-cl100k-base")
        self.assertEqual(conf.Config({}).get_tiktoken_cache_dir(), expected)

    def test_tiktoken_cache_dir_can_be_configured(self):
        self.assertEqual(
            conf.Config({"TIKTOKEN_CACHE_DIR": "/custom/tiktoken"}).get_tiktoken_cache_dir(),
            "/custom/tiktoken",
        )

    def test_tokenizer_model_path_can_be_configured(self):
        expected = os.path.join(conf.PROJECT_DIR, "model", "tokenizer", "models--bert-base-cased")
        self.assertEqual(conf.Config({}).get_tokenizer_model_path(), expected)
        self.assertEqual(
            conf.Config({"TOKENIZER_MODEL_PATH": "/custom/tokenizer"}).get_tokenizer_model_path(),
            "/custom/tokenizer",
        )


class StartupEnvironmentTests(SimpleTestCase):
    def test_configure_runtime_environment_sets_default_tiktoken_cache_dir(self):
        from maxkb import startup

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TIKTOKEN_CACHE_DIR", None)
            with patch.object(startup, "CONFIG") as config:
                config.get_tiktoken_cache_dir.return_value = "/configured/tiktoken"
                startup.configure_runtime_environment()
            self.assertEqual(os.environ["TIKTOKEN_CACHE_DIR"], "/configured/tiktoken")

    def test_configure_runtime_environment_preserves_explicit_tiktoken_cache_dir(self):
        from maxkb import startup

        with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": "/explicit/tiktoken"}, clear=False):
            with patch.object(startup, "CONFIG") as config:
                startup.configure_runtime_environment()
            self.assertEqual(os.environ["TIKTOKEN_CACHE_DIR"], "/explicit/tiktoken")
            config.get_tiktoken_cache_dir.assert_not_called()

    def test_wsgi_entrypoint_does_not_patch_builtin_import(self):
        wsgi_path = pathlib.Path(__file__).resolve().parents[1] / "wsgi" / "web.py"
        original_import = builtins.__import__
        with (
            patch("django.core.wsgi.get_wsgi_application", return_value=object()),
            patch("maxkb.startup.configure_runtime_environment") as configure,
            patch("maxkb.startup.post_handler") as post_handler,
        ):
            spec = importlib.util.spec_from_file_location("maxkb_wsgi_web_startup_test", wsgi_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

        self.assertIs(builtins.__import__, original_import)
        self.assertFalse(hasattr(module, "TorchBlocker"))
        configure.assert_called_once_with()
        post_handler.assert_called_once_with()
        self.assertIsNotNone(module.application)

    def test_wsgi_entrypoint_has_no_hardcoded_tiktoken_path(self):
        wsgi_path = pathlib.Path(__file__).resolve().parents[1] / "wsgi" / "web.py"
        source = wsgi_path.read_text(encoding="utf-8")
        self.assertNotIn("/opt/maxkb-app/model/tokenizer", source)


class TokenizerManageTests(SimpleTestCase):
    def tearDown(self):
        from common.config.tokenizer_manage_config import TokenizerManage

        TokenizerManage.tokenizer = None

    def test_get_tokenizer_uses_configured_path_and_caches_instance(self):
        from common.config.tokenizer_manage_config import TokenizerManage

        raw_tokenizer = MagicMock()
        raw_tokenizer.encode.return_value = MagicMock(ids=[1, 2, 3])
        with tempfile.TemporaryDirectory() as directory:
            model_dir = pathlib.Path(directory)
            (model_dir / "refs").mkdir()
            (model_dir / "refs" / "main").write_text("snapshot-id", encoding="utf-8")
            snapshot_dir = model_dir / "snapshots" / "snapshot-id"
            snapshot_dir.mkdir(parents=True)
            (snapshot_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
            with (
                patch("common.config.tokenizer_manage_config.CONFIG") as config,
                patch("tokenizers.Tokenizer.from_file", return_value=raw_tokenizer) as from_file,
            ):
                config.get_tokenizer_model_path.return_value = directory
                TokenizerManage.tokenizer = None
                first = TokenizerManage.get_tokenizer()
                second = TokenizerManage.get_tokenizer()

        expected_path = os.path.join(directory, "snapshots", "snapshot-id", "tokenizer.json")
        from_file.assert_called_once_with(expected_path)
        self.assertEqual(first.encode("hello"), [1, 2, 3])
        self.assertEqual(second.encode("hello"), [1, 2, 3])
