import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from google.genai.errors import ClientError
from api.providers import embed_texts


class EmbeddingBatchTests(unittest.TestCase):
    @patch("api.providers.get_gemini_client")
    def test_sends_batch_and_returns_each_vector(self, get_client):
        vectors = [[0.1] * 768, [0.2] * 768]
        client = Mock()
        client.models.embed_content.return_value = SimpleNamespace(
            embeddings=[SimpleNamespace(values=vector) for vector in vectors]
        )
        get_client.return_value = client

        result = embed_texts(["first passage", "second passage"], "RETRIEVAL_DOCUMENT")

        self.assertEqual(result, vectors)
        self.assertEqual(client.models.embed_content.call_args.kwargs["contents"], ["first passage", "second passage"])

    @patch("api.providers.get_gemini_client")
    def test_paces_embedding_requests(self, get_client):
        response = SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1] * 768)])
        client = Mock()
        client.models.embed_content.return_value = response
        get_client.return_value = client
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds

        with (
            patch("api.providers._last_embed_request_at", None),
            patch("api.providers.time.monotonic", side_effect=lambda: clock[0]),
            patch("api.providers.time.sleep", side_effect=sleep) as sleep_mock,
        ):
            embed_texts(["first passage"], "RETRIEVAL_DOCUMENT")
            embed_texts(["second passage"], "RETRIEVAL_DOCUMENT")

        sleep_mock.assert_has_calls([call(0.75)])

    @patch("api.providers.get_gemini_client")
    def test_retries_rate_limited_embedding_after_provider_delay(self, get_client):
        response = SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1] * 768)])
        rate_limit = ClientError(
            429,
            {
                "error": {
                    "status": "RESOURCE_EXHAUSTED",
                    "details": [
                        {
                            "@type": "type.googleapis.com/google.rpc.RetryInfo",
                            "retryDelay": "36s",
                        }
                    ],
                }
            },
        )
        client = Mock()
        client.models.embed_content.side_effect = [rate_limit, response]
        get_client.return_value = client
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds

        with (
            patch("api.providers._last_embed_request_at", None),
            patch("api.providers.time.monotonic", side_effect=lambda: clock[0]),
            patch("api.providers.time.sleep", side_effect=sleep) as sleep_mock,
        ):
            result = embed_texts(["passage"], "RETRIEVAL_DOCUMENT")

        self.assertEqual(result, [[0.1] * 768])
        self.assertEqual(client.models.embed_content.call_count, 2)
        sleep_mock.assert_called_once_with(37.0)


if __name__ == "__main__":
    unittest.main()
