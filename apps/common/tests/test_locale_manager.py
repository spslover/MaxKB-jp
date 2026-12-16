import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from common.locale.cache import get_locale_cache
from common.locale.config_helper import LocaleConfigHelper
from common.locale.manager import LocaleManager, is_valid_locale_name

MINIMAL_PO = """msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\n"
"Language: ja_JP\n"
"Plural-Forms: nplurals=1; plural=0;\n"

msgid "Hello"
msgstr "こんにちは"
""".encode("utf-8")


class LocaleConfigHelperTests(SimpleTestCase):
    def tearDown(self):
        get_locale_cache().invalidate()

    def test_scan_registers_japanese_locale_with_display_name(self):
        languages = {}
        with tempfile.TemporaryDirectory() as directory:
            for name in ("ja_JP", "zh_CN", ".hidden"):
                (Path(directory) / name).mkdir()
            LocaleConfigHelper._scan_locale_directory(
                directory,
                languages,
                LocaleConfigHelper.STANDARD_LANGUAGE_NAMES,
                {"ja-JP": "日本語 (日本)"},
            )
        self.assertEqual(languages["ja-JP"], "日本語 (日本)")
        self.assertEqual(languages["ja"], "日本語 (日本)")
        self.assertEqual(languages["zh-CN"], "中文简体")
        self.assertNotIn(".hidden", languages)

    def test_resolve_language_code_accepts_case_and_region_variants(self):
        languages = [("en-US", "English"), ("ja-JP", "日本語"), ("zh-CN", "中文简体")]
        self.assertEqual(LocaleConfigHelper.resolve_language_code("ja_jp", languages), "ja-JP")
        self.assertEqual(LocaleConfigHelper.resolve_language_code("JA-jp", languages), "ja-JP")
        self.assertEqual(LocaleConfigHelper.resolve_language_code("ja", languages), "ja-JP")
        self.assertIsNone(LocaleConfigHelper.resolve_language_code("ko-KR", languages))
        self.assertIsNone(LocaleConfigHelper.resolve_language_code("", languages))

    @patch("common.locale.manager.deploy_external_locales", return_value=False)
    def test_get_languages_detects_japanese_from_project_directory(self, _deploy):
        get_locale_cache().invalidate()
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "apps" / "locales" / "ja_JP").mkdir(parents=True)
            languages = LocaleConfigHelper.get_languages(SimpleNamespace(get=lambda _key, default="": ""), directory)
        codes = dict(languages)
        self.assertEqual(codes["ja-JP"], "日本語")
        self.assertEqual(codes["ja"], "日本語")


class LocaleManagerDeployTests(SimpleTestCase):
    def make_manager(self, external_dir, workspace):
        manager = LocaleManager(external_locale_path=str(external_dir))
        manager.internal_locales_dir = str(workspace / "apps" / "locales")
        manager.static_locales_dirs = [
            str(workspace / "static" / "admin" / "locales"),
            str(workspace / "static" / "chat" / "locales"),
        ]
        return manager

    def test_deploy_folder_pack_writes_po_mo_json_index_and_chat_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "external"
            locale_dir = external / "ja-JP" / "LC_MESSAGES"
            locale_dir.mkdir(parents=True)
            (locale_dir / "django.po").write_bytes(MINIMAL_PO)
            (external / "ja-JP" / "ja-JP.json").write_text(
                '{"lang": "日本語", "common": {"title": "タイトル"}}', encoding="utf-8"
            )
            manager = self.make_manager(external, root / "workspace")
            with patch.object(manager, "_reload_django_mo"):
                self.assertTrue(manager.deploy_all())

            workspace = root / "workspace"
            po_path = workspace / "apps" / "locales" / "ja_JP" / "LC_MESSAGES" / "django.po"
            self.assertTrue(po_path.exists())
            self.assertTrue(po_path.with_suffix(".mo").exists())
            for static_name in ("admin", "chat"):
                json_path = workspace / "static" / static_name / "locales" / "ja-JP.json"
                index_path = workspace / "static" / static_name / "locales" / "index.json"
                self.assertTrue(json_path.exists())
                self.assertIn('"ja-JP"', index_path.read_text(encoding="utf-8"))

    def test_locale_name_validation_uses_fullmatch_and_length_limit(self):
        for name in ("ja-JP", "zh_CN", "zh-Hant", "en"):
            with self.subTest(name=name):
                self.assertTrue(is_valid_locale_name(name))
        for name in ("ja-JP\n", "ja-JP\r", "ja-JP ", " ../evil", "x" * 65, "", None, 123):
            with self.subTest(name=name):
                self.assertFalse(is_valid_locale_name(name))

    def test_deploy_rejects_json_without_lang_and_oversized_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "external"
            no_lang_dir = external / "de-DE"
            no_lang_dir.mkdir(parents=True)
            (no_lang_dir / "django.po").write_bytes(MINIMAL_PO)
            (no_lang_dir / "de-DE.json").write_text('{"common": {"title": "Titel"}}', encoding="utf-8")
            with zipfile.ZipFile(external / "fr-FR.zip", "w") as archive:
                archive.writestr("django.po", MINIMAL_PO)
                archive.writestr("fr-FR.json", '{"lang": "Français"}')
            manager = self.make_manager(external, root / "workspace")
            with patch.object(manager, "_reload_django_mo"), patch("common.locale.manager.MAX_LOCALE_FILE_SIZE", 64):
                self.assertFalse(manager.deploy_all())
            static_dir = root / "workspace" / "static" / "admin" / "locales"
            self.assertFalse((static_dir / "de-DE.json").exists())
            self.assertFalse((static_dir / "fr-FR.json").exists())

    def test_deploy_zip_pack_and_reject_invalid_packages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "external"
            external.mkdir()
            with zipfile.ZipFile(external / "ja-JP.zip", "w") as archive:
                archive.writestr("django.po", MINIMAL_PO)
                archive.writestr("ja-JP.json", '{"lang": "日本語", "common": {"title": "タイトル"}}')
            invalid_json_dir = external / "fr-FR"
            invalid_json_dir.mkdir()
            (invalid_json_dir / "django.po").write_bytes(MINIMAL_PO)
            (invalid_json_dir / "fr-FR.json").write_text("[1, 2]", encoding="utf-8")
            (external / "bad name").mkdir()
            manager = self.make_manager(external, root / "workspace")
            with patch.object(manager, "_reload_django_mo"):
                self.assertTrue(manager.deploy_all())

            workspace = root / "workspace"
            self.assertTrue((workspace / "static" / "admin" / "locales" / "ja-JP.json").exists())
            self.assertFalse((workspace / "static" / "admin" / "locales" / "fr-FR.json").exists())
            self.assertFalse((workspace / "static" / "admin" / "locales" / "bad name.json").exists())
