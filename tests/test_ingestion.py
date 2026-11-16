import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from api.ingestion import MAX_UPLOAD_BYTES, list_documents, prepare_pdf, split_text


class PdfPreparationTests(unittest.TestCase):
    def test_splits_text_with_overlap_without_losing_content(self):
        text = "word " * 600

        chunks = split_text(text)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(chunks[index][-20:] in chunks[index + 1] for index in range(len(chunks) - 1)))

    def test_rejects_non_pdf_and_oversized_uploads(self):
        with self.assertRaisesRegex(ValueError, "Choose a PDF"):
            prepare_pdf("notes.txt", b"plain text")
        with self.assertRaisesRegex(ValueError, "20 MB"):
            prepare_pdf("guide.pdf", b"%PDF-" + b"x" * MAX_UPLOAD_BYTES)

    @patch("api.ingestion.PdfReader")
    def test_prepares_extracted_chunks_with_stable_source(self, pdf_reader):
        page = Mock()
        page.extract_text.return_value = "General health information."
        pdf_reader.return_value = SimpleNamespace(
            is_encrypted=False,
            metadata=SimpleNamespace(title="Study guide"),
            pages=[page],
        )

        result = prepare_pdf(r"C:\uploads\guide.pdf", b"%PDF-1.7 fake document bytes")

        self.assertEqual(result[0], "Study guide")
        self.assertEqual(result[2], 1)
        self.assertEqual(len(result[3]), 1)
        self.assertTrue(result[1].startswith("guide.pdf · "))

    @patch("api.ingestion.ensure_schema")
    @patch("api.ingestion.connect")
    def test_listing_initializes_empty_database_schema(self, connect, ensure_schema):
        connection = connect.return_value.__enter__.return_value
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = []

        self.assertEqual(list_documents(), [])

        ensure_schema.assert_called_once_with(connection)


if __name__ == "__main__":
    unittest.main()
