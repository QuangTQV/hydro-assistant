"""Question, retrieval and answer contracts of the knowledge assistant."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from hydro.models.documents import Chunk


class SearchScope(BaseModel):
    """What a user may search. Enforced inside the search query, never filtered afterwards."""

    model_config = ConfigDict(frozen=True)

    tenant_id: str
    groups: frozenset[str]


class RetrievedChunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    chunk: Chunk
    score: float


class SearchPlan(BaseModel):
    """Extra search queries written by the model. Every field is required, so an English query in
    manual terminology is always present (Vietnamese questions on English manuals)."""

    model_config = ConfigDict(extra="forbid")

    vietnamese: str
    english: str
    keywords: str

    @property
    def queries(self) -> list[str]:
        return [self.vietnamese, self.english, self.keywords]


class RerankResult(BaseModel):
    """Candidate chunk ids that help answer the question, most useful first."""

    model_config = ConfigDict(extra="forbid")

    chunk_ids: list[str]


class DraftCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    quote: str


class DraftPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    citations: list[DraftCitation]


class AnswerDraft(BaseModel):
    """Structured model output before citation verification."""

    model_config = ConfigDict(extra="forbid")

    no_information: bool
    points: list[DraftPoint]


class Citation(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_id: str
    document_title: str
    version: int
    page: int
    section_path: tuple[str, ...]
    quote: str


class AnswerPoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    citations: tuple[Citation, ...] = Field(min_length=1)


class Answer(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["answered", "no_information"]
    message: str
    points: tuple[AnswerPoint, ...]
    ai_generated: bool = True
    # Set by the API so users can give feedback on this exact answer (KPI: correct answers).
    answer_id: str = ""


class ModelUsage(BaseModel):
    """One model or embedding call, recorded for the audit trail and cost tracking."""

    model_config = ConfigDict(frozen=True)

    task: str
    model: str
    prompt_tokens: int
    completion_tokens: int
