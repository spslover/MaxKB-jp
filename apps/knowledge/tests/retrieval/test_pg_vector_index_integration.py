from uuid import uuid4

from django.db import connection
from django.test import TestCase

from knowledge.models import Document, Embedding, Knowledge, Paragraph, SourceType
from knowledge.vector.pg_vector import PGVector


class PGVectorIndexIntegrationTests(TestCase):
    def setUp(self):
        self.knowledge = Knowledge.objects.create(name="Index knowledge", desc="")
        self.document = Document.objects.create(knowledge=self.knowledge, name="Index document", char_length=0)
        self.paragraph = Paragraph.objects.create(
            knowledge=self.knowledge, document=self.document, content="indexed content"
        )
        self.embedding = Embedding.objects.create(
            id=str(uuid4()),
            knowledge=self.knowledge,
            document=self.document,
            paragraph=self.paragraph,
            source_id=str(self.paragraph.id),
            source_type=SourceType.PARAGRAPH,
            embedding="[0.1, 0.2, 0.3]",
        )
        self.index_name = f"embedding_hnsw_idx_{self.knowledge.id}"

    def index_def(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT indexdef FROM pg_indexes WHERE tablename = 'embedding' AND indexname = %s",
                [self.index_name],
            )
            row = cursor.fetchone()
        return row[0] if row else None

    def test_ensure_and_drop_knowledge_index_on_real_postgresql(self):
        store = PGVector()

        store.ensure_knowledge_index(str(self.knowledge.id))

        index_def = self.index_def()
        self.assertIsNotNone(index_def)
        self.assertIn(f'CREATE INDEX "{self.index_name}"', index_def)
        self.assertIn("USING hnsw", index_def)
        self.assertIn("::vector(3)", index_def)
        self.assertIn("WHERE (knowledge_id =", index_def)

        # Idempotent: a second ensure must not recreate or fail.
        store.ensure_knowledge_index(str(self.knowledge.id))
        self.assertEqual(self.index_def(), index_def)

        store.drop_knowledge_index(str(self.knowledge.id))
        self.assertIsNone(self.index_def())

        # Dropping again is a no-op.
        store.drop_knowledge_index(str(self.knowledge.id))
        self.assertIsNone(self.index_def())
