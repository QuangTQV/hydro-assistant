"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";

import { Chart } from "@/components/Chart";
import { ApiError, useApi } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { day, number, yesterday } from "@/lib/format";
import type { Briefing, MetricCard, MetricValue, Provenance } from "@/lib/types";

function monthStart(iso: string): string {
  return `${iso.slice(0, 8)}01`;
}

export default function Dashboard() {
  const { get, upload, blobUrl } = useApi();
  const { profile } = useAuth();
  const [date, setDate] = useState(yesterday());
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [series, setSeries] = useState<MetricValue[]>([]);
  const [sources, setSources] = useState<MetricCard | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const current = await get<Briefing>(`/api/operations/briefing?day=${date}`);
      setBriefing(current);
      const first = current.cards.find((c) => c.aggregation === "sum") ?? current.cards[0];
      setSeries(
        first
          ? await get<MetricValue[]>(
              `/api/operations/metrics/${first.code}?start=${monthStart(date)}&end=${date}`,
            )
          : [],
      );
    } catch (caught) {
      setBriefing(null);
      setError(caught instanceof ApiError ? caught.message : "Không tải được bảng điều hành.");
    }
  }, [date, get]);

  useEffect(() => {
    void load();
  }, [load]);

  async function download(kind: "xlsx" | "pdf") {
    try {
      const url = await blobUrl(`/api/operations/briefing/export.${kind}?day=${date}`);
      const link = document.createElement("a");
      link.href = url;
      link.download = `ban-tin-${date}.${kind}`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Không xuất được tệp.");
    }
  }

  async function openSource(source: Provenance) {
    const url = await blobUrl(`/api/operations/sources/${source.source_sha256}`);
    const link = document.createElement("a");
    link.href = url;
    link.download = source.source_file;
    link.click();
    URL.revokeObjectURL(url);
  }

  const chartCard = briefing?.cards.find((c) => c.aggregation === "sum") ?? briefing?.cards[0];
  const chart = useMemo(
    () => ({
      labels: series.map((v) => day(v.period).slice(0, 5)),
      series: [{ name: chartCard?.name ?? "", data: series.map((v) => Number(v.value)), type: "bar" as const }],
    }),
    [series, chartCard?.name],
  );

  return (
    <>
      <h1>Bảng điều hành</h1>
      <div className="card row">
        <label style={{ margin: 0 }}>
          Ngày báo cáo
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <button className="secondary" onClick={() => void download("xlsx")}>Xuất Excel</button>
        <button className="secondary" onClick={() => void download("pdf")}>Xuất PDF</button>
      </div>
      {error && <p className="error">{error}</p>}
      {briefing && (
        <>
          <div className="grid">
            {briefing.cards.map((card) => (
              <div className="card metric" key={card.code}>
                <div className="muted">{card.name}</div>
                <div className="value">
                  {number(card.day_value, card.decimals)} <span className="muted">{card.unit}</span>
                </div>
                {card.aggregation === "sum" && (
                  <div className="muted">
                    Lũy kế tháng {number(card.month_to_date, card.decimals)} {card.unit}
                  </div>
                )}
                {card.plan_percent !== null && (
                  <div
                    className={
                      Number(card.plan_percent) + 10 < Number(card.expected_percent) ? "warn" : "ok"
                    }
                  >
                    {number(card.plan_percent, 1)}% kế hoạch (tiến độ thời gian{" "}
                    {number(card.expected_percent, 1)}%)
                  </div>
                )}
                {card.contract_month !== null && (
                  <div className="muted">Qc tháng {number(card.contract_month, card.decimals)}</div>
                )}
                <button className="citation" onClick={() => setSources(card)}>
                  Nguồn số liệu ({card.sources.length})
                </button>
              </div>
            ))}
          </div>
          <div className="split">
            <div className="card">
              <h2>Cần chú ý</h2>
              {briefing.anomalies.length === 0 ? (
                <p className="ok">Không có bất thường.</p>
              ) : (
                <ul>
                  {briefing.anomalies.map((a, i) => (
                    <li key={i} className={a.kind === "missing" ? "warn" : "bad"}>
                      {a.message}
                    </li>
                  ))}
                </ul>
              )}
              <h2>Tiến độ sửa chữa</h2>
              <table>
                <tbody>
                  {briefing.repairs.map((r) => (
                    <tr key={r.id}>
                      <td>
                        {r.title}
                        <div className="muted">{r.unit}</div>
                      </td>
                      <td>{number(r.percent_done, 0)}%</td>
                      <td className={Number(r.percent_done) < 100 && r.due_date < date ? "bad" : ""}>
                        hạn {day(r.due_date)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {briefing.commentary && (
                <>
                  <h2>Nhận xét</h2>
                  <p>{briefing.commentary}</p>
                </>
              )}
              {briefing.commentary_note && <p className="notice">{briefing.commentary_note}</p>}
            </div>
            <div className="card">
              <h2>{chartCard?.name} trong tháng</h2>
              <Chart labels={chart.labels} series={chart.series} />
            </div>
          </div>
          {sources && (
            <div className="card">
              <h2>Nguồn số liệu: {sources.name}</h2>
              <table>
                <thead>
                  <tr>
                    <th>Tệp</th>
                    <th>Vị trí</th>
                    <th>SHA-256</th>
                  </tr>
                </thead>
                <tbody>
                  {sources.sources.map((s, i) => (
                    <tr key={i}>
                      <td>
                        <button className="citation" onClick={() => void openSource(s)}>
                          {s.source_file}
                        </button>
                      </td>
                      <td>{s.source_location}</td>
                      <td className="muted">{s.source_sha256.slice(0, 16)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      {profile?.can_load_reports && <ReportUpload onLoaded={() => void load()} upload={upload} />}
    </>
  );
}

function ReportUpload(props: {
  onLoaded: () => void;
  upload: <T>(path: string, form: FormData) => Promise<T>;
}) {
  const [message, setMessage] = useState("");
  const [problems, setProblems] = useState<string[]>([]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    setProblems([]);
    try {
      const result = await props.upload<{ values: number; replaced_values: number }>(
        "/api/operations/reports",
        new FormData(event.currentTarget),
      );
      setMessage(`Đã nạp ${result.values} giá trị (${result.replaced_values} giá trị được cập nhật).`);
      props.onLoaded();
    } catch (caught) {
      if (caught instanceof ApiError) {
        setMessage(caught.message);
        setProblems(caught.problems);
      } else {
        setMessage("Không nạp được tệp.");
      }
    }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h2>Nạp báo cáo vận hành (biểu mẫu chuẩn)</h2>
      <div className="row">
        <input type="date" name="report_day" defaultValue={yesterday()} required style={{ maxWidth: 180 }} />
        <input type="file" name="file" accept=".xlsx" required />
        <button type="submit">Nạp</button>
      </div>
      {message && <p>{message}</p>}
      {problems.length > 0 && (
        <ul className="error">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
    </form>
  );
}
