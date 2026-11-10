"""Reciprocal rank fusion of several ranked result lists."""

from collections.abc import Sequence

from hydro.models.knowledge import RetrievedChunk


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[RetrievedChunk]], k: int = 60
) -> list[RetrievedChunk]:
    scores: dict[str, float] = {}
    first: dict[str, RetrievedChunk] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking):
            scores[hit.chunk.id] = scores.get(hit.chunk.id, 0.0) + 1.0 / (k + rank + 1)
            first.setdefault(hit.chunk.id, hit)
    ordered = sorted(scores, key=lambda chunk_id: -scores[chunk_id])
    return [RetrievedChunk(chunk=first[cid].chunk, score=scores[cid]) for cid in ordered]
