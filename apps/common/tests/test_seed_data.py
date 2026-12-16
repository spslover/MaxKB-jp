from django.test import TestCase

from application.models import ApplicationFolder
from common.tests.seed_data import DEFAULT_FOLDER_MODELS, ensure_default_folders
from knowledge.models import KnowledgeFolder
from tools.models import ToolFolder


class EnsureDefaultFoldersTests(TestCase):
    folder_models = (ApplicationFolder, KnowledgeFolder, ToolFolder)

    def test_default_folder_models_are_all_covered(self):
        self.assertEqual(set(DEFAULT_FOLDER_MODELS), set(self.folder_models))

    def test_recreates_missing_default_folders(self):
        for model in self.folder_models:
            model.objects.filter(id="default").delete()
            self.assertFalse(model.objects.filter(id="default").exists())

        ensure_default_folders()

        for model in self.folder_models:
            folder = model.objects.get(id="default")
            self.assertEqual(folder.name, "根目录")
            self.assertEqual(folder.workspace_id, "default")
            self.assertEqual(str(folder.user_id), "f0dd8f71-e4ee-11ee-8c84-a8a1595801ab")

    def test_is_idempotent_when_default_folders_exist(self):
        ensure_default_folders()
        ensure_default_folders()
        for model in self.folder_models:
            self.assertEqual(model.objects.filter(id="default").count(), 1)
