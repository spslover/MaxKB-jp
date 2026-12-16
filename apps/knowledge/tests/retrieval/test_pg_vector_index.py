from unittest.mock import patch

from django.test import SimpleTestCase

from knowledge.vector.pg_vector import PGVector


KNOWLEDGE_ID = "019fca92-0371-7a03-a7bb-445ebeb1314c"
INDEX_NAME = f"embedding_hnsw_idx_{KNOWLEDGE_ID}"


def render(sql):
    return sql.as_string(None) if hasattr(sql, "as_string") else str(sql)


class PGVectorIndexTests(SimpleTestCase):
    def test_invalid_knowledge_ids_are_rejected_before_any_sql(self):
        invalid_ids = [
            "",
            None,
            "not-a-uuid",
            "x'; DROP INDEX embedding_hnsw_idx_x; --",
            "019fca92-0371-7a03-a7bb-445ebeb1314c' OR '1'='1",
            "a" * 129,
        ]
        for knowledge_id in invalid_ids:
            with self.subTest(knowledge_id=knowledge_id):
                with (
                    patch("knowledge.vector.pg_vector.sql_execute") as sql_execute,
                    patch("knowledge.vector.pg_vector.update_execute") as update_execute,
                ):
                    with self.assertRaises(ValueError):
                        PGVector().ensure_knowledge_index(knowledge_id)
                    with self.assertRaises(ValueError):
                        PGVector().drop_knowledge_index(knowledge_id)
                sql_execute.assert_not_called()
                update_execute.assert_not_called()

    def test_ensure_knowledge_index_uses_parameterized_lookups_and_quoted_identifier(self):
        with (
            patch(
                "knowledge.vector.pg_vector.sql_execute",
                side_effect=[[], [{"dims": 3}]],
            ) as sql_execute,
            patch("knowledge.vector.pg_vector.update_execute") as update_execute,
        ):
            PGVector().ensure_knowledge_index(KNOWLEDGE_ID)

        index_sql, index_params = sql_execute.call_args_list[0].args
        self.assertIn("indexname = %s", index_sql)
        self.assertNotIn(KNOWLEDGE_ID, index_sql)
        self.assertEqual(index_params, [INDEX_NAME])

        dims_sql, dims_params = sql_execute.call_args_list[1].args
        self.assertIn("knowledge_id = %s", dims_sql)
        self.assertNotIn(KNOWLEDGE_ID, dims_sql)
        self.assertEqual(dims_params, [KNOWLEDGE_ID])

        update_execute.assert_called_once()
        create_sql, create_params = update_execute.call_args.args
        rendered = render(create_sql)
        self.assertIn(f'CREATE INDEX "embedding_hnsw_idx_{KNOWLEDGE_ID}"', rendered)
        self.assertIn("embedding::vector(3)", rendered)
        where_clause = rendered.split("WHERE", 1)[1]
        self.assertIn("knowledge_id = ", where_clause)
        self.assertNotIn(KNOWLEDGE_ID, where_clause)
        self.assertTrue(where_clause.strip().startswith("knowledge_id = %s"))
        self.assertEqual(create_params, [KNOWLEDGE_ID])

    def test_ensure_knowledge_index_skips_high_dimensional_embeddings(self):
        with (
            patch(
                "knowledge.vector.pg_vector.sql_execute",
                side_effect=[[], [{"dims": 2048}]],
            ),
            patch("knowledge.vector.pg_vector.update_execute") as update_execute,
            patch("knowledge.vector.pg_vector.maxkb_logger") as logger,
        ):
            PGVector().ensure_knowledge_index(KNOWLEDGE_ID)
        update_execute.assert_not_called()
        logger.warning.assert_called_once()
        warning_args = logger.warning.call_args.args
        self.assertIn("2048", " ".join(str(arg) for arg in warning_args))

    def test_ensure_knowledge_index_skips_when_no_embedding_exists(self):
        with (
            patch("knowledge.vector.pg_vector.sql_execute", side_effect=[[], []]) as sql_execute,
            patch("knowledge.vector.pg_vector.update_execute") as update_execute,
        ):
            PGVector().ensure_knowledge_index(KNOWLEDGE_ID)
        self.assertEqual(sql_execute.call_count, 2)
        update_execute.assert_not_called()

    def test_ensure_knowledge_index_returns_when_index_exists(self):
        with (
            patch("knowledge.vector.pg_vector.sql_execute", return_value=[{"indexname": INDEX_NAME}]) as sql_execute,
            patch("knowledge.vector.pg_vector.update_execute") as update_execute,
        ):
            PGVector().ensure_knowledge_index(KNOWLEDGE_ID)
        self.assertEqual(sql_execute.call_count, 1)
        update_execute.assert_not_called()

    def test_drop_knowledge_index_uses_parameterized_lookup_and_quoted_identifier(self):
        with (
            patch("knowledge.vector.pg_vector.sql_execute", return_value=[{"indexname": INDEX_NAME}]) as sql_execute,
            patch("knowledge.vector.pg_vector.update_execute") as update_execute,
        ):
            PGVector().drop_knowledge_index(KNOWLEDGE_ID)

        lookup_sql, lookup_params = sql_execute.call_args.args
        self.assertIn("indexname = %s", lookup_sql)
        self.assertNotIn(KNOWLEDGE_ID, lookup_sql)
        self.assertEqual(lookup_params, [INDEX_NAME])

        drop_sql, drop_params = update_execute.call_args.args
        rendered = render(drop_sql)
        self.assertIn(f'DROP INDEX IF EXISTS "embedding_hnsw_idx_{KNOWLEDGE_ID}"', rendered)
        self.assertEqual(drop_params, [])
