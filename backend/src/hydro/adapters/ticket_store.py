"""Request tickets and their history in PostgreSQL."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Connection, RowMapping, text

from hydro.models.hr import Ticket, TicketEvent, TicketStatus

_COLUMNS = (
    "id, requester_id, category, department, title, description, status, assignee_id, due_at, "
    "created_at"
)


def _ticket(row: RowMapping) -> Ticket:
    return Ticket.model_validate(dict(row))


def create_ticket(connection: Connection, tenant_id: str, ticket: Ticket) -> None:
    connection.execute(
        text(
            "INSERT INTO tickets (tenant_id, id, requester_id, category, department, title, "
            "description, status, assignee_id, due_at, created_at) VALUES (:tenant, :id, "
            ":requester_id, :category, :department, :title, :description, :status, "
            ":assignee_id, :due_at, :created_at)"
        ),
        {"tenant": tenant_id, **ticket.model_dump()},
    )
    add_ticket_event(connection, tenant_id, ticket.id, ticket.requester_id, "created", "")


def add_ticket_event(
    connection: Connection, tenant_id: str, ticket_id: str, actor_id: str, kind: str, note: str
) -> None:
    connection.execute(
        text(
            "INSERT INTO ticket_events (tenant_id, ticket_id, actor_id, kind, note) "
            "VALUES (:t, :i, :a, :k, :n)"
        ),
        {"t": tenant_id, "i": ticket_id, "a": actor_id, "k": kind, "n": note},
    )


def get_ticket(connection: Connection, ticket_id: str) -> Ticket | None:
    row = (
        connection.execute(
            text(f"SELECT {_COLUMNS} FROM tickets WHERE id = :id"), {"id": ticket_id}
        )
        .mappings()
        .first()
    )
    return _ticket(row) if row else None


def tickets_for(
    connection: Connection, requester_id: str, departments: Sequence[str]
) -> list[Ticket]:
    rows = connection.execute(
        text(
            f"SELECT {_COLUMNS} FROM tickets WHERE requester_id = :r "
            "OR department = ANY(:d) ORDER BY created_at DESC LIMIT 500"
        ),
        {"r": requester_id, "d": list(departments)},
    ).mappings()
    return [_ticket(row) for row in rows]


def ticket_events(connection: Connection, ticket_id: str) -> list[TicketEvent]:
    rows = connection.execute(
        text(
            "SELECT actor_id, kind, note, at FROM ticket_events WHERE ticket_id = :id ORDER BY seq"
        ),
        {"id": ticket_id},
    ).mappings()
    return [TicketEvent.model_validate(dict(row)) for row in rows]


def update_status(
    connection: Connection,
    tenant_id: str,
    ticket_id: str,
    status: TicketStatus,
    actor_id: str,
    note: str,
    now: datetime,
) -> None:
    connection.execute(
        text(
            "UPDATE tickets SET status = :s, updated_at = :now, assignee_id = CASE "
            "WHEN :s = 'in_progress' THEN :actor ELSE assignee_id END WHERE id = :id"
        ),
        {"s": status, "now": now, "actor": actor_id, "id": ticket_id},
    )
    add_ticket_event(connection, tenant_id, ticket_id, actor_id, f"status:{status}", note)
