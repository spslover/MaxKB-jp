from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from django.test import SimpleTestCase

from chat.serializers import chat_authentication
from chat.serializers.chat_authentication import AnonymousAuthenticationSerializer
from common.auth.constants.operate_constants import Operate
from common.constants.authentication_type import AuthenticationType


class AnonymousAuthenticationTokenReuseTests(SimpleTestCase):
    def _auth(self, token_details=None, parse_side_effect=None):
        request = SimpleNamespace(META={"HTTP_AUTHORIZATION": "Bearer test-token"})
        patch_kwargs = {"return_value": token_details}
        if parse_side_effect is not None:
            patch_kwargs = {"side_effect": parse_side_effect}
        with (
            patch.object(chat_authentication, "parse_token", **patch_kwargs),
            patch.object(chat_authentication, "ChatToken") as chat_token,
        ):
            chat_token.return_value.to_token.return_value = "signed-token"
            result = AnonymousAuthenticationSerializer(data={}).auth(request)
            return chat_token.call_args.args, result

    def test_reuses_chat_user_id_only_for_anonymous_tokens(self):
        original_id = "0190f3c2-9a4b-7c3d-8e5f-1234567890ab"
        args, result = self._auth(
            SimpleNamespace(
                id=original_id,
                type=AuthenticationType.CHAT_USER.value,
                login_type=str(Operate.ANNOTATION_AUTH),
            )
        )

        self.assertEqual(result, "signed-token")
        self.assertEqual(args[0], original_id)
        self.assertEqual(args[1], AuthenticationType.CHAT_USER)
        self.assertEqual(args[2], str(Operate.ANNOTATION_AUTH))

    def test_does_not_reuse_login_or_system_or_invalid_tokens(self):
        original_id = "0190f3c2-9a4b-7c3d-8e5f-1234567890ab"
        cases = [
            SimpleNamespace(
                id=original_id,
                type=AuthenticationType.CHAT_USER.value,
                login_type=str(Operate.LOCAL),
            ),
            SimpleNamespace(
                id=original_id,
                type=AuthenticationType.SYSTEM_USER.value,
                login_type=str(Operate.ANNOTATION_AUTH),
            ),
            SimpleNamespace(
                id="not-a-uuid",
                type=AuthenticationType.CHAT_USER.value,
                login_type=str(Operate.ANNOTATION_AUTH),
            ),
        ]
        for details in cases:
            with self.subTest(details=details):
                args, _ = self._auth(details)
                self.assertNotEqual(args[0], original_id)
                UUID(args[0])

    def test_generates_new_id_for_invalid_token(self):
        args, _ = self._auth(parse_side_effect=ValueError("bad token"))
        UUID(args[0])
