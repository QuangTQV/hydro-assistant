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
