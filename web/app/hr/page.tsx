"use client";

import Link from "next/link";
import { useState } from "react";
import type { FormEvent } from "react";

import { AnswerView } from "@/components/AnswerView";
import { PageViewer } from "@/components/PageViewer";
import { ApiError, useApi } from "@/lib/api";
import type { Citation, HrAnswer, Ticket } from "@/lib/types";

type Turn = { question: string; answer: HrAnswer; ticket?: Ticket };

export default function Hr() {
  const { post } = useApi();
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [citation, setCitation] = useState<Citation | null>(null);

  async function ask(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text) return;
    setBusy(true);
    setError("");
    try {
      const answer = await post<HrAnswer>("/api/hr/ask", { question: text });
      setTurns((previous) => [{ question: text, answer }, ...previous]);
      setQuestion("");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không gửi được câu hỏi.");
    } finally {
      setBusy(false);
    }
  }

  async function createTicket(index: number, title: string) {
    const turn = turns[index];
    if (!turn?.answer.suggestion) return;
    try {
      const ticket = await post<Ticket>("/api/tickets", {
        category: turn.answer.suggestion.category,
        title,
        description: turn.question,
      });
      setTurns((previous) => previous.map((t, i) => (i === index ? { ...t, ticket } : t)));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không tạo được phiếu.");
    }
  }

  return (
    <>
      <h1>Hỏi đáp hành chính – nhân sự</h1>
      <form className="card row" onSubmit={ask}>
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ví dụ: Tôi còn bao nhiêu ngày phép năm nay?"
          maxLength={2000}
        />
        <button type="submit" disabled={busy}>
          {busy ? "Đang trả lời…" : "Hỏi"}
        </button>
      </form>
      {error && <p className="error">{error}</p>}
      <div className="split">
        <div>
          {turns.map((turn, index) => (
            <div className="card" key={index}>
              <h2>{turn.question}</h2>
              {turn.answer.knowledge ? (
                <AnswerView answer={turn.answer.knowledge} onCitation={setCitation} />
              ) : (
                <p>{turn.answer.message}</p>
              )}
              {turn.answer.suggestion && !turn.ticket && (
                <TicketOffer
                  title={turn.answer.suggestion.title}
                  department={turn.answer.suggestion.department_name}
                  onConfirm={(title) => void createTicket(index, title)}
                />
              )}
              {turn.ticket && (
                <p className="ok">
                  Đã tạo phiếu <Link href={`/tickets?id=${turn.ticket.id}`}>{turn.ticket.id}</Link>.
                </p>
              )}
            </div>
          ))}
        </div>
        <div className="card">
          <PageViewer citation={citation} />
        </div>
      </div>
    </>
  );
}

function TicketOffer(props: { title: string; department: string; onConfirm: (title: string) => void }) {
  const [title, setTitle] = useState(props.title);
  return (
    <div className="card">
      <p>Đề xuất tạo phiếu gửi {props.department}:</p>
      <label>
        Tiêu đề phiếu
        <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
      </label>
      <button onClick={() => props.onConfirm(title)} disabled={title.trim().length < 3}>
        Xác nhận tạo phiếu
      </button>
    </div>
  );
}
