import unittest
from unittest.mock import Mock, patch

from api.database import _ensure_embedding_dimension, cleanup_expired_chat_messages


class ChatHistoryRetentionTests(unittest.TestCase):
    @patch("api.database.connect")
    def test_cleanup_deletes_rows_older_than_24_hours(self, connect):
        connection = connect.return_value.__enter__.return_value
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.rowcount = 3

        deleted = cleanup_expired_chat_messages()

        self.assertEqual(deleted, 3)
        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertIn(
            "DELETE FROM chat_messages WHERE created_at <= NOW() - INTERVAL '24 hours'",
            statements,
        )


class EmbeddingDimensionMigrationTests(unittest.TestCase):
    def test_empty_legacy_table_migrates_to_local_model_dimension(self):
        cursor = Mock()
        cursor.fetchone.side_effect = [("vector(768)",), (False,)]

        _ensure_embedding_dimension(cursor)

        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(any("DROP INDEX" in statement for statement in statements))
        self.assertTrue(any("vector(384)" in statement for statement in statements))

    def test_existing_vectors_are_not_silently_discarded(self):
        cursor = Mock()
        cursor.fetchone.side_effect = [("vector(768)",), (True,)]

        with self.assertRaisesRegex(RuntimeError, "different model"):
            _ensure_embedding_dimension(cursor)

        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertFalse(any("DELETE" in statement for statement in statements))
        self.assertFalse(any("ALTER TABLE" in statement for statement in statements))


if __name__ == "__main__":
    unittest.main()
