import hashlib
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app


class ChatHistoryApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.token = "b" * 43
        self.session_hash = hashlib.sha256(self.token.encode("ascii")).hexdigest()

    @patch(
        "api.main.load_chat_history",
        return_value=[
            {
                "role": "assistant",
                "text": "A general answer.",
                "sources": [],
                "warnings": [],
                "created_at": "2026-11-16T10:00:00+00:00",
            }
        ],
    )
    def test_history_returns_only_the_current_session(self, load_history):
        response = self.client.get(
            "/api/chat/history",
            headers={"X-Chat-Session": self.token},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["messages"][0]["text"], "A general answer.")
        load_history.assert_called_once_with(self.session_hash)

    @patch("api.main.delete_chat_history", return_value=2)
    def test_history_can_be_cleared_for_the_current_session(self, delete_history):
        response = self.client.delete(
            "/api/chat/history",
            headers={"X-Chat-Session": self.token},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"deleted_messages": 2})
        delete_history.assert_called_once_with(self.session_hash)

    def test_browser_can_preflight_history_deletion(self):
        response = self.client.options(
            "/api/chat/history",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "DELETE",
                "Access-Control-Request-Headers": "x-chat-session",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("DELETE", response.headers["access-control-allow-methods"])


if __name__ == "__main__":
    unittest.main()
