import json
import os
from io import StringIO
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from application.models import Application, ApplicationApiKey, ApplicationKnowledgeMapping
from application.serializers.application import ApplicationOperateSerializer
from common.job import orphan_audit_job
from knowledge.models import (
    Document,
    DocumentTag,
    Embedding,
    File,
    FileSourceType,
    Knowledge,
    KnowledgeSyncLog,
    KnowledgeWorkflow,
    KnowledgeWorkflowVersion,
    Paragraph,
    ParagraphAsset,
    Problem,
    ProblemParagraphMapping,
    SourceType,
    Tag,
    Termbase,
)
from knowledge.models.knowledge_action import KnowledgeAction
from knowledge.serializers.knowledge import KnowledgeSerializer
from knowledge.services.orphan_data import cleanup_orphan_data, find_orphan_data


class OrphanDataTests(TestCase):
    def setUp(self):
        self.knowledge = Knowledge.objects.create(name="Knowledge", desc="")
        self.document = Document.objects.create(knowledge=self.knowledge, name="Document", char_length=0)
        self.paragraph = Paragraph.objects.create(
            knowledge=self.knowledge, document=self.document, content="valid paragraph"
        )
        self.problem = Problem.objects.create(knowledge=self.knowledge, content="valid problem")
        self.mapping = ProblemParagraphMapping.objects.create(
            knowledge=self.knowledge,
            document=self.document,
            problem=self.problem,
            paragraph=self.paragraph,
        )
        self.file = self.create_file(FileSourceType.KNOWLEDGE, str(self.knowledge.id))
        self.asset = ParagraphAsset.objects.create(
            knowledge=self.knowledge,
            document=self.document,
            paragraph=self.paragraph,
            file=self.file,
        )
        self.tag = Tag.objects.create(knowledge=self.knowledge, key="env", value="prod")
        DocumentTag.objects.create(document=self.document, tag=self.tag)
        Termbase.objects.create(knowledge=self.knowledge, content="term")
        self.valid_embedding_ids = []
        for source_type, source_id in (
            (SourceType.PARAGRAPH, str(self.paragraph.id)),
            (SourceType.TITLE, str(self.paragraph.id)),
            (SourceType.PROBLEM, str(self.mapping.id)),
            (SourceType.IMAGE, str(self.asset.id)),
        ):
            embedding = self.create_embedding(
                source_type=source_type,
                source_id=source_id,
                knowledge_id=self.knowledge.id,
                document_id=self.document.id,
                paragraph_id=self.paragraph.id,
            )
            self.valid_embedding_ids.append(embedding.id)
        KnowledgeAction.objects.create(knowledge=self.knowledge)
        KnowledgeSyncLog.objects.create(knowledge=self.knowledge, workspace_id="default")
        KnowledgeWorkflow.objects.create(knowledge=self.knowledge, workspace_id="default")
        KnowledgeWorkflowVersion.objects.create(knowledge=self.knowledge, workspace_id="default", work_flow={})
        self.application = Application.objects.create(name="Valid app")
        ApplicationKnowledgeMapping.objects.create(application=self.application, knowledge=self.knowledge)
        self.create_file(FileSourceType.TEMPORARY_120_MINUTE, "temporary-and-not-a-resource")

    @staticmethod
    def create_file(source_type, source_id):
        file_id = str(uuid4())
        File.objects.bulk_create(
            [
                File(
                    id=file_id,
                    file_name="file.bin",
                    source_type=source_type,
                    source_id=source_id,
                    storage_type="pg",
                )
            ]
        )
        return File.objects.get(id=file_id)

    @staticmethod
    def create_embedding(
        *,
        source_type=SourceType.PARAGRAPH,
        source_id=None,
        knowledge_id=None,
        document_id=None,
        paragraph_id=None,
        embedding="[0.1, 0.2, 0.3]",
        **values,
    ):
        return Embedding.objects.create(
            id=str(uuid4()),
            knowledge_id=knowledge_id or uuid4(),
            document_id=document_id or uuid4(),
            paragraph_id=paragraph_id or uuid4(),
            source_id=source_id or str(uuid4()),
            source_type=str(source_type.value),
            is_active=True,
            embedding=embedding,
            **values,
        )

    def create_orphans(self):
        missing = uuid4()
        # Orphan embeddings: broken FK, broken source object, and invalid source_id.
        self.create_embedding(
            source_type=SourceType.PARAGRAPH,
            source_id=str(missing),
            knowledge_id=self.knowledge.id,
            document_id=self.document.id,
            paragraph_id=self.paragraph.id,
        )
        self.create_embedding(
            source_type=SourceType.PROBLEM,
            source_id=str(missing),
            knowledge_id=self.knowledge.id,
            document_id=self.document.id,
            paragraph_id=self.paragraph.id,
        )
        self.create_embedding(
            source_type=SourceType.IMAGE,
            source_id=str(missing),
            knowledge_id=self.knowledge.id,
            document_id=self.document.id,
            paragraph_id=self.paragraph.id,
        )
        self.create_embedding(
            source_type=SourceType.PARAGRAPH,
            source_id=str(self.paragraph.id),
            knowledge_id=self.knowledge.id,
            document_id=missing,
            paragraph_id=self.paragraph.id,
        )
        ParagraphAsset.objects.create(knowledge_id=missing, document_id=missing, paragraph_id=missing, file_id=missing)
        ProblemParagraphMapping.objects.create(
            knowledge_id=missing, document_id=missing, paragraph_id=missing, problem_id=missing
        )
        Problem.objects.create(knowledge_id=missing, content="orphan problem")
        Paragraph.objects.create(knowledge=self.knowledge, document_id=missing, content="orphan paragraph")
        DocumentTag.objects.create(document_id=missing, tag_id=missing)
        Tag.objects.create(knowledge_id=missing, key="orphan", value="tag")
        Termbase.objects.create(knowledge_id=missing, content="orphan term")
        KnowledgeAction.objects.create(knowledge_id=missing)
        KnowledgeSyncLog.objects.create(knowledge_id=missing, workspace_id="default")
        KnowledgeWorkflow.objects.create(knowledge_id=missing, workspace_id="default")
        KnowledgeWorkflowVersion.objects.create(knowledge_id=missing, workspace_id="default", work_flow={})
        for source_type in (
            FileSourceType.KNOWLEDGE,
            FileSourceType.DOCUMENT,
            FileSourceType.PARAGRAPH,
            FileSourceType.APPLICATION,
            FileSourceType.TOOL,
        ):
            self.create_file(source_type, str(missing))

    def test_find_orphan_data_detects_soft_linked_rows_and_ignores_valid_rows(self):
        self.assertEqual(sum(find_orphan_data().values()), 0)
        self.create_orphans()

        counts = find_orphan_data()

        self.assertEqual(counts["embeddings"], 4)
        self.assertEqual(counts["paragraph_assets"], 1)
        self.assertEqual(counts["problem_paragraph_mappings"], 1)
        self.assertEqual(counts["problems"], 1)
        self.assertEqual(counts["paragraphs"], 1)
        self.assertEqual(counts["document_tags"], 1)
        self.assertEqual(counts["tags"], 1)
        self.assertEqual(counts["termbases"], 1)
        self.assertEqual(counts["knowledge_actions"], 1)
        self.assertEqual(counts["knowledge_sync_logs"], 1)
        self.assertEqual(counts["knowledge_workflows"], 1)
        self.assertEqual(counts["knowledge_workflow_versions"], 1)
        self.assertEqual(counts["files"], 5)
        self.assertEqual(counts["documents"], 0)
        self.assertEqual(counts["application_knowledge_mappings"], 0)

    def test_cleanup_removes_orphans_keeps_valid_rows_and_is_idempotent(self):
        self.create_orphans()
        found = find_orphan_data()

        deleted = cleanup_orphan_data()

        self.assertEqual(deleted, {name: count for name, count in found.items() if count})
        self.assertEqual(sum(find_orphan_data().values()), 0)
        self.assertEqual(cleanup_orphan_data(), {})
        self.assertEqual(Embedding.objects.count(), len(self.valid_embedding_ids))
        self.assertTrue(Document.objects.filter(id=self.document.id).exists())
        self.assertTrue(Paragraph.objects.filter(id=self.paragraph.id).exists())
        self.assertTrue(Problem.objects.filter(id=self.problem.id).exists())
        self.assertTrue(ParagraphAsset.objects.filter(id=self.asset.id).exists())
        self.assertTrue(ProblemParagraphMapping.objects.filter(id=self.mapping.id).exists())
        self.assertTrue(Tag.objects.filter(id=self.tag.id).exists())
        self.assertTrue(Termbase.objects.filter(knowledge=self.knowledge).exists())
        self.assertTrue(KnowledgeAction.objects.filter(knowledge=self.knowledge).exists())
        self.assertTrue(KnowledgeWorkflow.objects.filter(knowledge=self.knowledge).exists())
        self.assertTrue(ApplicationKnowledgeMapping.objects.filter(knowledge=self.knowledge).exists())
        self.assertTrue(
            File.objects.filter(source_type=FileSourceType.KNOWLEDGE, source_id=str(self.knowledge.id)).exists()
        )
        self.assertTrue(File.objects.filter(source_type=FileSourceType.TEMPORARY_120_MINUTE).exists())

    @patch("knowledge.serializers.knowledge.delete_embedding_by_knowledge")
    @patch("knowledge.serializers.knowledge.drop_knowledge_index")
    @patch("knowledge.serializers.knowledge.remove_knowledge_sync_job")
    def test_knowledge_delete_removes_related_rows_without_orphans(
        self, remove_job_mock, drop_index_mock, delete_embedding_mock
    ):
        paragraph_file = self.create_file(FileSourceType.PARAGRAPH, str(self.paragraph.id))
        delete_embedding_mock.side_effect = lambda knowledge_id: Embedding.objects.filter(
            knowledge_id=knowledge_id
        ).delete()
        serializer = KnowledgeSerializer.Operate(
            data={
                "user_id": str(uuid4()),
                "workspace_id": self.knowledge.workspace_id,
                "knowledge_id": str(self.knowledge.id),
            }
        )

        serializer.delete()

        drop_index_mock.assert_called_once_with(knowledge_id=self.knowledge.id)
        delete_embedding_mock.assert_called_once_with(str(self.knowledge.id))
        self.assertFalse(Knowledge.objects.filter(id=self.knowledge.id).exists())
        self.assertFalse(Document.objects.filter(id=self.document.id).exists())
        self.assertFalse(Paragraph.objects.filter(id=self.paragraph.id).exists())
        self.assertFalse(ParagraphAsset.objects.filter(id=self.asset.id).exists())
        self.assertFalse(Problem.objects.filter(id=self.problem.id).exists())
        self.assertFalse(ProblemParagraphMapping.objects.filter(id=self.mapping.id).exists())
        self.assertFalse(DocumentTag.objects.filter(document_id=self.document.id).exists())
        self.assertFalse(Tag.objects.filter(id=self.tag.id).exists())
        self.assertFalse(Termbase.objects.filter(knowledge_id=self.knowledge.id).exists())
        self.assertFalse(KnowledgeAction.objects.filter(knowledge_id=self.knowledge.id).exists())
        self.assertFalse(KnowledgeSyncLog.objects.filter(knowledge_id=self.knowledge.id).exists())
        self.assertFalse(KnowledgeWorkflow.objects.filter(knowledge_id=self.knowledge.id).exists())
        self.assertFalse(KnowledgeWorkflowVersion.objects.filter(knowledge_id=self.knowledge.id).exists())
        self.assertFalse(ApplicationKnowledgeMapping.objects.filter(knowledge_id=self.knowledge.id).exists())
        self.assertFalse(File.objects.filter(id__in=[self.file.id, paragraph_file.id]).exists())
        self.assertEqual(sum(find_orphan_data().values()), 0)

    @patch("application.serializers.application.schedule_extract_long_term_memory")
    @patch("application.serializers.application.del_application_api_key")
    def test_application_delete_removes_mappings_files_and_invalidates_api_key_cache(
        self, del_api_key_mock, schedule_memory_mock
    ):
        app_file = self.create_file(FileSourceType.APPLICATION, str(self.application.id))
        api_key = ApplicationApiKey.objects.create(
            secret_key="agent-delete-test-key", application=self.application
        )
        serializer = ApplicationOperateSerializer(
            data={
                "application_id": str(self.application.id),
                "user_id": str(uuid4()),
                "workspace_id": self.application.workspace_id,
            }
        )

        serializer.delete()

        del_api_key_mock.assert_called_once_with("agent-delete-test-key")
        self.assertFalse(Application.objects.filter(id=self.application.id).exists())
        self.assertFalse(ApplicationApiKey.objects.filter(id=api_key.id).exists())
        self.assertFalse(ApplicationKnowledgeMapping.objects.filter(application_id=self.application.id).exists())
        self.assertFalse(File.objects.filter(id=app_file.id).exists())
        self.assertEqual(sum(find_orphan_data().values()), 0)

    def test_manage_command_json_and_fail_on_orphans(self):
        self.create_orphans()
        found = find_orphan_data()
        output = StringIO()

        call_command("audit_orphan_data", "--json", stdout=output)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["orphans"], found)
        self.assertEqual(payload["total"], sum(found.values()))
        self.assertIsNone(payload["deleted"])

        with self.assertRaises(CommandError):
            call_command("audit_orphan_data", "--fail-on-orphans", stdout=StringIO())

        delete_output = StringIO()
        call_command("audit_orphan_data", "--delete", "--json", stdout=delete_output)
        deleted_payload = json.loads(delete_output.getvalue())
        self.assertEqual(deleted_payload["total"], sum(found.values()))
        self.assertEqual(deleted_payload["deleted"], {name: count for name, count in found.items() if count})
        call_command("audit_orphan_data", "--fail-on-orphans", stdout=StringIO())
        self.assertEqual(sum(find_orphan_data().values()), 0)

    @patch("common.job.orphan_audit_job.maxkb_logger")
    @patch("common.job.orphan_audit_job.cleanup_orphan_data")
    @patch("common.job.orphan_audit_job.find_orphan_data")
    def test_audit_job_only_auto_cleans_when_enabled(self, find_mock, cleanup_mock, logger_mock):
        find_mock.return_value = {"files": 2}
        with patch.dict(os.environ, {"MAXKB_ORPHAN_AUTO_CLEAN": "false"}):
            self.assertEqual(orphan_audit_job.audit_orphan_data_job(), {"files": 2})
        cleanup_mock.assert_not_called()
        logger_mock.warning.assert_called_once()

        cleanup_mock.return_value = {"files": 2}
        with patch.dict(os.environ, {"MAXKB_ORPHAN_AUTO_CLEAN": "true"}):
            orphan_audit_job.audit_orphan_data_job()
        cleanup_mock.assert_called_once_with()

    @patch("common.job.orphan_audit_job.scheduler")
    @patch("common.job.orphan_audit_job.RedisLock")
    def test_audit_job_run_registers_daily_schedule_under_lock(self, lock_cls, scheduler):
        lock = MagicMock()
        lock.try_lock.return_value = True
        lock_cls.return_value = lock
        existing_job = MagicMock()
        scheduler.get_job.return_value = existing_job

        orphan_audit_job.run()

        lock.try_lock.assert_called_once_with("audit_orphan_data", 600)
        existing_job.remove.assert_called_once_with()
        scheduler.add_job.assert_called_once()
        args, kwargs = scheduler.add_job.call_args
        self.assertIs(args[0], orphan_audit_job.audit_orphan_data_job)
        self.assertEqual(args[1], "cron")
        self.assertEqual(kwargs, {"hour": "3", "minute": "30", "second": "0", "id": "audit_orphan_data"})
        lock.un_lock.assert_called_once_with("audit_orphan_data")

    @patch("common.job.orphan_audit_job.scheduler")
    @patch("common.job.orphan_audit_job.RedisLock")
    def test_audit_job_run_skips_when_another_instance_holds_lock(self, lock_cls, scheduler):
        lock = MagicMock()
        lock.try_lock.return_value = False
        lock_cls.return_value = lock

        orphan_audit_job.run()

        scheduler.add_job.assert_not_called()
        lock.un_lock.assert_not_called()
