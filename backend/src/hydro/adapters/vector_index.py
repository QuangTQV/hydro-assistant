"""Hybrid search on Qdrant: dense vectors plus BM25-style sparse terms fused with RRF.

The user's scope (tenant and document groups) is a filter inside every sub-query, so chunks the
user may not read are never returned (YC 6.5.1 item 9).
"""

import logging
import uuid
from collections.abc import Callable, Sequence

from pydantic import ValidationError
from qdrant_client import QdrantClient
from qdrant_client import models as qm

from hydro.adapters.embeddings import Embedder
from hydro.adapters.llm import LlmError
from hydro.config import Settings
from hydro.models.documents import Chunk
from hydro.models.knowledge import RetrievedChunk, SearchScope
from hydro.services.fusion import reciprocal_rank_fusion
from hydro.services.knowledge import Reranker, reranked
from hydro.services.text import sparse_weights

logger = logging.getLogger(__name__)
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


def _scope_conditions(scope: SearchScope) -> list[qm.Condition]:
    return [
        qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=scope.tenant_id)),
        qm.FieldCondition(key="group", match=qm.MatchAny(any=sorted(scope.groups))),
    ]


def scope_filter(scope: SearchScope) -> qm.Filter:
    return qm.Filter(must=_scope_conditions(scope))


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
        self._client.create_payload_index(
            self._collection, "page", field_schema=qm.PayloadSchemaType.INTEGER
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
        return [
            RetrievedChunk(chunk=_chunk(point.id, point.payload), score=point.score)
            for point in result.points
        ]

    def chunks_on_pages(
        self, scope: SearchScope, document_id: str, version: int, pages: Sequence[int]
    ) -> list[Chunk]:
        """All chunks of the given pages of one document version, within the user's scope."""
        if not scope.groups or not pages:
            return []
        condition = qm.Filter(
            must=[
                *_scope_conditions(scope),
                qm.FieldCondition(key="document_id", match=qm.MatchValue(value=document_id)),
                qm.FieldCondition(key="version", match=qm.MatchValue(value=version)),
                qm.FieldCondition(key="page", match=qm.MatchAny(any=list(pages))),
            ]
        )
        points, _ = self._client.scroll(
            self._collection, scroll_filter=condition, limit=64, with_payload=True
        )
        chunks = [_chunk(point.id, point.payload) for point in points]
        return sorted(chunks, key=lambda c: (c.page, c.part))


def _chunk(point_id_: object, payload: object) -> Chunk:
    try:
        return Chunk.model_validate(payload or {})
    except ValidationError as exc:
        raise IndexContractError(f"Point {point_id_} does not hold a valid chunk") from exc


def with_neighbors(
    hits: Sequence[RetrievedChunk],
    neighbors: Callable[[RetrievedChunk, list[int]], list[Chunk]],
    neighbor_pages: int,
    neighbor_hits: int,
    max_chunks: int,
) -> list[RetrievedChunk]:
    """Ranked hits, each of the best ones followed by its adjacent pages. Every ranked hit is
    kept; neighbors only fill the room left under max_chunks, so they never crowd out a hit."""
    ranked = list({hit.chunk.id: hit for hit in hits}.values())[:max_chunks]
    room = max_chunks - len(ranked)
    seen = {hit.chunk.id for hit in ranked}
    extra: dict[str, list[RetrievedChunk]] = {}
    for hit in ranked[:neighbor_hits]:
        if room <= 0 or not neighbor_pages:
            break
        page = hit.chunk.page
        # The hit's own page is included: a long page is split into parts that belong together.
        wanted = [
            p for offset in range(-neighbor_pages, neighbor_pages + 1) if (p := page + offset) >= 1
        ]
        for chunk in neighbors(hit, wanted):
            if room > 0 and chunk.id not in seen:
                seen.add(chunk.id)
                extra.setdefault(hit.chunk.id, []).append(RetrievedChunk(chunk=chunk, score=0.0))
                room -= 1
    result: list[RetrievedChunk] = []
    for hit in ranked:
        result.append(hit)
        result.extend(extra.get(hit.chunk.id, []))
    return result


class HybridRetriever:
    """Retriever protocol implementation: embeds the query, then searches the chunk index."""

    def __init__(
        self,
        embedder: Embedder,
        index: ChunkIndex,
        settings: Settings,
        reranker: Reranker | None = None,
    ) -> None:
        self._embedder = embedder
        self._index = index
        self._settings = settings
        self._reranker = reranker

    def search(
        self, queries: Sequence[str], scope: SearchScope, limit: int
    ) -> list[RetrievedChunk]:
        if not scope.groups or not queries:
            return []
        vectors = self._embedder.embed(list(queries))
        prefetch = self._settings.retrieval_prefetch
        rankings = [
            self._index.search(query, vector, scope, limit, prefetch)
            for query, vector in zip(queries, vectors, strict=True)
        ]
        fused = reciprocal_rank_fusion(rankings)
        if self._reranker is not None:
            candidates = fused[: self._settings.rerank_candidates]
            try:
                chosen = self._reranker.rerank(queries[0], [h.chunk for h in candidates])
            except LlmError:
                logger.warning("rerank unavailable, using fused order")
                chosen = []
            hits = reranked(candidates, chosen, limit)
        else:
            hits = fused[:limit]

        def neighbors(hit: RetrievedChunk, pages: list[int]) -> list[Chunk]:
            chunk = hit.chunk
            return self._index.chunks_on_pages(scope, chunk.document_id, chunk.version, pages)

        return with_neighbors(
            hits,
            neighbors,
            self._settings.neighbor_pages,
            self._settings.neighbor_hits,
            self._settings.context_max_chunks,
        )
