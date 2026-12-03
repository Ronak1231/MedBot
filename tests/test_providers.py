import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai import errors as genai_errors

from api.embeddings import embed_texts
from api.providers import generate_answer


class EmbeddingBatchTests(unittest.TestCase):
    @patch("api.embeddings.get_embedding_model")
    def test_sends_batch_to_local_model_and_returns_vectors(self, get_model):
        vectors = [[0.1] * 384, [0.2] * 384]
        model = Mock()
        model.embed.return_value = iter(
            [SimpleNamespace(tolist=lambda vector=vector: vector) for vector in vectors]
        )
        get_model.return_value = model

        result = embed_texts(["first passage", "second passage"])

        self.assertEqual(result, vectors)
        model.embed.assert_called_once_with(
            ["first passage", "second passage"],
            batch_size=32,
        )

    @patch("api.embeddings.get_embedding_model")
    def test_empty_batch_does_not_load_model(self, get_model):
        self.assertEqual(embed_texts([]), [])
        get_model.assert_not_called()

    @patch("api.embeddings.get_embedding_model")
    def test_rejects_vectors_with_unexpected_dimensions(self, get_model):
        model = Mock()
        model.embed.return_value = iter(
            [SimpleNamespace(tolist=lambda: [0.1] * 768)]
        )
        get_model.return_value = model

        with self.assertRaisesRegex(RuntimeError, "unexpected dimension"):
            embed_texts(["passage"])


class ProviderFallbackTests(unittest.TestCase):
    def setUp(self):
        self.evidence = [{"title": "Acne overview", "source": "MedlinePlus", "content": "Acne affects hair follicles."}]

    def test_falls_back_to_groq_when_gemini_fails_with_region_error(self):
        gemini_client = Mock()
        gemini_client.models.generate_content.side_effect = genai_errors.ClientError(
            400,
            {"error": {"code": 400, "message": "User location is not supported for the API use.", "status": "FAILED_PRECONDITION"}},
        )
        groq_response = Mock()
        groq_response.json.return_value = {
            "choices": [{"message": {"content": "Acne involves clogged hair follicles [1]."}}]
        }

        with (
            patch("api.providers.get_gemini_client", return_value=gemini_client),
            patch("api.providers.requests.post", return_value=groq_response) as post_mock,
            patch.dict(os.environ, {"GEMINI_API_KEY": "g-key", "GROQ_API_KEY": "q-key"}, clear=False),
        ):
            answer = generate_answer("What is acne?", self.evidence)

        self.assertEqual(answer, "Acne involves clogged hair follicles [1].")
        post_mock.assert_called_once()

    def test_uses_groq_directly_when_only_groq_key_is_configured(self):
        groq_response = Mock()
        groq_response.json.return_value = {
            "choices": [{"message": {"content": "General acne info [1]."}}]
        }

        with (
            patch("api.providers.requests.post", return_value=groq_response) as post_mock,
            patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": "q-key"}, clear=False),
        ):
            answer = generate_answer("What is acne?", self.evidence)

        self.assertEqual(answer, "General acne info [1].")
        post_mock.assert_called_once()

    def test_retries_without_thinking_config_if_flash_model_rejects_it(self):
        gemini_client = Mock()
        gemini_client.models.generate_content.side_effect = [
            genai_errors.ClientError(
                400,
                {"error": {"code": 400, "message": "Thinking budget is not supported for this model."}},
            ),
            SimpleNamespace(text="Acne answer [1].", candidates=[]),
        ]

        with (
            patch("api.providers.get_gemini_client", return_value=gemini_client),
            patch.dict(os.environ, {"GEMINI_API_KEY": "g-key", "GEMINI_MODEL": "gemini-3.5-flash-lite", "GROQ_API_KEY": ""}, clear=False),
        ):
            answer = generate_answer("What is acne?", self.evidence)

        self.assertEqual(answer, "Acne answer [1].")
        self.assertEqual(gemini_client.models.generate_content.call_count, 2)

    def test_falls_back_to_supported_gemini_model_on_404(self):
        gemini_client = Mock()
        gemini_client.models.generate_content.side_effect = [
            genai_errors.ClientError(
                404,
                {"error": {"code": 404, "message": "models/gemini-2.5-flash is not found"}},
            ),
            SimpleNamespace(text="Fallback model answer [1].", candidates=[]),
        ]

        with (
            patch("api.providers.get_gemini_client", return_value=gemini_client),
            patch("api.providers._discover_gemini_models", return_value=()),
            patch.dict(os.environ, {"GEMINI_API_KEY": "g-key", "GEMINI_MODEL": "gemini-2.5-flash", "GROQ_API_KEY": ""}, clear=False),
        ):
            answer = generate_answer("What is acne?", self.evidence)

        self.assertEqual(answer, "Fallback model answer [1].")
        self.assertEqual(gemini_client.models.generate_content.call_count, 2)
        second_call_model = gemini_client.models.generate_content.call_args_list[1].kwargs["model"]
        self.assertEqual(second_call_model, "gemini-3.5-flash-lite")

    def test_discovers_gemini_models_when_candidates_return_404(self):
        gemini_client = Mock()
        gemini_client.models.list.return_value = [
            SimpleNamespace(name="models/gemini-4.0-flash", supported_actions=["generateContent"]),
        ]
        not_found = genai_errors.ClientError(
            404,
            {"error": {"code": 404, "message": "model is not found"}},
        )
        gemini_client.models.generate_content.side_effect = [
            not_found,
            not_found,
            not_found,
            not_found,
            SimpleNamespace(text="Discovered model answer [1].", candidates=[]),
        ]

        from api.providers import _discover_gemini_models
        _discover_gemini_models.cache_clear()
        with (
            patch("api.providers.get_gemini_client", return_value=gemini_client),
            patch.dict(os.environ, {"GEMINI_API_KEY": "g-key", "GEMINI_MODEL": "gemini-3.5-flash-lite", "GROQ_API_KEY": ""}, clear=False),
        ):
            answer = generate_answer("What is acne?", self.evidence)

        self.assertEqual(answer, "Discovered model answer [1].")
        self.assertEqual(gemini_client.models.generate_content.call_args_list[-1].kwargs["model"], "gemini-4.0-flash")


if __name__ == "__main__":
    unittest.main()
