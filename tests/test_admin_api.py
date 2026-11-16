import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from google.genai.errors import ClientError

from api.main import app


class AdminApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.environment = patch.dict(os.environ, {"ADMIN_API_KEY": "test-admin-secret"})
        self.environment.start()

    def tearDown(self):
        self.environment.stop()

    def test_admin_routes_reject_missing_or_invalid_key(self):
        response = self.client.get("/api/admin/documents")
        self.assertEqual(response.status_code, 401)

        response = self.client.post(
            "/api/admin/documents",
            headers={"Authorization": "Bearer wrong-key"},
            files={"file": ("guide.pdf", b"%PDF-1.7", "application/pdf")},
        )
        self.assertEqual(response.status_code, 401)

    @patch("api.main.list_documents", return_value=[])
    def test_valid_key_can_list_documents(self, list_documents):
        response = self.client.get(
            "/api/admin/documents",
            headers={"Authorization": "Bearer test-admin-secret"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"documents": []})
        list_documents.assert_called_once_with()

    @patch(
        "api.main.index_pdf",
        return_value={
            "title": "Health guide",
            "source": "guide.pdf · abc123",
            "pages": 2,
            "chunks_added": 4,
            "chunks_skipped": 0,
        },
    )
    def test_upload_indexes_pdf_using_admin_key(self, index_pdf):
        response = self.client.post(
            "/api/admin/documents",
            headers={"Authorization": "Bearer test-admin-secret"},
            files={"file": ("guide.pdf", b"%PDF-1.7 sample", "application/pdf")},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["chunks_added"], 4)
        index_pdf.assert_called_once_with("guide.pdf", b"%PDF-1.7 sample")

    @patch("api.main.index_pdf", side_effect=ValueError("Scanned PDFs need OCR."))
    def test_invalid_pdf_returns_validation_error(self, index_pdf):
        response = self.client.post(
            "/api/admin/documents",
            headers={"Authorization": "Bearer test-admin-secret"},
            files={"file": ("scan.pdf", b"%PDF-1.7 sample", "application/pdf")},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"], "Scanned PDFs need OCR.")

    def test_embedding_quota_error_returns_retry_guidance(self):
        quota_error = ClientError(
            429,
            {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota exceeded"}},
        )
        with patch("api.main.index_pdf", side_effect=quota_error):
            response = self.client.post(
                "/api/admin/documents",
                headers={"Authorization": "Bearer test-admin-secret"},
                files={"file": ("guide.pdf", b"%PDF-1.7 sample", "application/pdf")},
            )

        self.assertEqual(response.status_code, 429)
        self.assertIn("retry window", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
