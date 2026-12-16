import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings

from maxkb import conf
from maxkb.urls import web as web_urls


class StaticUrlGovernanceTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_serve_static_files_config_flag_isolated(self):
        self.assertTrue(conf.Config({"SERVE_STATIC_FILES": True}).get_serve_static_files())
        self.assertFalse(conf.Config({"SERVE_STATIC_FILES": "false"}).get_serve_static_files())
        self.assertTrue(conf.Config().get_serve_static_files())

    def test_pro_urlpatterns_exclude_static_assets_when_external_hosting_enabled(self):
        patterns = web_urls.get_pro_urlpatterns(serve_static_files=False)
        names = {getattr(pattern, "name", None) for pattern in patterns}
        self.assertNotIn("admin", names)
        self.assertNotIn("chat", names)
        self.assertNotIn("admin_locales", names)
        self.assertNotIn("chat_locales", names)
        self.assertFalse(patterns)

    def test_pro_urlpatterns_include_static_routes_when_enabled(self):
        patterns = web_urls.get_pro_urlpatterns(serve_static_files=True)
        names = {getattr(pattern, "name", None) for pattern in patterns}
        self.assertTrue({"admin", "chat", "admin_locales", "chat_locales", "doc", "doc_chat"}.issubset(names))

    def test_static_index_is_built_lazily_not_at_import(self):
        web_urls.get_all_files.cache_clear()
        self.assertEqual(web_urls.get_all_files.cache_info().currsize, 0)
        self.assertFalse(hasattr(web_urls, "static_dict"))

    def test_spa_fallback_serves_index_and_rewrites_asset_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            admin_dir = Path(directory) / "admin"
            chat_dir = Path(directory) / "chat"
            admin_dir.mkdir()
            chat_dir.mkdir()
            (admin_dir / "index.html").write_text(
                "<link href=\"./assets/app.js\"><script>prefix: '/admin'; chatPrefix: '/chat'</script>",
                encoding="utf-8",
            )
            (chat_dir / "index.html").write_text(
                "<link href=\"./assets/app.js\"><script>prefix: '/chat';</script>",
                encoding="utf-8",
            )
            with override_settings(STATIC_ROOT=directory):
                admin_response = web_urls.page_not_found(
                    self.factory.get("/admin/workspace/default/application"), Exception()
                )
                chat_response = web_urls.page_not_found(self.factory.get("/chat/abc123"), Exception())
            self.assertEqual(admin_response.status_code, 200)
            content = admin_response.content.decode("utf-8")
            self.assertIn("prefix: '/admin'", content)
            self.assertIn("chatPrefix: '/chat'", content)
            self.assertIn('href="/admin/assets/app.js"', content)
            self.assertEqual(chat_response.status_code, 200)
            chat_content = chat_response.content.decode("utf-8")
            self.assertIn('href="/chat/assets/app.js"', chat_content)

    def test_spa_fallback_returns_404_when_index_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            with override_settings(STATIC_ROOT=directory):
                chat_response = web_urls.page_not_found(self.factory.get("/chat/abc123"), Exception())
                admin_response = web_urls.page_not_found(self.factory.get("/admin/workspace/default"), Exception())
            self.assertEqual(chat_response.status_code, 404)
            self.assertEqual(admin_response.status_code, 404)

    def test_static_asset_redirect_uses_lazy_cached_file_index(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = Path(directory) / "admin" / "assets"
            assets.mkdir(parents=True)
            (assets / "app.js").write_text("console.log(1)", encoding="utf-8")
            web_urls.get_all_files.cache_clear()
            with override_settings(STATIC_ROOT=directory):
                with patch.object(web_urls, "_scan_static_files", wraps=web_urls._scan_static_files) as mocked:
                    response = web_urls.page_not_found(
                        self.factory.get("/admin/workspace/default/assets/app.js"), Exception()
                    )
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response["Location"].endswith("/admin/assets/app.js"))
                    self.assertEqual(mocked.call_count, 1)
                    second = web_urls.page_not_found(
                        self.factory.get("/admin/workspace/default/assets/app.js"), Exception()
                    )
                    self.assertEqual(second.status_code, 302)
                    self.assertEqual(mocked.call_count, 1)
            web_urls.get_all_files.cache_clear()

    def test_api_404_is_json_not_spa_shell(self):
        response = web_urls.page_not_found(self.factory.get("/admin/api/unknown"), Exception())
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b"<html", response.content.lower())

    def test_get_all_files_handles_missing_directory(self):
        self.assertEqual(web_urls.get_all_files(os.path.join(tempfile.gettempdir(), "missing-maxkb-static")), ())
