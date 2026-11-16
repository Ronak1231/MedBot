import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from api.embeddings import embed_texts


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


if __name__ == "__main__":
    unittest.main()
