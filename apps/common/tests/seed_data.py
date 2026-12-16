# coding=utf-8
"""Restore migration-seeded default folders after TransactionTestCase flushes the database."""

from django.test import TransactionTestCase

from application.models import ApplicationFolder
from knowledge.models import KnowledgeFolder
from tools.models import ToolFolder

DEFAULT_FOLDER_ID = "default"
DEFAULT_FOLDER_USER_ID = "f0dd8f71-e4ee-11ee-8c84-a8a1595801ab"
DEFAULT_FOLDER_MODELS = (ApplicationFolder, KnowledgeFolder, ToolFolder)


def ensure_default_folders():
    """Recreate migration-seeded default folders removed by TransactionTestCase flushes."""
    for model in DEFAULT_FOLDER_MODELS:
        model.objects.get_or_create(
            id=DEFAULT_FOLDER_ID,
            defaults={
                "name": "根目录",
                "user_id": DEFAULT_FOLDER_USER_ID,
                "workspace_id": "default",
            },
        )


class SeedDataTransactionTestCase(TransactionTestCase):
    """TransactionTestCase that restores default folder seed rows after each flush."""

    def _fixture_teardown(self):
        super()._fixture_teardown()
        ensure_default_folders()
