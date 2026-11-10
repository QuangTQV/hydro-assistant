"""HR assistant and request ticket routes (Giải pháp 03)."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from hydro.adapters.attendance import AttendanceUnavailable
from hydro.adapters.audit_log import record_event
from hydro.adapters.embeddings import EmbeddingError
from hydro.adapters.llm import LlmError
from hydro.adapters.ticket_store import (
    create_ticket,
    get_ticket,
    ticket_events,
    tickets_for,
    update_status,
)
from hydro.adapters.usage import metered, usage_details
from hydro.api.deps import (
    CountersDep,
    CurrentUser,
    DatabaseDep,
    SettingsDep,
    audit_read,
    enforce_rate_limit,
    get_attendance,
    get_classifier,
    get_expander,
    get_hr_catalog,
    get_retriever,
    get_writer,
)
from hydro.models.audit import AuditEvent, AuditValue
from hydro.models.auth import User
from hydro.models.hr import HrAnswer, HrCatalog, Ticket, TicketEvent, TicketStatus
from hydro.models.knowledge import Answer
from hydro.services.hr import (
    AttendanceSource,
    IntentClassifier,
    TicketError,
    answer_hr_question,
    can_view,
    category,
    check_transition,
    handler_departments,
    new_ticket,
    ticket_code,
)
from hydro.services.knowledge import AnswerWriter, QueryExpander, Retriever, answer_question
from hydro.workers.controls import account_tokens

logger = logging.getLogger(__name__)
router = APIRouter(tags=["hr"])
CatalogDep = Annotated[HrCatalog, Depends(get_hr_catalog)]


class HrQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class NewTicket(BaseModel):
    category: str
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=4000)


class StatusChange(BaseModel):
    status: TicketStatus
    note: str = Field(default="", max_length=2000)


class TicketDetail(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticket: Ticket
    events: tuple[TicketEvent, ...]


def _audit(user: User, action: str, resource: str, **details: AuditValue) -> AuditEvent:
    return AuditEvent(
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action=action,
        resource=resource,
        at=datetime.now(UTC),
        details=dict(details),
    )


@router.post("/api/hr/ask")
def ask_hr(
    request: HrQuestion,
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    catalog: CatalogDep,
    classifier: Annotated[IntentClassifier, Depends(get_classifier)],
    attendance: Annotated[AttendanceSource | None, Depends(get_attendance)],
    retriever: Annotated[Retriever, Depends(get_retriever)],
    writer: Annotated[AnswerWriter, Depends(get_writer)],
    expander: Annotated[QueryExpander | None, Depends(get_expander)],
    counters: CountersDep,
) -> HrAnswer:
    enforce_rate_limit(settings, counters, user)

    def policy(question: str, asker: User) -> Answer:
        return answer_question(
            question,
            asker,
            settings.role_groups,
            retriever,
            writer,
            settings.retrieval_limit,
            expander,
            settings.mask_answer_output,
        )

    try:
        with metered() as calls:
            answer = answer_hr_question(
                request.question,
                user,
                catalog,
                classifier,
                attendance,
                policy,
                datetime.now(UTC).date(),
            )
    except (EmbeddingError, LlmError, AttendanceUnavailable) as exc:
        logger.exception("hr answer failed", extra={"user_id": user.id})
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Trợ lý tạm thời không phản hồi"
        ) from exc
    answer_id = uuid.uuid4().hex
    knowledge = (
        answer.knowledge.model_copy(update={"answer_id": answer_id}) if answer.knowledge else None
    )
    answer = answer.model_copy(update={"answer_id": answer_id, "knowledge": knowledge})
    with db.tenant(user.tenant_id) as connection:
        record_event(
            connection,
            _audit(
                user,
                "hr.ask",
                "hr",
                answer_id=answer_id,
                kind=answer.kind,
                resolved=answer.resolved,
                channel="web",
                attendance_read=answer.kind == "personal",
                **usage_details(calls),
            ),
        )
    account_tokens(settings, counters, db, user.tenant_id, calls)
    return answer


@router.post("/api/tickets", status_code=status.HTTP_201_CREATED)
def create_ticket_route(
    request: NewTicket, user: CurrentUser, db: DatabaseDep, catalog: CatalogDep
) -> Ticket:
    try:
        chosen = category(catalog, request.category)
    except TicketError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    now = datetime.now(UTC)
    ticket = new_ticket(ticket_code(now), user, chosen, request.title, request.description, now)
    with db.tenant(user.tenant_id) as connection:
        create_ticket(connection, user.tenant_id, ticket)
        record_event(
            connection,
            _audit(user, "ticket.created", f"ticket:{ticket.id}", department=ticket.department),
        )
    return ticket


@router.get("/api/tickets")
def my_tickets(user: CurrentUser, db: DatabaseDep, catalog: CatalogDep) -> list[Ticket]:
    with db.tenant(user.tenant_id) as connection:
        found = tickets_for(connection, user.id, sorted(handler_departments(catalog, user)))
    audit_read(db, user, "ticket.list_viewed", "tickets", count=len(found))
    return found


@router.get("/api/tickets/{ticket_id}")
def ticket_detail(
    ticket_id: str, user: CurrentUser, db: DatabaseDep, catalog: CatalogDep
) -> TicketDetail:
    with db.tenant(user.tenant_id) as connection:
        ticket = get_ticket(connection, ticket_id)
        if ticket is None or not can_view(ticket, user, catalog):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phiếu")
        events = ticket_events(connection, ticket_id)
    audit_read(db, user, "ticket.viewed", f"ticket:{ticket_id}")
    return TicketDetail(ticket=ticket, events=tuple(events))


@router.post("/api/tickets/{ticket_id}/status")
def change_status(
    ticket_id: str,
    request: StatusChange,
    user: CurrentUser,
    db: DatabaseDep,
    catalog: CatalogDep,
) -> Ticket:
    with db.tenant(user.tenant_id) as connection:
        ticket = get_ticket(connection, ticket_id)
        if ticket is None or not can_view(ticket, user, catalog):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phiếu")
        try:
            check_transition(ticket, request.status, user, catalog)
        except TicketError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        update_status(
            connection,
            user.tenant_id,
            ticket_id,
            request.status,
            user.id,
            request.note,
            datetime.now(UTC),
        )
        record_event(
            connection, _audit(user, "ticket.status", f"ticket:{ticket_id}", status=request.status)
        )
        updated = get_ticket(connection, ticket_id)
    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phiếu")
    return updated
