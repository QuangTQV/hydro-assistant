"""Hybrid search on an in-memory Qdrant: permissions are enforced inside the query."""

from qdrant_client import QdrantClient

from hydro.adapters.vector_index import ChunkIndex
from hydro.models.knowledge import SearchScope
from tests.factories import chunk

DIM = 4


def _index() -> ChunkIndex:
    index = ChunkIndex(QdrantClient(":memory:"), "test", DIM)
    index.ensure_collection()
    chunks = [
        chunk("Nhiệt độ bạc hướng tổ máy vượt ngưỡng: giảm tải", page=1),
        chunk("Áp lực dầu điều tốc thấp: kiểm tra bơm dầu", page=2),
        chunk("Nhiệt độ bạc hướng: quy chế khen thưởng", page=3, group="hanh_chinh", doc="QC-01"),
    ]
    vectors = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]]
    index.upsert(chunks, vectors)
    return index


def test_keyword_and_vector_hits_stay_inside_the_scope() -> None:
    index = _index()
    scope = SearchScope(tenant_id="default", groups=frozenset({"van_hanh"}))
    hits = index.search("nhiệt độ bạc hướng", [1.0, 0.0, 0.0, 0.0], scope, 5, 10)
    assert hits[0].chunk.page == 1
    assert all(hit.chunk.group == "van_hanh" for hit in hits)


def test_other_tenant_sees_nothing() -> None:
    scope = SearchScope(tenant_id="khac", groups=frozenset({"van_hanh"}))
    assert _index().search("bạc hướng", [1.0, 0.0, 0.0, 0.0], scope, 5, 10) == []


def test_withdrawn_document_disappears_from_search() -> None:
    index = _index()
    index.delete_document("default", "QT-VH-01")
    scope = SearchScope(tenant_id="default", groups=frozenset({"van_hanh"}))
    assert index.search("bạc hướng", [1.0, 0.0, 0.0, 0.0], scope, 5, 10) == []


def test_neighbor_pages_follow_the_best_hits_without_duplicates() -> None:
    from hydro.adapters.vector_index import with_neighbors
    from hydro.models.documents import Chunk
    from hydro.models.knowledge import RetrievedChunk

    hits = [RetrievedChunk(chunk=chunk("a", page=5), score=1.0)]
    hits.append(RetrievedChunk(chunk=chunk("b", page=6), score=0.5))

    def neighbors(hit: RetrievedChunk, pages: list[int]) -> list[Chunk]:
        return [chunk(f"p{p}", page=p) for p in pages]

    result = with_neighbors(hits, neighbors, neighbor_pages=1, neighbor_hits=1, max_chunks=10)
    assert [r.chunk.page for r in result] == [5, 4, 6]


def test_chunks_on_pages_respects_scope() -> None:
    index = _index()
    allowed = SearchScope(tenant_id="default", groups=frozenset({"van_hanh"}))
    other = SearchScope(tenant_id="default", groups=frozenset({"hanh_chinh"}))
    assert [c.page for c in index.chunks_on_pages(allowed, "QT-VH-01", 1, [1, 2])] == [1, 2]
    assert index.chunks_on_pages(other, "QT-VH-01", 1, [1, 2]) == []


def test_neighbors_never_crowd_out_ranked_hits() -> None:
    from hydro.adapters.vector_index import with_neighbors
    from hydro.models.documents import Chunk
    from hydro.models.knowledge import RetrievedChunk

    hits = [
        RetrievedChunk(chunk=chunk(f"h{p}", page=p, doc=doc), score=1.0)
        for doc, p in [("QC", 6), ("QC", 19), ("KHI", 26), ("KHI", 27)]
    ]

    def neighbors(hit: RetrievedChunk, pages: list[int]) -> list[Chunk]:
        return [chunk(f"n{p}", page=p, doc=hit.chunk.document_id) for p in pages]

    result = with_neighbors(hits, neighbors, neighbor_pages=1, neighbor_hits=3, max_chunks=6)
    pages = [(r.chunk.document_id, r.chunk.page) for r in result]
    assert ("KHI", 26) in pages and ("KHI", 27) in pages
    assert pages == [("QC", 6), ("QC", 5), ("QC", 7), ("QC", 19), ("KHI", 26), ("KHI", 27)]


def test_other_parts_of_a_hit_page_are_added() -> None:
    from hydro.adapters.vector_index import with_neighbors
    from hydro.models.documents import Chunk
    from hydro.models.knowledge import RetrievedChunk

    second_part = chunk("(2) Sampling", page=26).model_copy(update={"id": "D:v1:p26:1", "part": 1})
    first_part = chunk("(1) Preparation", page=26)

    def neighbors(hit: RetrievedChunk, pages: list[int]) -> list[Chunk]:
        assert 26 in pages
        return [first_part, second_part]

    result = with_neighbors(
        [RetrievedChunk(chunk=second_part, score=1.0)], neighbors, 1, 1, max_chunks=5
    )
    assert [r.chunk.text for r in result] == ["(2) Sampling", "(1) Preparation"]
