import hashlib
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app, deduplicate_evidence, gemini_error_detail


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
                        "similarity": 0.7,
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
            patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}),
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

    def test_chat_answers_from_high_confidence_neon_match_without_external_apis(self):
        with (
            patch("api.main.embed_text", return_value=[0.0] * 384),
            patch(
                "api.main.search_documents",
                return_value=[
                    {
                        "source": "Medical_book.pdf",
                        "title": "Medical book",
                        "page": 8,
                        "content": "A hernia is a bulge caused by tissue pushing through a weakened area.",
                        "similarity": 0.91,
                    }
                ],
            ),
            patch("api.main.search_pubmed") as search_pubmed,
            patch("api.main.search_medlineplus") as search_medlineplus,
            patch("api.main.generate_answer") as generate_answer,
            patch("api.main.save_chat_exchange") as save_chat_exchange,
        ):
            response = TestClient(app).post(
                "/api/chat",
                headers={"X-Chat-Session": "b" * 43},
                json={"message": "What is a hernia?"},
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("A hernia is a bulge", body["answer"])
        self.assertEqual(body["sources"][0]["page"], 8)
        search_pubmed.assert_not_called()
        search_medlineplus.assert_not_called()
        generate_answer.assert_not_called()
        save_chat_exchange.assert_called_once()

    def test_gemini_errors_are_reported_without_exposing_provider_details(self):
        class ProviderError(Exception):
            def __init__(self, code, message):
                super().__init__(message)
                self.code = code

        invalid_key = ProviderError(400, "API key not valid: secret value")
        overloaded = ProviderError(503, "temporary provider detail")
        unsupported_region = ProviderError(
            400,
            "400 FAILED_PRECONDITION. {'error': {'code': 400, 'message': 'User location is not supported for the API use.'}}",
        )
        missing_model = ProviderError(404, "models/gemini-3.5-flash-lite is not found")

        self.assertIn(
            "not configured",
            gemini_error_detail(RuntimeError("GEMINI_API_KEY is not configured.")),
        )
        self.assertIn("rejected its API key", gemini_error_detail(invalid_key))
        self.assertNotIn("secret value", gemini_error_detail(invalid_key))
        self.assertIn("temporarily unavailable", gemini_error_detail(overloaded))
        self.assertIn("region", gemini_error_detail(unsupported_region))
        self.assertIn("gemini-3.5-flash-lite", gemini_error_detail(missing_model))

    def test_chat_reports_missing_gemini_key_before_external_search(self):
        with (
            patch("api.main.embed_text", return_value=[0.0] * 384),
            patch(
                "api.main.search_documents",
                return_value=[
                    {
                        "source": "Medical_book.pdf",
                        "title": "Medical book",
                        "page": 8,
                        "content": "A related passage.",
                        "similarity": 0.5,
                    }
                ],
            ),
            patch("api.main.search_pubmed") as search_pubmed,
            patch("api.main.search_medlineplus") as search_medlineplus,
            patch.dict("os.environ", {"GEMINI_API_KEY": ""}),
        ):
            response = TestClient(app).post(
                "/api/chat",
                headers={"X-Chat-Session": "c" * 43},
                json={"message": "A question without a strong book match"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.json()["detail"])
        search_pubmed.assert_not_called()
        search_medlineplus.assert_not_called()

    def test_chat_requires_a_valid_browser_session(self):
        response = TestClient(app).post("/api/chat", json={"message": "A general question"})

        self.assertEqual(response.status_code, 401)

    def test_chat_understands_follow_up_with_previous_context(self):
        previous_history = [
            {"role": "user", "text": "What is acne?", "sources": [], "warnings": []},
            {"role": "assistant", "text": "Acne is a skin disease characterized by pimples.", "sources": [], "warnings": []},
        ]
        with (
            patch("api.main.load_chat_history", return_value=previous_history),
            patch("api.main.embed_text", return_value=[0.0] * 384) as embed_text_mock,
            patch("api.main.search_documents", return_value=[]),
            patch(
                "api.main.search_pubmed",
                return_value=[
                    {
                        "source": "PubMed",
                        "title": "Acne therapy review",
                        "url": "https://pubmed.ncbi.nlm.nih.gov/999/",
                        "page": None,
                        "content": "Topical retinoids and benzoyl peroxide treat acne.",
                    }
                ],
            ) as search_pubmed_mock,
            patch("api.main.search_medlineplus", return_value=[]),
            patch("api.main.generate_answer", return_value="You can treat acne with benzoyl peroxide [1].") as generate_answer_mock,
            patch("api.main.save_chat_exchange"),
            patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}),
        ):
            response = TestClient(app).post(
                "/api/chat",
                headers={"X-Chat-Session": "d" * 43},
                json={"message": "how to treat it?"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "You can treat acne with benzoyl peroxide [1].")
        # Check that generate_answer received history
        generate_answer_mock.assert_called_once()
        _, kwargs = generate_answer_mock.call_args
        self.assertEqual(kwargs.get("history"), previous_history)
        # Check that search query was contextualized to mention acne
        searched_term = search_pubmed_mock.call_args.args[0].lower()
        self.assertIn("acne", searched_term)


if __name__ == "__main__":
    unittest.main()
