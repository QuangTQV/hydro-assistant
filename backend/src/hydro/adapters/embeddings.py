"""Dense embeddings from an OpenAI-compatible endpoint (LLM gateway or a local bge-m3 server)."""

from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ValidationError

from hydro.adapters.provider import embedding_access
from hydro.adapters.usage import record_usage
from hydro.config import Settings
from hydro.models.knowledge import ModelUsage


class EmbeddingError(RuntimeError):
    """The embedding service failed or returned an unexpected result."""


class _Item(BaseModel):
    index: int
    embedding: list[float]


class _Usage(BaseModel):
    prompt_tokens: int = 0


class _Response(BaseModel):
    data: list[_Item]
    usage: _Usage | None = None


class Embedder:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._model = settings.embedding_model
        self._dimension = settings.embedding_dimension
        self._batch = settings.embedding_batch_size
        self._client = client or embedding_access(settings).client(timeout=60.0)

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
                "embeddings",
                json={"model": self._model, "input": list(texts), "dimensions": self._dimension},
            )
            response.raise_for_status()
            parsed = _Response.model_validate_json(response.content)
        except (httpx.HTTPError, ValidationError) as exc:
            raise EmbeddingError("Embedding request failed") from exc
        record_usage(
            ModelUsage(
                task="embedding",
                model=self._model,
                prompt_tokens=parsed.usage.prompt_tokens if parsed.usage else 0,
                completion_tokens=0,
            )
        )
        items = sorted(parsed.data, key=lambda item: item.index)
        if len(items) != len(texts):
            raise EmbeddingError(f"Expected {len(texts)} embeddings, got {len(items)}")
        for item in items:
            if len(item.embedding) != self._dimension:
                raise EmbeddingError(
                    f"Embedding dimension {len(item.embedding)} != configured {self._dimension}"
                )
        return [item.embedding for item in items]
