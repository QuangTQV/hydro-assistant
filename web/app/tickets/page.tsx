"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { ApiError, useApi } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { TICKET_STATUS, dateTime } from "@/lib/format";
import type { Ticket, TicketEvent } from "@/lib/types";

type Detail = { ticket: Ticket; events: TicketEvent[] };

const ACTIONS: Record<string, { to: Ticket["status"]; label: string; requester?: boolean }[]> = {
  open: [
    { to: "in_progress", label: "Nhận xử lý" },
    { to: "resolved", label: "Đã xử lý" },
    { to: "rejected", label: "Từ chối" },
    { to: "cancelled", label: "Hủy phiếu", requester: true },
  ],
  in_progress: [
    { to: "resolved", label: "Đã xử lý" },
    { to: "rejected", label: "Từ chối" },
  ],
};

function Tickets() {
  const { get, post } = useApi();
  const { profile } = useAuth();
  const params = useSearchParams();
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setTickets(await get<Ticket[]>("/api/tickets"));
  }, [get]);

  const open = useCallback(
    async (id: string) => {
      setError("");
      setDetail(await get<Detail>(`/api/tickets/${encodeURIComponent(id)}`));
    },
    [get],
  );

  useEffect(() => {
    void load();
    const id = params.get("id");
    if (id) void open(id);
  }, [load, open, params]);

  async function change(to: Ticket["status"]) {
    if (!detail) return;
    try {
      await post(`/api/tickets/${encodeURIComponent(detail.ticket.id)}/status`, { status: to, note });
      setNote("");
      await open(detail.ticket.id);
      await load();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không cập nhật được phiếu.");
    }
  }

  const now = Date.now();
  return (
    <>
      <h1>Phiếu yêu cầu</h1>
      <div className="split">
        <div className="card">
          <table>
            <thead>
              <tr>
                <th>Mã</th>
                <th>Tiêu đề</th>
                <th>Trạng thái</th>
                <th>Hạn</th>
              </tr>
            </thead>
            <tbody>
              {tickets.map((ticket) => {
                const overdue =
                  ["open", "in_progress"].includes(ticket.status) && Date.parse(ticket.due_at) < now;
                return (
                  <tr key={ticket.id} onClick={() => void open(ticket.id)} style={{ cursor: "pointer" }}>
                    <td>{ticket.id}</td>
                    <td>
                      {ticket.title}
                      {ticket.requester_id !== profile?.id && (
                        <div className="muted">Người gửi: {ticket.requester_id}</div>
                      )}
                    </td>
                    <td>
                      <span className="badge">{TICKET_STATUS[ticket.status]}</span>
                    </td>
                    <td className={overdue ? "bad" : ""}>{dateTime(ticket.due_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {tickets.length === 0 && <p className="muted">Chưa có phiếu nào.</p>}
        </div>
        <div className="card">
          {detail ? (
            <>
              <h2>
                {detail.ticket.id}: {detail.ticket.title}
              </h2>
              <p>
                <span className="badge">{TICKET_STATUS[detail.ticket.status]}</span>{" "}
                <span className="muted">
                  Bộ phận {detail.ticket.department} · hạn {dateTime(detail.ticket.due_at)}
                </span>
              </p>
              {detail.ticket.description && <p>{detail.ticket.description}</p>}
              <h2>Lịch sử</h2>
              <ul>
                {detail.events.map((event, index) => (
                  <li key={index}>
                    {dateTime(event.at)} · {event.actor_id} · {event.kind.replace("status:", "→ ")}
                    {event.note && <div className="muted">{event.note}</div>}
                  </li>
                ))}
              </ul>
              {(ACTIONS[detail.ticket.status] ?? []).length > 0 && (
                <>
                  <label>
                    Ghi chú
                    <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} />
                  </label>
                  <div className="row">
                    {(ACTIONS[detail.ticket.status] ?? [])
                      // Requesters may cancel; other actions are for the handling department.
                      // The API enforces both rules.
                      .filter((a) => (a.requester ?? false) === (detail.ticket.requester_id === profile?.id))
                      .map((action) => (
                        <button
                          key={action.to}
                          className={action.to === "rejected" || action.to === "cancelled" ? "danger" : ""}
                          onClick={() => void change(action.to)}
                        >
                          {action.label}
                        </button>
                      ))}
                  </div>
                </>
              )}
              {error && <p className="error">{error}</p>}
            </>
          ) : (
            <p className="muted">Chọn một phiếu để xem chi tiết.</p>
          )}
        </div>
      </div>
    </>
  );
}

export default function TicketsPage() {
  return (
    <Suspense>
      <Tickets />
    </Suspense>
  );
}
