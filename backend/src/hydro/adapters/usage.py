"""Per-request record of model and embedding calls, written into the audit event of the request."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from hydro.models.knowledge import ModelUsage

_current: ContextVar[list[ModelUsage] | None] = ContextVar("model_usage", default=None)


@contextmanager
def metered() -> Iterator[list[ModelUsage]]:
    calls: list[ModelUsage] = []
    token = _current.set(calls)
    try:
        yield calls
    finally:
        _current.reset(token)


def record_usage(usage: ModelUsage) -> None:
    calls = _current.get()
    if calls is not None:
        calls.append(usage)


def usage_details(calls: list[ModelUsage]) -> dict[str, int]:
    return {
        "model_calls": len(calls),
        "prompt_tokens": sum(call.prompt_tokens for call in calls),
        "completion_tokens": sum(call.completion_tokens for call in calls),
    }
