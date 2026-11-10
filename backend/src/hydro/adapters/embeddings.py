"""Dense embeddings from an OpenAI-compatible endpoint (LLM gateway or a local bge-m3 server)."""

from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ValidationError

from hydro.config import Settings


class EmbeddingError(RuntimeError):
    """The embedding service failed or returned an unexpected result."""


class _Item(BaseModel):
    index: int
    embedding: list[float]


class _Response(BaseModel):
    data: list[_Item]


class Embedder:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._model = settings.embedding_model
        self._dimension = settings.embedding_dimension
        self._batch = settings.embedding_batch_size
        self._client = client or httpx.Client(
            base_url=settings.embedding_base_url,
            headers={"Authorization": f"Bearer {settings.embedding_api_key.get_secret_value()}"},
            timeout=60.0,
        )

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch):
            vectors.extend(self._embed_batch(texts[start : start + self._batch]))
        return vectors

    def _embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        try:
            response = self._client.post(
                "/embeddings", json={"model": self._model, "input": list(texts)}
            )
            response.raise_for_status()
            parsed = _Response.model_validate_json(response.content)
        except (httpx.HTTPError, ValidationError) as exc:
            raise EmbeddingError("Embedding request failed") from exc
        items = sorted(parsed.data, key=lambda item: item.index)
        if len(items) != len(texts):
            raise EmbeddingError(f"Expected {len(texts)} embeddings, got {len(items)}")
        for item in items:
            if len(item.embedding) != self._dimension:
                raise EmbeddingError(
                    f"Embedding dimension {len(item.embedding)} != configured {self._dimension}"
                )
        return [item.embedding for item in items]
