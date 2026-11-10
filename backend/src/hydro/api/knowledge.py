"""Knowledge assistant routes (Giải pháp 01)."""

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from hydro.adapters.audit_log import record_event
from hydro.adapters.embeddings import EmbeddingError
from hydro.adapters.llm import LlmError
from hydro.adapters.usage import metered, usage_details
from hydro.api.deps import (
    CountersDep,
    CurrentUser,
    DatabaseDep,
    SettingsDep,
    enforce_rate_limit,
    get_expander,
    get_retriever,
    get_writer,
)
from hydro.models.audit import AuditEvent
from hydro.models.knowledge import Answer
from hydro.services.knowledge import AnswerWriter, QueryExpander, Retriever, answer_question
from hydro.workers.controls import account_tokens

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


@router.post("/ask")
def ask(
    request: AskRequest,
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    retriever: Annotated[Retriever, Depends(get_retriever)],
    writer: Annotated[AnswerWriter, Depends(get_writer)],
    expander: Annotated[QueryExpander | None, Depends(get_expander)],
    counters: CountersDep,
) -> Answer:
    if len(request.question) > settings.question_max_chars:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Câu hỏi quá dài")
    enforce_rate_limit(settings, counters, user)
    started = time.perf_counter()
    try:
        with metered() as calls:
            answer = answer_question(
                request.question,
                user,
                settings.role_groups,
                retriever,
                writer,
                settings.retrieval_limit,
                expander,
                settings.mask_answer_output,
            )
    except (EmbeddingError, LlmError) as exc:
        logger.exception("knowledge answer failed", extra={"user_id": user.id})
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Dịch vụ AI tạm thời không phản hồi"
        ) from exc
    answer = answer.model_copy(update={"answer_id": uuid.uuid4().hex})
    cited = sorted({c.document_id for p in answer.points for c in p.citations})
    event = AuditEvent(
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="knowledge.ask",
        resource="knowledge",
        at=datetime.now(UTC),
        details={
            "answer_id": answer.answer_id,
            "status": answer.status,
            "points": len(answer.points),
            "cited_documents": ",".join(cited),
            "latency_ms": round((time.perf_counter() - started) * 1000),
            **usage_details(calls),
        },
    )
    try:
        with db.tenant(user.tenant_id) as connection:
            record_event(connection, event)
    except SQLAlchemyError as exc:
        # Every query must be audited (YC 3.2.5): no answer without its audit record.
        logger.exception("audit write failed", extra={"user_id": user.id})
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Không ghi được nhật ký, vui lòng thử lại"
        ) from exc
    account_tokens(settings, counters, db, user.tenant_id, calls)
    return answer
