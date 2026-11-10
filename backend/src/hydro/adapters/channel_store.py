"""Channel links, link codes and message de-duplication in PostgreSQL."""

from datetime import datetime

from sqlalchemy import Connection, text

from hydro.models.channels import ChannelLink
from hydro.models.hr import TicketSuggestion


def store_link_code(
    connection: Connection,
    tenant_id: str,
    hashed: str,
    user_id: str,
    roles: list[str],
    employee_id: str | None,
    expires_at: datetime,
) -> None:
    connection.execute(
        text(
            "INSERT INTO channel_link_codes (tenant_id, code_hash, user_id, roles, employee_id, "
            "expires_at) VALUES (:t, :h, :u, :r, :e, :x) ON CONFLICT (tenant_id, code_hash) DO "
            "UPDATE SET user_id = EXCLUDED.user_id, roles = EXCLUDED.roles, employee_id = "
            "EXCLUDED.employee_id, expires_at = EXCLUDED.expires_at, used_at = NULL"
        ),
        {"t": tenant_id, "h": hashed, "u": user_id, "r": roles, "e": employee_id, "x": expires_at},
    )


def use_link_code(
    connection: Connection, tenant_id: str, hashed: str, external_id: str, now: datetime
) -> ChannelLink | None:
    """Consume a valid code once and link the external account to its user."""
    row = (
        connection.execute(
            text(
                "UPDATE channel_link_codes SET used_at = :now WHERE code_hash = :h AND used_at IS "
                "NULL AND expires_at > :now RETURNING user_id, roles, employee_id"
            ),
            {"h": hashed, "now": now},
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    connection.execute(
        text(
            "INSERT INTO channel_links (tenant_id, channel, external_id, user_id, roles, "
            "employee_id) VALUES (:t, 'zalo', :x, :u, :r, :e) ON CONFLICT (tenant_id, channel, "
            "external_id) DO UPDATE SET user_id = EXCLUDED.user_id, roles = EXCLUDED.roles, "
            "employee_id = EXCLUDED.employee_id, pending_suggestion = NULL, linked_at = now()"
        ),
        {
            "t": tenant_id,
            "x": external_id,
            "u": row["user_id"],
            "r": row["roles"],
            "e": row["employee_id"],
        },
    )
    return ChannelLink(
        external_id=external_id,
        user_id=row["user_id"],
        roles=tuple(row["roles"]),
        employee_id=row["employee_id"],
    )


def find_link(connection: Connection, external_id: str) -> ChannelLink | None:
    row = (
        connection.execute(
            text(
                "SELECT external_id, user_id, roles, employee_id, pending_suggestion FROM "
                "channel_links WHERE channel = 'zalo' AND external_id = :x"
            ),
            {"x": external_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    return ChannelLink.model_validate({**row, "roles": tuple(row["roles"])})


def set_pending_suggestion(
    connection: Connection, external_id: str, suggestion: TicketSuggestion | None
) -> None:
    connection.execute(
        text(
            "UPDATE channel_links SET pending_suggestion = CAST(:s AS jsonb) "
            "WHERE channel = 'zalo' AND external_id = :x"
        ),
        {"s": suggestion.model_dump_json() if suggestion else None, "x": external_id},
    )


def first_delivery(connection: Connection, tenant_id: str, message_id: str) -> bool:
    """True the first time a message id is seen; webhook retries are then ignored."""
    inserted = connection.execute(
        text(
            "INSERT INTO channel_messages (tenant_id, channel, message_id) VALUES (:t, 'zalo', :m)"
            " ON CONFLICT DO NOTHING RETURNING message_id"
        ),
        {"t": tenant_id, "m": message_id},
    ).first()
    return inserted is not None
