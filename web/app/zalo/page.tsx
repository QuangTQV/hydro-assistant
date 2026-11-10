"use client";

import { useState } from "react";

import { ApiError, useApi } from "@/lib/api";

type LinkCode = { code: string; expires_in_minutes: number };

export default function Zalo() {
  const { post } = useApi();
  const [code, setCode] = useState<LinkCode | null>(null);
  const [error, setError] = useState("");

  async function create() {
    setError("");
    try {
      setCode(await post<LinkCode>("/api/zalo/link-code"));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không tạo được mã.");
    }
  }

  return (
    <>
      <h1>Liên kết Zalo</h1>
      <div className="card">
        <p>
          Liên kết tài khoản Zalo để hỏi trợ lý hành chính và nhận phản hồi phiếu ngay trên Zalo
          Official Account của Công ty.
        </p>
        <ol>
          <li>Bấm “Tạo mã liên kết”.</li>
          <li>Mở Zalo, nhắn tin cho Official Account của Công ty.</li>
          <li>
            Gửi nội dung: <strong>LIENKET {code ? code.code : "<mã>"}</strong>
          </li>
        </ol>
        <button onClick={() => void create()}>Tạo mã liên kết</button>
        {code && (
          <p>
            Mã của bạn: <strong style={{ fontSize: 24, letterSpacing: 4 }}>{code.code}</strong>{" "}
            <span className="muted">(dùng một lần, hết hạn sau {code.expires_in_minutes} phút)</span>
          </p>
        )}
        {error && <p className="error">{error}</p>}
      </div>
    </>
  );
}
