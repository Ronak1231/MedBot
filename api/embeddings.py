import os
import threading
from functools import lru_cache

from api.settings import LOCAL_EMBEDDING_MODEL, VECTOR_DIMENSION


_embedding_lock = threading.Lock()


@lru_cache(maxsize=1)
def get_embedding_model():
    from fastembed import TextEmbedding

    # Keep the model inside the project dir so the copy downloaded at build time survives
    # (the default /tmp cache is wiped when a Render free instance spins down).
    cache_dir = os.getenv("FASTEMBED_CACHE_PATH") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".fastembed_cache"
    )
    return TextEmbedding(model_name=LOCAL_EMBEDDING_MODEL, threads=1, cache_dir=cache_dir)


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
