"""Zalo OA conversation workflow: link accounts, answer HR and policy questions, create tickets.
Runs in the worker so the webhook can acknowledge Zalo immediately."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from qdrant_client import QdrantClient

from hydro.adapters.attendance import SqlAttendance
from hydro.adapters.audit_log import record_event
from hydro.adapters.channel_store import (
    find_link,
    set_pending_suggestion,
    store_link_code,
    use_link_code,
)
from hydro.adapters.counters import CounterStore, RedisCounters
from hydro.adapters.database import Database
from hydro.adapters.delivery import ZaloSender
from hydro.adapters.embeddings import Embedder
from hydro.adapters.hr_catalog import load_hr_catalog
from hydro.adapters.llm import (
    GatewayAnswerWriter,
    GatewayIntentClassifier,
    GatewayQueryExpander,
    GatewayReranker,
    StructuredChat,
)
from hydro.adapters.ticket_store import create_ticket
from hydro.adapters.usage import metered, usage_details
from hydro.adapters.vector_index import ChunkIndex, HybridRetriever
from hydro.config import Settings
from hydro.models.audit import AuditEvent, AuditValue
from hydro.models.auth import User
from hydro.models.channels import LinkCode
from hydro.models.hr import HrAnswer
from hydro.models.knowledge import Answer
from hydro.services.channels import (
    BAD_CODE_MESSAGE,
    LINKED_MESSAGE,
    NO_SUGGESTION_MESSAGE,
    UNLINKED_MESSAGE,
    Command,
    code_hash,
    new_link_code,
    parse_command,
    reply_text,
)
from hydro.services.hr import answer_hr_question, category, new_ticket, ticket_code
from hydro.services.knowledge import answer_question
from hydro.workers.controls import account_tokens, check_rate_limit

logger = logging.getLogger(__name__)

type Assistant = Callable[[str, User], HrAnswer]


def _event(tenant_id: str, actor: str, action: str, **details: AuditValue) -> AuditEvent:
    return AuditEvent(
        tenant_id=tenant_id,
        actor_id=actor,
        action=action,
        resource="channel:zalo",
        at=datetime.now(UTC),
        details={"channel": "zalo", **details},
    )


def issue_link_code(settings: Settings, db: Database, user: User) -> LinkCode:
    code = new_link_code()
    expires = datetime.now(UTC) + timedelta(minutes=settings.zalo_link_code_minutes)
    with db.tenant(user.tenant_id) as connection:
        store_link_code(
            connection,
            user.tenant_id,
            code_hash(user.tenant_id, code),
            user.id,
            sorted(user.roles),
            user.employee_id,
            expires,
        )
        record_event(connection, _event(user.tenant_id, user.id, "channel.link_code_issued"))
    return LinkCode(code=code, expires_in_minutes=settings.zalo_link_code_minutes)


def handle_message(
    db: Database,
    tenant_id: str,
    external_id: str,
    text: str,
    assistant: Assistant,
    reply: Callable[[str], None],
    settings: Settings,
    counters: CounterStore | None = None,
) -> None:
    command, argument = parse_command(text)
    now = datetime.now(UTC)
    if command is Command.LINK:
        with db.tenant(tenant_id) as connection:
            link = use_link_code(
                connection, tenant_id, code_hash(tenant_id, argument), external_id, now
            )
            if link is not None:
                record_event(connection, _event(tenant_id, link.user_id, "channel.linked"))
        reply(LINKED_MESSAGE if link else BAD_CODE_MESSAGE)
        return
    with db.tenant(tenant_id) as connection:
        link = find_link(connection, external_id)
    if link is None:
        reply(UNLINKED_MESSAGE)
        return
    user = User(
        id=link.user_id,
        tenant_id=tenant_id,
        name=link.user_id,
        roles=frozenset(link.roles),
        employee_id=link.employee_id,
    )
    if command is Command.CREATE_TICKET:
        if link.pending_suggestion is None:
            reply(NO_SUGGESTION_MESSAGE)
            return
        catalog = load_hr_catalog(settings.hr_catalog_path)
        chosen = category(catalog, link.pending_suggestion.category)
        ticket = new_ticket(
            ticket_code(now), user, chosen, link.pending_suggestion.title, "Tạo từ Zalo", now
        )
        with db.tenant(tenant_id) as connection:
            create_ticket(connection, tenant_id, ticket)
            set_pending_suggestion(connection, external_id, None)
            record_event(
                connection,
                _event(tenant_id, user.id, "ticket.created", department=ticket.department),
            )
        reply(f"Đã tạo phiếu {ticket.id}, hạn xử lý {ticket.due_at:%d/%m/%Y}.")
        return
    if counters is not None:
        decision = check_rate_limit(settings, counters, tenant_id, user.id)
        if not decision.allowed:
            reply(decision.message)
            return
    with metered() as calls:
        answer = assistant(argument, user)
    with db.tenant(tenant_id) as connection:
        set_pending_suggestion(connection, external_id, answer.suggestion)
        record_event(
            connection,
            _event(
                tenant_id,
                user.id,
                "hr.ask",
                kind=answer.kind,
                resolved=answer.resolved,
                attendance_read=answer.kind == "personal",
                **usage_details(calls),
            ),
        )
    if counters is not None:
        account_tokens(settings, counters, db, tenant_id, calls)
    reply(reply_text(answer))


def build_assistant(settings: Settings) -> Assistant:
    """The same HR assistant as the web API, assembled for the worker process."""
    chat = StructuredChat(settings)
    client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
    )
    retriever = HybridRetriever(
        Embedder(settings),
        ChunkIndex(client, settings.qdrant_collection, settings.embedding_dimension),
        settings,
        GatewayReranker(chat) if settings.rerank else None,
    )
    writer = GatewayAnswerWriter(chat)
    expander = GatewayQueryExpander(chat) if settings.query_expansion else None
    classifier = GatewayIntentClassifier(chat)
    attendance = SqlAttendance(settings) if settings.attendance_database_url else None
    catalog = load_hr_catalog(settings.hr_catalog_path)

    def policy(question: str, user: User) -> Answer:
        return answer_question(
            question,
            user,
            settings.role_groups,
            retriever,
            writer,
            settings.retrieval_limit,
            expander,
            settings.mask_answer_output,
        )

    def assistant(question: str, user: User) -> HrAnswer:
        return answer_hr_question(
            question, user, catalog, classifier, attendance, policy, datetime.now(UTC).date()
        )

    return assistant


def run_zalo_message(
    settings: Settings, db: Database, tenant_id: str, external_id: str, text: str
) -> None:
    sender = ZaloSender(settings)

    def reply(message: str) -> None:
        for delivery in sender.send_to([external_id], message):
            if not delivery.ok:
                logger.warning("zalo reply failed", extra={"error": delivery.error})

    handle_message(
        db,
        tenant_id,
        external_id,
        text,
        build_assistant(settings),
        reply,
        settings,
        RedisCounters(settings.redis_url),
    )
