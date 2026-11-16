import hashlib
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app, deduplicate_evidence


class EvidenceDeduplicationTests(unittest.TestCase):
    def test_merges_chunks_from_same_book_page_but_keeps_other_pages(self):
        evidence = [
            {"source": "Medical_book.pdf", "title": "Medical book", "page": 4, "content": "First chunk."},
            {"source": "Medical_book.pdf", "title": "Medical book", "page": 4, "content": "Second chunk."},
            {"source": "Medical_book.pdf", "title": "Medical book", "page": 5, "content": "Next page."},
        ]

        result = deduplicate_evidence(evidence)

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["content"], "First chunk. Second chunk.")
        self.assertEqual(result[1]["page"], 5)

    def test_chat_returns_cited_sources(self):
        with (
            patch("api.main.embed_text", return_value=[0.0] * 384),
            patch(
                "api.main.search_documents",
                return_value=[
                    {
                        "source": "Medical_book.pdf",
                        "title": "Medical book",
                        "page": 8,
                        "content": "Evidence from the uploaded book.",
                    }
                ],
            ),
            patch(
                "api.main.search_pubmed",
                return_value=[
                    {
                        "source": "PubMed",
                        "title": "Research summary",
                        "url": "https://pubmed.ncbi.nlm.nih.gov/123/",
                        "page": None,
                        "content": "Evidence from a study.",
                    }
                ],
            ),
            patch("api.main.search_medlineplus", return_value=[]),
            patch("api.main.generate_answer", return_value="A cautious answer [1]."),
            patch("api.main.save_chat_exchange") as save_chat_exchange,
        ):
            response = TestClient(app).post(
                "/api/chat",
                headers={"X-Chat-Session": "a" * 43},
                json={"message": "What does this health topic mean?"},
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["answer"], "A cautious answer [1].")
        self.assertEqual([source["source"] for source in body["sources"]], ["Medical_book.pdf", "PubMed"])
        self.assertEqual(body["sources"][0]["page"], 8)
        save_chat_exchange.assert_called_once()
        self.assertEqual(
            save_chat_exchange.call_args.args[0],
            hashlib.sha256(("a" * 43).encode("ascii")).hexdigest(),
        )

    def test_chat_requires_a_valid_browser_session(self):
        response = TestClient(app).post("/api/chat", json={"message": "A general question"})

        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
