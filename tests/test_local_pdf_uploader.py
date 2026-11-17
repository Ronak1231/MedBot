import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.local_pdf_uploader import format_elapsed, upload_pdf_to_neon


class LocalPdfUploaderTests(unittest.TestCase):
    def test_formats_elapsed_time_with_minutes_and_hours(self):
        self.assertEqual(format_elapsed(9), "00:09")
        self.assertEqual(format_elapsed(3661), "01:01:01")
        self.assertEqual(format_elapsed(-1), "00:00")

    def test_reads_pdf_and_indexes_directly_with_neon_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "guide.pdf"
            pdf_path.write_bytes(b"%PDF-1.7 sample")
            with patch.dict(os.environ, {"DATABASE_URL": ""}):
                with patch(
                    "scripts.local_pdf_uploader.index_pdf",
                    return_value={"chunks_added": 1},
                ) as index_pdf:
                    result = upload_pdf_to_neon(
                        str(pdf_path),
                        "postgresql://example.invalid/database?sslmode=require",
                    )

                self.assertEqual(
                    os.environ["DATABASE_URL"],
                    "postgresql://example.invalid/database?sslmode=require",
                )

        self.assertEqual(result, {"chunks_added": 1})
        index_pdf.assert_called_once_with("guide.pdf", b"%PDF-1.7 sample")


if __name__ == "__main__":
    unittest.main()
