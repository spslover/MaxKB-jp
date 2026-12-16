from unittest.mock import patch

from django.test import SimpleTestCase

from models_provider.constants.model_provider_constants import ModelProvideConstants


class OutboundUrlGuardTests(SimpleTestCase):
    def test_default_provider_skips_link_local_target_without_request(self):
        provider = ModelProvideConstants["model_openai_provider"]
        with patch("models_provider.base_model_provider.requests.get") as get:
            self.assertEqual(provider.fetch_dynamic_model_items("key", "http://169.254.169.254/latest/meta-data"), [])
        get.assert_not_called()

    def test_anthropic_provider_skips_link_local_target_without_request(self):
        provider = ModelProvideConstants["model_anthropic_provider"]
        with patch(
            "models_provider.impl.anthropic_model_provider.anthropic_model_provider.requests.get"
        ) as get:
            self.assertEqual(provider.fetch_dynamic_model_items("key", "http://169.254.169.254"), [])
        get.assert_not_called()

    def test_gemini_provider_skips_link_local_target_without_request(self):
        provider = ModelProvideConstants["model_gemini_provider"]
        with patch(
            "models_provider.impl.gemini_model_provider.gemini_model_provider.requests.get"
        ) as get:
            self.assertIsNone(provider.get_dynamic_model_info_list("key", "http://169.254.169.254"))
        get.assert_not_called()

    def test_aliyun_provider_skips_link_local_base_without_request(self):
        import dashscope

        provider = ModelProvideConstants["aliyun_bai_lian_model_provider"]
        with patch.object(dashscope.Models, "list") as list_models:
            self.assertEqual(provider.get_base_model_list("key", "http://169.254.169.254"), [])
        list_models.assert_not_called()

    def test_aliyun_dynamic_list_only_falls_back_to_official_endpoint(self):
        from unittest.mock import Mock

        import dashscope

        provider = ModelProvideConstants["aliyun_bai_lian_model_provider"]
        response = Mock(status_code=200, output={"total": 0, "models": []})
        with patch.object(dashscope.Models, "list", return_value=response) as list_models:
            self.assertIsNone(provider.get_dynamic_model_info_list("key", "http://169.254.169.254"))

        requested_bases = {call.kwargs.get("base_address") for call in list_models.call_args_list}
        self.assertEqual(requested_bases, {"https://dashscope.aliyuncs.com/api/v1"})
