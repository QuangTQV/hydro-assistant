from hydro.models.knowledge import RetrievedChunk
from hydro.services.fusion import reciprocal_rank_fusion
from tests.factories import chunk


def _hits(*pages: int) -> list[RetrievedChunk]:
    return [RetrievedChunk(chunk=chunk(f"trang {p}", page=p), score=1.0) for p in pages]


def test_items_found_by_several_queries_rank_first() -> None:
    fused = reciprocal_rank_fusion([_hits(1, 2, 3), _hits(3, 4), _hits(3, 1)])
    assert [hit.chunk.page for hit in fused] == [3, 1, 2, 4]  # 2 and 4 tie; first seen wins
    assert len({hit.chunk.id for hit in fused}) == 4
