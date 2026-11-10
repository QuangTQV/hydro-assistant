"""Document lifecycle rules: upload, four-eyes approval, indexing, withdrawal (YC 6.5.1 item 10)."""

from hydro.models.auth import User
from hydro.models.documents import Classification, DocumentRecord, VersionRecord
from hydro.models.knowledge import SearchScope


class LifecycleError(ValueError):
    """The requested lifecycle step is not allowed in the current state."""


def check_upload(classification: Classification) -> None:
    if classification is Classification.FORBIDDEN:
        raise LifecycleError("Tài liệu thuộc nhóm không được nạp lên nền tảng")


def check_approval(version: VersionRecord, approver: User, separate_approver: bool) -> None:
    if version.status != "pending":
        raise LifecycleError(f"Phiên bản đang ở trạng thái {version.status}, không thể phê duyệt")
    if separate_approver and version.uploaded_by == approver.id:
        raise LifecycleError("Người phê duyệt phải khác người tải tài liệu lên")


def check_withdrawal(document: DocumentRecord) -> None:
    if document.status == "withdrawn":
        raise LifecycleError("Tài liệu đã được thu hồi")


def can_read(document: DocumentRecord, scope: SearchScope) -> bool:
    return (
        document.tenant_id == scope.tenant_id
        and document.group in scope.groups
        and document.status == "indexed"
    )
