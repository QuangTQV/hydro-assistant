"""Messaging channel contracts (Zalo Official Account)."""

from pydantic import BaseModel, ConfigDict, Field

from hydro.models.hr import TicketSuggestion


class ChannelLink(BaseModel):
    model_config = ConfigDict(frozen=True)

    external_id: str
    user_id: str
    roles: tuple[str, ...]
    employee_id: str | None
    pending_suggestion: TicketSuggestion | None = None


class ZaloUser(BaseModel):
    id: str


class ZaloMessage(BaseModel):
    text: str = ""
    msg_id: str = ""


class ZaloEvent(BaseModel):
    """The fields of a Zalo OA webhook event this service uses; others are ignored."""

    app_id: str = ""
    event_name: str
    timestamp: str = ""
    sender: ZaloUser = Field(default_factory=lambda: ZaloUser(id=""))
    message: ZaloMessage = Field(default_factory=ZaloMessage)


class LinkCode(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    expires_in_minutes: int
