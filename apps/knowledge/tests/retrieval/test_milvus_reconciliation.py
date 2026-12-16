import json
from io import StringIO
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from common.exception.app_exception import AppApiException
from knowledge.models import Document, Embedding, Knowledge, Paragraph, SourceType
from knowledge.services.vector_consistency import (
    VECTOR_CONSISTENCY_CACHE_KEY,
    VECTOR_CONSISTENCY_TIMESTAMP_CACHE_KEY,
    _parse_embedding,
    audit_milvus_consistency,
    rebuild_milvus_knowledge,
    repair_milvus_consistency,
)
from knowledge.vector.milvus_vector import MilvusVector

LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "maxkb-vector-consistency-tests",
    }
}


class FakeMilvusStore:
    def __init__(self, knowledge_id, records):
        self.knowledge_id = str(knowledge_id)
        self.records = {record_id: dict(record) for record_id, record in records.items()}
        self.upserts = []

    def _has_collection(self, knowledge_id, raise_on_error=False):
        return str(knowledge_id) == self.knowledge_id

    def _query_records(self, knowledge_id, ids, output_fields):
        result = []
        for embedding_id in ids:
            record = self.records.get(str(embedding_id))
            if record is None:
                continue
            selected = {"id": str(embedding_id)}
            for field in output_fields:
                if field in record:
                    selected[field] = record[field]
            result.append(selected)
        return result

    def _upsert_records(self, knowledge_id, records):
        self.upserts.append((str(knowledge_id), records))
        for record in records:
            self.records[str(record["id"])] = dict(record)

    def _list_ids(self, knowledge_id, batch_size=1000):
        if str(knowledge_id) != self.knowledge_id:
            return []
        return sorted(self.records.keys())

    def _delete_ids(self, knowledge_id, ids):
        if str(knowledge_id) != self.knowledge_id:
            return
        for embedding_id in ids:
            self.records.pop(str(embedding_id), None)


@override_settings(CACHES=LOCMEM_CACHE)
class MilvusReconciliationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.knowledge = Knowledge.objects.create(name="Reconcile", desc="")
        self.document = Document.objects.create(knowledge=self.knowledge, name="Doc", char_length=0)
        self.paragraph = Paragraph.objects.create(knowledge=self.knowledge, document=self.document, content="paragraph")

    def create_embedding(self, *, is_active=True, embedding="[0.1, 0.2]", source_id=None):
        return Embedding.objects.create(
            id=str(uuid4()),
            knowledge=self.knowledge,
            document=self.document,
            paragraph=self.paragraph,
            source_id=source_id or str(self.paragraph.id),
            source_type=SourceType.PARAGRAPH,
            is_active=is_active,
            embedding=embedding,
        )

    def metadata(self, row, **overrides):
        record = {
            "id": row.id,
            "document_id": str(row.document_id),
            "paragraph_id": str(row.paragraph_id),
            "is_active": row.is_active,
            "source_id": row.source_id,
            "source_type": int(row.source_type),
        }
        record.update(overrides)
        return record

    def test_audit_detects_consistent_missing_and_metadata_mismatch(self):
        consistent = self.create_embedding()
        mismatch = self.create_embedding()
        missing_with_vector = self.create_embedding()
        missing_without_vector = self.create_embedding(embedding=None)
        store = FakeMilvusStore(
            self.knowledge.id,
            {
                consistent.id: self.metadata(consistent),
                mismatch.id: self.metadata(mismatch, is_active=False),
            },
        )

        report = audit_milvus_consistency([str(self.knowledge.id)], store=store)

        totals = report["totals"]
        self.assertEqual(totals["pg_rows"], 4)
        self.assertEqual(totals["consistent"], 1)
        self.assertEqual(totals["metadata_mismatch"], 1)
        self.assertEqual(totals["missing_in_milvus"], 2)
        self.assertEqual(totals["inconsistent"], 3)
        detail = report["knowledge"][str(self.knowledge.id)]
        self.assertEqual(detail["mismatch_ids"], [mismatch.id])
        self.assertEqual(set(detail["missing_ids"]), {missing_with_vector.id, missing_without_vector.id})

    def test_repair_fixes_metadata_and_legacy_vectors_and_reports_unresolved(self):
        consistent = self.create_embedding()
        mismatch = self.create_embedding(embedding="[0.3, 0.4]")
        missing_with_vector = self.create_embedding(embedding="[0.5, 0.6]")
        missing_without_vector = self.create_embedding(embedding=None)
        store = FakeMilvusStore(
            self.knowledge.id,
            {
                consistent.id: {**self.metadata(consistent), "embedding": [0.1, 0.2]},
                mismatch.id: {**self.metadata(mismatch, is_active=False), "embedding": [0.3, 0.4]},
            },
        )

        result = repair_milvus_consistency([str(self.knowledge.id)], store=store)

        self.assertEqual(result["repaired"], {"metadata": 1, "missing": 1, "orphan": 0})
        self.assertEqual(result["unresolved"], {str(self.knowledge.id): [missing_without_vector.id]})
        self.assertEqual(len(store.upserts), 1)
        upserted_kid, records = store.upserts[0]
        self.assertEqual(upserted_kid, str(self.knowledge.id))
        by_id = {record["id"]: record for record in records}
        self.assertEqual(set(by_id), {mismatch.id, missing_with_vector.id})
        self.assertTrue(by_id[mismatch.id]["is_active"])
        self.assertEqual(by_id[mismatch.id]["embedding"], [0.3, 0.4])
        self.assertEqual(by_id[missing_with_vector.id]["embedding"], [0.5, 0.6])

        after = audit_milvus_consistency([str(self.knowledge.id)], store=store)
        self.assertEqual(after["totals"]["metadata_mismatch"], 0)
        self.assertEqual(after["totals"]["missing_in_milvus"], 1)
        self.assertEqual(after["totals"]["consistent"], 3)

    def test_audit_detects_orphan_milvus_vectors_and_repair_deletes_them(self):
        pg_row = self.create_embedding()
        orphan_id = str(uuid4())
        store = FakeMilvusStore(
            self.knowledge.id,
            {
                pg_row.id: self.metadata(pg_row),
                orphan_id: {"id": orphan_id},
            },
        )

        report = audit_milvus_consistency([str(self.knowledge.id)], store=store)

        detail = report["knowledge"][str(self.knowledge.id)]
        self.assertEqual(detail["orphan_ids"], [orphan_id])
        self.assertEqual(detail["orphan_in_milvus"], 1)
        self.assertEqual(report["totals"]["orphan_in_milvus"], 1)
        self.assertEqual(report["totals"]["milvus_rows"], 2)
        self.assertEqual(report["totals"]["inconsistent"], 1)

        result = repair_milvus_consistency([str(self.knowledge.id)], store=store)

        self.assertEqual(result["repaired"], {"metadata": 0, "missing": 0, "orphan": 1})
        self.assertNotIn(orphan_id, store.records)
        after = audit_milvus_consistency([str(self.knowledge.id)], store=store)
        self.assertEqual(after["totals"]["orphan_in_milvus"], 0)
        self.assertEqual(after["totals"]["inconsistent"], 0)

    def test_parse_embedding_rejects_corrupt_values(self):
        self.assertEqual(_parse_embedding("[0.1, 0.2]"), [0.1, 0.2])
        self.assertEqual(_parse_embedding([1, 2]), [1.0, 2.0])
        for value in (None, "", "not-json", "[0.1, \"bad\"]", "[1, {}]", {"bad": 1}, 42, object()):
            with self.subTest(value=value):
                self.assertIsNone(_parse_embedding(value))

    def test_audit_caches_consistency_metrics_for_observability(self):
        row = self.create_embedding()
        store = FakeMilvusStore(self.knowledge.id, {})

        audit_milvus_consistency([str(self.knowledge.id)], store=store)

        summary = cache.get(VECTOR_CONSISTENCY_CACHE_KEY)
        self.assertEqual(summary["pg_rows"], 1)
        self.assertEqual(summary["missing_in_milvus"], 1)
        self.assertEqual(summary["inconsistent"], 1)
        self.assertIsNotNone(cache.get(VECTOR_CONSISTENCY_TIMESTAMP_CACHE_KEY))
        self.assertTrue(row.id)

    def test_milvus_str_list_escapes_filter_values(self):
        values = ['a"b', "c\\d", "line\nbreak"]
        rendered = MilvusVector._str_list(values)
        self.assertEqual(json.loads(rendered), values)

    def test_batch_save_compensates_milvus_failure_and_removes_pg_rows(self):
        before = Embedding.objects.filter(knowledge_id=self.knowledge.id).count()
        model = MagicMock()
        model.embed_documents.return_value = [[1.0, 0.0]]
        row = {
            "text": "new paragraph text",
            "knowledge_id": str(self.knowledge.id),
            "document_id": str(self.document.id),
            "paragraph_id": str(self.paragraph.id),
            "source_id": str(self.paragraph.id),
            "source_type": SourceType.PARAGRAPH.value,
        }
        store = MilvusVector()
        with (
            patch.object(store, "_ensure_collection"),
            patch.object(store, "_upsert_records", side_effect=AppApiException(500, "upsert failed")),
            patch.object(store, "_delete_ids") as delete_ids,
        ):
            with self.assertRaises(AppApiException):
                store._batch_save([row], model, lambda: False)

        self.assertEqual(Embedding.objects.filter(knowledge_id=self.knowledge.id).count(), before)
        delete_ids.assert_called_once()
        rolled_back_kid, rolled_back_ids = delete_ids.call_args.args
        self.assertEqual(rolled_back_kid, str(self.knowledge.id))
        self.assertEqual(len(rolled_back_ids), 1)
        self.assertFalse(Embedding.objects.filter(id=rolled_back_ids[0]).exists())

    def test_batch_save_success_keeps_pg_rows_and_upserts_milvus(self):
        model = MagicMock()
        model.embed_documents.return_value = [[1.0, 0.0]]
        row = {
            "text": "new paragraph text",
            "knowledge_id": str(self.knowledge.id),
            "document_id": str(self.document.id),
            "paragraph_id": str(self.paragraph.id),
            "source_id": str(self.paragraph.id),
            "source_type": SourceType.PARAGRAPH.value,
        }
        store = MilvusVector()
        with (
            patch.object(store, "_ensure_collection"),
            patch.object(store, "_upsert_records") as upsert,
        ):
            store._batch_save([row], model, lambda: False)
        upsert.assert_called_once()
        kid, records = upsert.call_args.args
        self.assertEqual(kid, str(self.knowledge.id))
        self.assertEqual(records[0]["embedding"], [1.0, 0.0])
        self.assertTrue(Embedding.objects.filter(id=records[0]["id"], knowledge_id=self.knowledge.id).exists())

    def test_rebuild_loads_embedding_model_and_reeembeds_knowledge(self):
        self.knowledge.embedding_model_id = uuid4()
        self.knowledge.save(update_fields=["embedding_model_id"])
        model = object()
        with (
            patch(
                "models_provider.tools.get_model_instance_by_model_workspace_id",
                return_value=model,
            ) as get_model,
            patch("common.event.listener_manage.ListenerManagement.embedding_by_knowledge") as reembed,
        ):
            result = rebuild_milvus_knowledge(str(self.knowledge.id))
        self.assertEqual(result, str(self.knowledge.id))
        get_model.assert_called_once_with(str(self.knowledge.embedding_model_id), self.knowledge.workspace_id)
        reembed.assert_called_once_with(str(self.knowledge.id), model)

    def test_manage_command_json_repair_and_fail_on_inconsistent(self):
        report = {
            "knowledge": {},
            "totals": {
                "pg_rows": 2,
                "consistent": 1,
                "missing_in_milvus": 1,
                "metadata_mismatch": 0,
                "inconsistent": 1,
            },
        }
        repair_result = {"repaired": {"metadata": 0, "missing": 1}, "unresolved": {}}

        def fake_audit(knowledge_ids=None):
            return report

        with (
            patch(
                "knowledge.management.commands.audit_milvus_consistency.audit_milvus_consistency",
                side_effect=fake_audit,
            ),
            patch(
                "knowledge.management.commands.audit_milvus_consistency.repair_milvus_consistency",
                return_value=repair_result,
            ) as repair,
            patch("knowledge.management.commands.audit_milvus_consistency.rebuild_milvus_knowledge") as rebuild,
        ):
            output = StringIO()
            call_command("audit_milvus_consistency", "--repair", "--json", stdout=output)
            payload = json.loads(output.getvalue())
            self.assertEqual(payload["audit"]["totals"]["inconsistent"], 1)
            self.assertEqual(payload["repaired"], repair_result)
            repair.assert_called_once_with(knowledge_ids=None)

            with self.assertRaises(CommandError):
                call_command(
                    "audit_milvus_consistency",
                    "--knowledge-id",
                    str(self.knowledge.id),
                    "--fail-on-inconsistent",
                    stdout=StringIO(),
                )
            with self.assertRaises(CommandError):
                call_command("audit_milvus_consistency", "--rebuild", stdout=StringIO())
            call_command(
                "audit_milvus_consistency",
                "--knowledge-id",
                str(self.knowledge.id),
                "--rebuild",
                stdout=StringIO(),
            )
            rebuild.assert_called_once_with(str(self.knowledge.id))
