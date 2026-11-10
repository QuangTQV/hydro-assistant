"""Answer drafting through an OpenAI-compatible LLM gateway with a strict JSON schema."""

import logging
from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ValidationError

from hydro.adapters.provider import chat_access
from hydro.adapters.usage import record_usage
from hydro.config import Settings
from hydro.models.documents import Chunk
from hydro.models.hr import HrCatalog, HrIntent
from hydro.models.knowledge import AnswerDraft, ModelUsage, RerankResult, SearchPlan
from hydro.services.hr import INTENT_INSTRUCTIONS, intent_prompt
from hydro.services.knowledge import (
    ANSWER_INSTRUCTIONS,
    EXPANSION_INSTRUCTIONS,
    RERANK_INSTRUCTIONS,
    context_message,
    rerank_message,
)

logger = logging.getLogger(__name__)


class LlmError(RuntimeError):
    """The language model call failed or returned output outside the contract."""


class _Message(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class _Completion(BaseModel):
    choices: list[_Choice]
    usage: _Usage | None = None


class StructuredChat:
    """One system + user turn whose output must match a Pydantic schema (strict JSON schema)."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        access, self.model = chat_access(settings)
        self._reasoning = settings.llm_reasoning_effort
        self._max_tokens = settings.llm_max_output_tokens
        self._client = client or access.client(timeout=settings.llm_timeout_seconds)

    def complete[T: BaseModel](self, task: str, system: str, user: str, schema: type[T]) -> T:
        body: dict[str, object] = {
            "model": self.model,
            "max_completion_tokens": self._max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            },
        }
        if self._reasoning is not None:
            body["reasoning_effort"] = self._reasoning
        try:
            response = self._client.post("chat/completions", json=body)
            response.raise_for_status()
            completion = _Completion.model_validate_json(response.content)
        except (httpx.HTTPError, ValidationError) as exc:
            raise LlmError(f"Model request failed for task {task}") from exc
        if not completion.choices:
            raise LlmError(f"Model returned no choices for task {task}")
        choice = completion.choices[0]
        if choice.finish_reason not in (None, "stop"):
            raise LlmError(f"Model stopped early for task {task}: {choice.finish_reason}")
        if completion.usage:
            record_usage(
                ModelUsage(
                    task=task,
                    model=self.model,
                    prompt_tokens=completion.usage.prompt_tokens,
                    completion_tokens=completion.usage.completion_tokens,
                )
            )
            logger.info(
                "model usage",
                extra={
                    "task": task,
                    "model": self.model,
                    "prompt_tokens": completion.usage.prompt_tokens,
                    "completion_tokens": completion.usage.completion_tokens,
                },
            )
        try:
            return schema.model_validate_json(choice.message.content or "")
        except ValidationError as exc:
            raise LlmError(f"Model output does not match the schema for task {task}") from exc


class GatewayAnswerWriter:
    def __init__(self, chat: StructuredChat) -> None:
        self._chat = chat

    def draft(self, question: str, context: Sequence[Chunk]) -> AnswerDraft:
        return self._chat.complete(
            "knowledge.answer",
            ANSWER_INSTRUCTIONS,
            context_message(question, context),
            AnswerDraft,
        )


class GatewayQueryExpander:
    def __init__(self, chat: StructuredChat) -> None:
        self._chat = chat

    def expand(self, question: str) -> SearchPlan:
        return self._chat.complete(
            "knowledge.expand", EXPANSION_INSTRUCTIONS, f"Câu hỏi: {question}", SearchPlan
        )


class GatewayIntentClassifier:
    def __init__(self, chat: StructuredChat) -> None:
        self._chat = chat

    def classify(self, question: str, catalog: HrCatalog) -> HrIntent:
        return self._chat.complete(
            "hr.intent", INTENT_INSTRUCTIONS, intent_prompt(question, catalog), HrIntent
        )


class GatewayReranker:
    def __init__(self, chat: StructuredChat) -> None:
        self._chat = chat

    def rerank(self, question: str, candidates: Sequence[Chunk]) -> list[str]:
        result = self._chat.complete(
            "knowledge.rerank",
            RERANK_INSTRUCTIONS,
            rerank_message(question, candidates),
            RerankResult,
        )
        return result.chunk_ids
