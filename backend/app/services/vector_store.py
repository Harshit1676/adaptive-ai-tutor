"""Share a Qdrant connection and serialize access to the embedded store."""

from contextlib import contextmanager, nullcontext
from threading import RLock

from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import Distance, VectorParams

from app.core.config import settings

_client: QdrantClient | None = None
_lock = RLock()


@contextmanager
def vector_store():
    global _client
    embedded = settings.QDRANT_URL == "local"
    with _lock:
        if _client is None:
            if embedded:
                _client = QdrantClient(path=settings.QDRANT_PATH, force_disable_check_same_thread=True)
            else:
                _client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY)
        client = _client
    with _lock if embedded else nullcontext():
        yield client


def collection_for_provider(provider: str) -> str:
    if provider == "openrouter":
        return f"{settings.QDRANT_COLLECTION_NAME}_openai_3_small_512"
    return settings.QDRANT_COLLECTION_NAME


def ensure_collection(client: QdrantClient, collection: str, dimensions: int) -> None:
    if client.collection_exists(collection):
        return
    try:
        client.create_collection(collection, vectors_config=VectorParams(size=dimensions, distance=Distance.COSINE))
    except UnexpectedResponse as error:
        if error.status_code != 409 or not client.collection_exists(collection):
            raise


def close_vector_store() -> None:
    global _client
    with _lock:
        if _client is not None:
            _client.close()
            _client = None
