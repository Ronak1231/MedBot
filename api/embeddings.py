import threading
from functools import lru_cache

from api.settings import LOCAL_EMBEDDING_MODEL, VECTOR_DIMENSION


_embedding_lock = threading.Lock()


@lru_cache(maxsize=1)
def get_embedding_model():
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=LOCAL_EMBEDDING_MODEL, threads=1)


def embed_texts(texts):
    if not texts:
        return []
    with _embedding_lock:
        vectors = [
            vector.tolist()
            for vector in get_embedding_model().embed(texts, batch_size=32)
        ]
    if len(vectors) != len(texts):
        raise RuntimeError("The local embedding model returned an unexpected number of vectors.")
    if any(len(vector) != VECTOR_DIMENSION for vector in vectors):
        raise RuntimeError("The local embedding model returned vectors with an unexpected dimension.")
    return vectors


def embed_text(text):
    return embed_texts([text])[0]
