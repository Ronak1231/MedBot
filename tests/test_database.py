import unittest
from unittest.mock import patch

from api.database import cleanup_expired_chat_messages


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


if __name__ == "__main__":
    unittest.main()
