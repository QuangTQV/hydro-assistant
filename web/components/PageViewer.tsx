"use client";

import { useEffect, useState } from "react";

import { useApi } from "@/lib/api";
import type { Citation } from "@/lib/types";

/** The cited page of the original document, loaded with the user's own permissions. */
export function PageViewer({ citation }: { citation: Citation | null }) {
  const { blobUrl } = useApi();
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!citation) return;
    let current = "";
    setError("");
    setUrl("");
    blobUrl(`/api/documents/${encodeURIComponent(citation.document_id)}/pages/${citation.page}.png`)
      .then((value) => {
        current = value;
        setUrl(value);
      })
      .catch(() => setError("Không mở được trang tài liệu."));
    return () => {
      if (current) URL.revokeObjectURL(current);
    };
  }, [citation, blobUrl]);

  if (!citation) return <p className="muted">Bấm vào một trích dẫn để xem trang gốc.</p>;
  return (
    <div className="page-view">
      <h2>
        {citation.document_title} – trang {citation.page}
      </h2>
      {citation.section_path.length > 0 && (
        <p className="muted">{citation.section_path.join(" › ")}</p>
      )}
      <p className="quote">“{citation.quote}”</p>
      {error && <p className="error">{error}</p>}
      {url ? <img src={url} alt={`Trang ${citation.page}`} /> : !error && <p className="muted">Đang tải trang…</p>}
    </div>
  );
}
