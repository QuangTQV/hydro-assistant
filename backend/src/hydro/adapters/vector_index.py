"""Hybrid search on Qdrant: dense vectors plus BM25-style sparse terms fused with RRF.

The user's scope (tenant and document groups) is a filter inside every sub-query, so chunks the
user may not read are never returned (YC 6.5.1 item 9).
"""

import uuid
from collections.abc import Sequence

from pydantic import ValidationError
from qdrant_client import QdrantClient
from qdrant_client import models as qm

from hydro.adapters.embeddings import Embedder
from hydro.models.documents import Chunk
from hydro.models.knowledge import RetrievedChunk, SearchScope
from hydro.services.text import sparse_weights

DENSE = "dense"
SPARSE = "keywords"
_POINT_NAMESPACE = uuid.UUID("6f1d0c2e-8a57-4b7e-9d0a-2f3c5e7a9b11")


class IndexContractError(RuntimeError):
    """The index holds data outside the chunk contract."""


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(_POINT_NAMESPACE, chunk_id))


def _sparse(text: str) -> qm.SparseVector:
    weights = sparse_weights(text)
    indices = sorted(weights)
    return qm.SparseVector(indices=indices, values=[weights[i] for i in indices])


def scope_filter(scope: SearchScope) -> qm.Filter:
    return qm.Filter(
        must=[
            qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=scope.tenant_id)),
            qm.FieldCondition(key="group", match=qm.MatchAny(any=sorted(scope.groups))),
        ]
    )


class ChunkIndex:
    def __init__(self, client: QdrantClient, collection: str, dimension: int) -> None:
        self._client = client
        self._collection = collection
        self._dimension = dimension

    def ensure_collection(self) -> None:
        if self._client.collection_exists(self._collection):
            return
        self._client.create_collection(
            self._collection,
            vectors_config={
                DENSE: qm.VectorParams(size=self._dimension, distance=qm.Distance.COSINE)
            },
            sparse_vectors_config={SPARSE: qm.SparseVectorParams(modifier=qm.Modifier.IDF)},
        )
        for field in ("tenant_id", "group", "document_id"):
            self._client.create_payload_index(
                self._collection, field, field_schema=qm.PayloadSchemaType.KEYWORD
            )

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("Each chunk needs exactly one vector")
        points = [
            qm.PointStruct(
                id=point_id(chunk.id),
                vector={DENSE: list(vector), SPARSE: _sparse(chunk.indexed_text)},
                payload=chunk.model_dump(mode="json"),
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        self._client.upsert(self._collection, points=points, wait=True)

    def delete_document(self, tenant_id: str, document_id: str) -> None:
        """Remove every version of a document, e.g. when it is withdrawn or replaced."""
        self._client.delete(
            self._collection,
            points_selector=qm.FilterSelector(
                filter=qm.Filter(
                    must=[
                        qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=tenant_id)),
                        qm.FieldCondition(
                            key="document_id", match=qm.MatchValue(value=document_id)
                        ),
                    ]
                )
            ),
            wait=True,
        )

    def search(
        self,
        query: str,
        query_vector: Sequence[float],
        scope: SearchScope,
        limit: int,
        prefetch: int,
    ) -> list[RetrievedChunk]:
        if not scope.groups:
            return []
        allowed = scope_filter(scope)
        result = self._client.query_points(
            self._collection,
            prefetch=[
                qm.Prefetch(query=list(query_vector), using=DENSE, filter=allowed, limit=prefetch),
                qm.Prefetch(query=_sparse(query), using=SPARSE, filter=allowed, limit=prefetch),
            ],
            query=qm.FusionQuery(fusion=qm.Fusion.RRF),
            query_filter=allowed,
            limit=limit,
            with_payload=True,
        )
        hits: list[RetrievedChunk] = []
        for point in result.points:
            try:
                chunk = Chunk.model_validate(point.payload or {})
            except ValidationError as exc:
                raise IndexContractError(f"Point {point.id} does not hold a valid chunk") from exc
            hits.append(RetrievedChunk(chunk=chunk, score=point.score))
        return hits


class HybridRetriever:
    """Retriever protocol implementation: embeds the query, then searches the chunk index."""

    def __init__(self, embedder: Embedder, index: ChunkIndex, prefetch: int) -> None:
        self._embedder = embedder
        self._index = index
        self._prefetch = prefetch

    def search(self, query: str, scope: SearchScope, limit: int) -> list[RetrievedChunk]:
        if not scope.groups:
            return []
        [vector] = self._embedder.embed([query])
        return self._index.search(query, vector, scope, limit, self._prefetch)
