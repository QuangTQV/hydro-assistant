"""Content-addressed storage of original uploaded files (local disk; swap for S3/MinIO later)."""

from pathlib import Path


class FileStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, tenant_id: str, sha256: str) -> Path:
        if len(sha256) != 64 or not all(ch in "0123456789abcdef" for ch in sha256):
            raise ValueError("Invalid content hash")
        path = (self._root / "originals" / tenant_id / sha256[:2] / sha256).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("Storage path escapes its root")
        return path

    def put(self, tenant_id: str, sha256: str, data: bytes) -> None:
        path = self._path(tenant_id, sha256)
        if path.exists():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".part")
        temporary.write_bytes(data)
        temporary.replace(path)

    def get(self, tenant_id: str, sha256: str) -> bytes:
        return self._path(tenant_id, sha256).read_bytes()
