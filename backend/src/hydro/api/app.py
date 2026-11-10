"""HTTP API. Routes only: business rules live in services, IO in adapters."""

import logging
import time
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from hydro.adapters.embeddings import Embedder, EmbeddingError
from hydro.adapters.llm import GatewayAnswerWriter, LlmError
from hydro.adapters.vector_index import ChunkIndex, HybridRetriever
from hydro.api.auth import current_user
from hydro.config import Settings, get_settings
from hydro.models.auth import User
from hydro.models.knowledge import Answer
from hydro.services.knowledge import AnswerWriter, Retriever, answer_question

logger = logging.getLogger(__name__)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


@lru_cache
def get_retriever() -> Retriever:
    settings = get_settings()
    client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
    )
    embedder = Embedder(settings)
    index = ChunkIndex(client, settings.qdrant_collection, embedder.dimension)
    return HybridRetriever(embedder, index, settings.retrieval_prefetch)


@lru_cache
def get_writer() -> AnswerWriter:
    return GatewayAnswerWriter(get_settings())


def create_app() -> FastAPI:
    app = FastAPI(title="Hydro Assistant", version="0.1.0")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/knowledge/ask")
    def ask(
        request: AskRequest,
        user: Annotated[User, Depends(current_user)],
        settings: Annotated[Settings, Depends(get_settings)],
        retriever: Annotated[Retriever, Depends(get_retriever)],
        writer: Annotated[AnswerWriter, Depends(get_writer)],
    ) -> Answer:
        if len(request.question) > settings.question_max_chars:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Câu hỏi quá dài")
        started = time.perf_counter()
        try:
            answer = answer_question(
                request.question,
                user,
                settings.role_groups,
                retriever,
                writer,
                settings.retrieval_limit,
            )
        except (EmbeddingError, LlmError) as exc:
            logger.exception("knowledge answer failed", extra={"user_id": user.id})
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "Dịch vụ AI tạm thời không phản hồi"
            ) from exc
        # The question text is not logged: it can hold personal data.
        logger.info(
            "knowledge answer",
            extra={
                "user_id": user.id,
                "status": answer.status,
                "points": len(answer.points),
                "seconds": round(time.perf_counter() - started, 3),
            },
        )
        return answer

    return app


app = create_app()
