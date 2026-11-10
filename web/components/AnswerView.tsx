"use client";

import { useState } from "react";

import { useApi } from "@/lib/api";
import type { Answer, Citation } from "@/lib/types";

type Props = { answer: Answer; onCitation: (citation: Citation) => void };

export function AnswerView({ answer, onCitation }: Props) {
  const { post } = useApi();
  const [feedback, setFeedback] = useState<"" | "sent" | "error">("");

  async function send(correct: boolean) {
    try {
      await post("/api/feedback", { answer_id: answer.answer_id, correct });
      setFeedback("sent");
    } catch {
      setFeedback("error");
    }
  }

  return (
    <div>
      {answer.status === "no_information" ? (
        <p>{answer.message}</p>
      ) : (
        <>
          <ul className="points">
            {answer.points.map((point, index) => (
              <li key={index}>
                <div>{point.text}</div>
                {point.citations.map((citation, i) => (
                  <div key={i}>
                    <button
                      type="button"
                      className="citation"
                      onClick={() => onCitation(citation)}
                      title="Xem trang gốc"
                    >
                      {citation.document_title} – trang {citation.page}
                    </button>
                    <div className="quote">“{citation.quote}”</div>
                  </div>
                ))}
              </li>
            ))}
          </ul>
          <p className="muted">{answer.message}</p>
        </>
      )}
      {answer.answer_id && (
        <div className="row">
          <span className="muted">Câu trả lời này có đúng không?</span>
          <button className="secondary" disabled={feedback === "sent"} onClick={() => void send(true)}>
            Đúng
          </button>
          <button className="secondary" disabled={feedback === "sent"} onClick={() => void send(false)}>
            Sai
          </button>
          {feedback === "sent" && <span className="ok">Đã ghi nhận, cảm ơn bạn.</span>}
          {feedback === "error" && <span className="error">Không gửi được.</span>}
        </div>
      )}
    </div>
  );
}
