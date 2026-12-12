"""
Shared embedding service using singleton pattern
Prevents redundant model loading across services
"""
from functools import lru_cache
from typing import List, Optional, TYPE_CHECKING
from threading import Lock
from app.core.config import settings

if TYPE_CHECKING:
    from langchain_openai import OpenAIEmbeddings
    from sentence_transformers import SentenceTransformer, CrossEncoder


@lru_cache(maxsize=1)
def get_hosted_embeddings() -> "OpenAIEmbeddings":
    """Use OpenAI's embedding model through our existing OpenRouter account."""
    from langchain_openai import OpenAIEmbeddings

    if not settings.OPENROUTER_API_KEY.strip():
        raise RuntimeError("OpenRouter embeddings require OPENROUTER_API_KEY.")
    return OpenAIEmbeddings(
        model="openai/text-embedding-3-small",
        dimensions=512,
        api_key=settings.OPENROUTER_API_KEY,
        base_url="https://openrouter.ai/api/v1",
        check_embedding_ctx_length=False,
        chunk_size=64,
        request_timeout=20.0,
        max_retries=1,
    )


class EmbeddingService:
    """
    Singleton embedding service for generating vector embeddings.
    Loads the model once and reuses it across all requests.
    """

    _instance: Optional['EmbeddingService'] = None
    _model: Optional["SentenceTransformer"] = None
    _reranker: Optional["CrossEncoder"] = None
    _model_lock = Lock()
    _reranker_lock = Lock()

    def __new__(cls) -> 'EmbeddingService':
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def _get_model(self) -> "SentenceTransformer":
        """Lazy load the embedding model"""
        if self._model is None:
            with self._model_lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    self._model = SentenceTransformer(settings.EMBEDDING_MODEL)
        return self._model

    def _get_reranker(self) -> "CrossEncoder":
        """Lazy load the reranker model"""
        if self._reranker is None:
            with self._reranker_lock:
                if self._reranker is None:
                    from sentence_transformers import CrossEncoder

                    self._reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2', local_files_only=True)
        return self._reranker

    def generate_embedding(self, text: str, provider: str = "local") -> List[float]:
        """
        Generate embedding vector for text.
        Returns list of floats compatible with Qdrant.
        """
        if provider == "openrouter":
            return get_hosted_embeddings().embed_query(text)
        model = self._get_model()
        embedding = model.encode(text, convert_to_numpy=True)
        return embedding.tolist()

    def generate_embeddings_batch(self, texts: List[str], provider: str = "local") -> List[List[float]]:
        """
        Generate embeddings for multiple texts efficiently.
        """
        if provider == "openrouter":
            return get_hosted_embeddings().embed_documents(texts)
        model = self._get_model()
        embeddings = model.encode(texts, convert_to_numpy=True, batch_size=32)
        return embeddings.tolist()

    def rerank_pairs(self, pairs: List[List[str]]) -> List[float]:
        """
        Rerank query-document pairs using the cross encoder model.
        """
        model = self._get_reranker()
        scores = model.predict(pairs)
        return [float(score) for score in scores]


# Global singleton instance
_embedding_service: Optional[EmbeddingService] = None


def get_embedding_service() -> EmbeddingService:
    """Get the singleton embedding service instance"""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
