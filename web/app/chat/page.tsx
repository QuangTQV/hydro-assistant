"use client";

import { useState } from "react";
import type { FormEvent } from "react";

import { AnswerView } from "@/components/AnswerView";
import { PageViewer } from "@/components/PageViewer";
import { ApiError, useApi } from "@/lib/api";
import type { Answer, Citation } from "@/lib/types";

type Turn = { question: string; answer: Answer };

export default function Chat() {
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
      const answer = await post<Answer>("/api/knowledge/ask", { question: text });
      setTurns((previous) => [{ question: text, answer }, ...previous]);
      setQuestion("");
      setCitation(answer.points[0]?.citations[0] ?? null);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không gửi được câu hỏi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Tra cứu tài liệu kỹ thuật</h1>
      <form className="card row" onSubmit={ask}>
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ví dụ: Nhiệt độ bạc hướng tổ máy 1 vượt ngưỡng cảnh báo thì xử lý thế nào?"
          maxLength={2000}
        />
        <button type="submit" disabled={busy}>
          {busy ? "Đang tìm…" : "Hỏi"}
        </button>
      </form>
      {error && <p className="error">{error}</p>}
      <div className="split">
        <div>
          {turns.map((turn, index) => (
            <div className="card" key={index}>
              <h2>{turn.question}</h2>
              <AnswerView answer={turn.answer} onCitation={setCitation} />
            </div>
          ))}
          {turns.length === 0 && (
            <p className="muted">
              Câu trả lời luôn kèm tên tài liệu, số trang và đoạn gốc. Khi tài liệu không có căn
              cứ, trợ lý trả lời “không có thông tin”.
            </p>
          )}
        </div>
        <div className="card">
          <PageViewer citation={citation} />
        </div>
      </div>
    </>
  );
}
