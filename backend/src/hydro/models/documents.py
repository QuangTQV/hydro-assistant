"""Document, page, section and chunk contracts of the knowledge base."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Classification(StrEnum):
    """Loading decision made by the plant owner before ingestion (YC 7.2)."""

    ALLOWED = "allowed"
    REDACT_FIRST = "redact_first"
    FORBIDDEN = "forbidden"


class DocumentMeta(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9._-]+$")
    tenant_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    group: str = Field(min_length=1)
    classification: Classification
    version: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved: bool


class PageText(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int = Field(ge=1, description="Physical page number, 1-based")
    text: str
    source: Literal["text", "ocr"] = "text"


class Bookmark(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=1)
    level: int = Field(ge=0)
    page: int = Field(ge=1)


class Section(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    level: int = Field(ge=0)
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    path: tuple[str, ...]


class Chunk(BaseModel):
    """One searchable piece of exactly one page, so every citation names a real page."""

    model_config = ConfigDict(frozen=True)

    id: str
    tenant_id: str
    document_id: str
    document_title: str
    version: int = Field(ge=1)
    group: str
    page: int = Field(ge=1)
    part: int = Field(ge=0)
    section_path: tuple[str, ...]
    text: str = Field(min_length=1)

    @property
    def heading(self) -> str:
        return " › ".join((self.document_title, *self.section_path))

    @property
    def indexed_text(self) -> str:
        """Text used for embedding and keyword search: the heading tells similar devices apart."""
        return f"{self.heading}\n{self.text}"


type DocumentStatus = Literal["pending", "indexing", "indexed", "failed", "withdrawn"]
type VersionStatus = Literal[
    "pending", "approved", "indexing", "indexed", "failed", "rejected", "withdrawn"
]


class DocumentRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    tenant_id: str
    id: str
    title: str
    group: str
    classification: Classification
    status: DocumentStatus
    current_version: int
    created_by: str


class VersionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    tenant_id: str
    document_id: str
    version: int
    sha256: str
    filename: str
    size_bytes: int
    status: VersionStatus
    uploaded_by: str
    approved_by: str | None
    error: str | None
    original_sha256: str | None = None
    original_filename: str | None = None
