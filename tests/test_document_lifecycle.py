import pytest

from hydro.models.auth import User
from hydro.models.documents import Classification, DocumentRecord, VersionRecord
from hydro.models.knowledge import SearchScope
from hydro.services.documents import LifecycleError, can_read, check_approval, check_upload


def _version(status: str = "pending", uploaded_by: str = "a") -> VersionRecord:
    return VersionRecord.model_validate(
        {
            "tenant_id": "t",
            "document_id": "D",
            "version": 1,
            "sha256": "a" * 64,
            "filename": "d.pdf",
            "size_bytes": 1,
            "status": status,
            "uploaded_by": uploaded_by,
            "approved_by": None,
            "error": None,
        }
    )


def _approver(user_id: str) -> User:
    return User(id=user_id, tenant_id="t", name=user_id, roles=frozenset({"phe_duyet_tai_lieu"}))


def test_forbidden_documents_cannot_be_uploaded() -> None:
    with pytest.raises(LifecycleError):
        check_upload(Classification.FORBIDDEN)


def test_uploader_cannot_approve_own_upload_when_four_eyes_is_on() -> None:
    with pytest.raises(LifecycleError):
        check_approval(_version(uploaded_by="a"), _approver("a"), separate_approver=True)
    check_approval(_version(uploaded_by="a"), _approver("a"), separate_approver=False)


def test_only_pending_versions_can_be_approved() -> None:
    with pytest.raises(LifecycleError):
        check_approval(_version(status="indexed"), _approver("b"), separate_approver=True)


def test_readers_need_group_tenant_and_indexed_status() -> None:
    document = DocumentRecord.model_validate(
        {
            "tenant_id": "t",
            "id": "D",
            "title": "x",
            "group": "van_hanh",
            "classification": "allowed",
            "status": "indexed",
            "current_version": 1,
            "created_by": "a",
        }
    )
    assert can_read(document, SearchScope(tenant_id="t", groups=frozenset({"van_hanh"})))
    assert not can_read(document, SearchScope(tenant_id="t", groups=frozenset({"hanh_chinh"})))
    assert not can_read(document, SearchScope(tenant_id="x", groups=frozenset({"van_hanh"})))
    withdrawn = document.model_copy(update={"status": "withdrawn"})
    assert not can_read(withdrawn, SearchScope(tenant_id="t", groups=frozenset({"van_hanh"})))
