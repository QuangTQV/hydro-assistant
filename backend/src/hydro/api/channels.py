"""Zalo OA channel routes: link codes for signed-in users and the signed webhook."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError

from hydro.adapters.channel_store import first_delivery
from hydro.api.deps import CurrentUser, DatabaseDep, SettingsDep, ZaloDispatch, get_zalo_dispatch
from hydro.models.channels import LinkCode, ZaloEvent
from hydro.services.channels import zalo_signature_valid
from hydro.workers.zalo import issue_link_code

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/zalo", tags=["zalo"])
TEXT_EVENT = "user_send_text"


@router.post("/link-code")
def link_code(user: CurrentUser, settings: SettingsDep, db: DatabaseDep) -> LinkCode:
    return issue_link_code(settings, db, user)


@router.post("/webhook")
async def webhook(
    request: Request,
    settings: SettingsDep,
    db: DatabaseDep,
    dispatch: Annotated[ZaloDispatch, Depends(get_zalo_dispatch)],
    signature: Annotated[str, Header(alias="X-ZEvent-Signature")] = "",
) -> dict[str, str]:
    body = await request.body()
    try:
        event = ZaloEvent.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Sự kiện không hợp lệ") from exc
    secret = settings.zalo_oa_secret.get_secret_value()
    if event.app_id != settings.zalo_app_id or not zalo_signature_valid(
        body, event.app_id, event.timestamp, secret, signature
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Chữ ký không hợp lệ")
    if event.event_name != TEXT_EVENT or not event.sender.id or not event.message.text.strip():
        return {"status": "ignored"}
    tenant_id = settings.tenant_id
    message_id = event.message.msg_id or f"{event.sender.id}:{event.timestamp}"
    with db.tenant(tenant_id) as connection:
        if not first_delivery(connection, tenant_id, message_id):
            return {"status": "duplicate"}
    dispatch(tenant_id, event.sender.id, event.message.text)
    return {"status": "accepted"}
