import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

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


if __name__ == "__main__":
    unittest.main()
