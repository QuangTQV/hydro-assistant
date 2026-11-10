"use client";

import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import { ApiError, useApi } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { DOCUMENT_STATUS } from "@/lib/format";
import type { DocumentView, VersionRecord } from "@/lib/types";

export default function Documents() {
  const { get, post, upload } = useApi();
  const { profile } = useAuth();
  const [documents, setDocuments] = useState<DocumentView[]>([]);
  const [pending, setPending] = useState<VersionRecord[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setDocuments(await get<DocumentView[]>("/api/documents"));
  }, [get]);

  useEffect(() => {
    void load();
  }, [load]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = event.currentTarget;
    try {
      const version = await upload<VersionRecord>("/api/documents", new FormData(form));
      setPending((previous) => [version, ...previous]);
      setMessage(`Đã tải lên ${version.document_id} phiên bản ${version.version}, chờ phê duyệt.`);
      form.reset();
      await load();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không tải lên được.");
    }
  }

  async function approve(documentId: string, version: number) {
    setError("");
    try {
      const result = await post<VersionRecord>(
        `/api/documents/${encodeURIComponent(documentId)}/versions/${version}/approve`,
      );
      setMessage(`Đã phê duyệt ${documentId} v${version}: ${DOCUMENT_STATUS[result.status] ?? result.status}.`);
      setPending((previous) => previous.filter((v) => !(v.document_id === documentId && v.version === version)));
      await load();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không phê duyệt được.");
    }
  }

  async function withdraw(documentId: string) {
    if (!window.confirm(`Thu hồi ${documentId}? Tài liệu sẽ không còn được trích dẫn.`)) return;
    try {
      await post(`/api/documents/${encodeURIComponent(documentId)}/withdraw`);
      await load();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không thu hồi được.");
    }
  }

  return (
    <>
      <h1>Thư viện tài liệu</h1>
      {message && <p className="ok">{message}</p>}
      {error && <p className="error">{error}</p>}
      {profile?.can_upload_documents && (
        <form className="card" onSubmit={submit}>
          <h2>Tải tài liệu lên (PDF, DOCX, XLSX, ảnh scan)</h2>
          <p className="muted">
            Chỉ tải tài liệu đã được phân loại là được phép nạp. Tài liệu bí mật hoặc hạn chế không
            được đưa lên nền tảng.
          </p>
          <div className="grid">
            <label>
              Mã tài liệu
              <input name="document_id" pattern="[A-Za-z0-9._-]{1,120}" required placeholder="QT-VH-01" />
            </label>
            <label>
              Tên tài liệu
              <input name="title" required maxLength={300} />
            </label>
            <label>
              Nhóm tài liệu
              <input name="group" required list="groups" placeholder="van_hanh" />
              <datalist id="groups">
                <option value="van_hanh" />
                <option value="ky_thuat" />
                <option value="hanh_chinh" />
              </datalist>
            </label>
            <label>
              Phân loại
              <select name="classification" defaultValue="allowed">
                <option value="allowed">Được nạp</option>
                <option value="redact_first">Che dữ liệu cá nhân rồi nạp</option>
              </select>
            </label>
          </div>
          <div className="row">
            <input type="file" name="file" accept=".pdf,.docx,.doc,.xlsx,.xls,.png,.jpg,.jpeg,.tif,.tiff" required />
            <button type="submit">Tải lên</button>
          </div>
        </form>
      )}
      {profile?.can_approve_documents && (
        <ApproveForm onApprove={(id, v) => void approve(id, v)} pending={pending} />
      )}
      <div className="card">
        <table>
          <thead>
            <tr>
              <th>Mã</th>
              <th>Tên tài liệu</th>
              <th>Nhóm</th>
              <th>Trạng thái</th>
              <th>Phiên bản</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {documents.map((d) => (
              <tr key={d.id}>
                <td>{d.id}</td>
                <td>{d.title}</td>
                <td>{d.group}</td>
                <td>
                  <span className="badge">{DOCUMENT_STATUS[d.status] ?? d.status}</span>
                </td>
                <td>{d.current_version || "—"}</td>
                <td>
                  {profile?.can_upload_documents && d.status !== "withdrawn" && (
                    <button className="danger" onClick={() => void withdraw(d.id)}>
                      Thu hồi
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {documents.length === 0 && <p className="muted">Chưa có tài liệu nào bạn được phép xem.</p>}
      </div>
    </>
  );
}

function ApproveForm(props: { pending: VersionRecord[]; onApprove: (id: string, version: number) => void }) {
  const [id, setId] = useState("");
  const [version, setVersion] = useState(1);
  return (
    <div className="card">
      <h2>Phê duyệt nạp tài liệu</h2>
      <p className="muted">Người phê duyệt phải khác người tải tài liệu lên.</p>
      {props.pending.map((v) => (
        <div className="row" key={`${v.document_id}-${v.version}`}>
          <span>
            {v.document_id} v{v.version} (tải lên bởi {v.uploaded_by})
          </span>
          <button onClick={() => props.onApprove(v.document_id, v.version)}>Phê duyệt</button>
        </div>
      ))}
      <div className="row">
        <input value={id} onChange={(e) => setId(e.target.value)} placeholder="Mã tài liệu" />
        <input
          type="number"
          min={1}
          value={version}
          onChange={(e) => setVersion(Number(e.target.value))}
          style={{ maxWidth: 100 }}
        />
        <button disabled={!id} onClick={() => props.onApprove(id, version)}>
          Phê duyệt
        </button>
      </div>
    </div>
  );
}
