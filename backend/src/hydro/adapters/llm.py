"""Answer drafting through an OpenAI-compatible LLM gateway with a strict JSON schema."""

import logging
from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ValidationError

from hydro.config import Settings
from hydro.models.documents import Chunk
from hydro.models.knowledge import AnswerDraft
from hydro.services.knowledge import ANSWER_INSTRUCTIONS, context_message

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


def _strict_schema() -> dict[str, object]:
    return {"name": "answer_draft", "strict": True, "schema": AnswerDraft.model_json_schema()}


class GatewayAnswerWriter:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._model = settings.llm_answer_model
        self._client = client or httpx.Client(
            base_url=settings.llm_base_url,
            headers={"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"},
            timeout=settings.llm_timeout_seconds,
        )

    def draft(self, question: str, context: Sequence[Chunk]) -> AnswerDraft:
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": ANSWER_INSTRUCTIONS},
                {"role": "user", "content": context_message(question, context)},
            ],
            "response_format": {"type": "json_schema", "json_schema": _strict_schema()},
        }
        try:
            response = self._client.post("/chat/completions", json=body)
            response.raise_for_status()
            completion = _Completion.model_validate_json(response.content)
        except (httpx.HTTPError, ValidationError) as exc:
            raise LlmError("Answer model request failed") from exc
        if not completion.choices:
            raise LlmError("Answer model returned no choices")
        choice = completion.choices[0]
        if choice.finish_reason not in (None, "stop"):
            raise LlmError(f"Answer model stopped early: {choice.finish_reason}")
        if completion.usage:
            logger.info(
                "answer model usage",
                extra={
                    "model": self._model,
                    "prompt_tokens": completion.usage.prompt_tokens,
                    "completion_tokens": completion.usage.completion_tokens,
                },
            )
        try:
            return AnswerDraft.model_validate_json(choice.message.content or "")
        except ValidationError as exc:
            raise LlmError("Answer model output does not match the answer schema") from exc
