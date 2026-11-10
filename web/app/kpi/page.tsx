"use client";

import { useEffect, useMemo, useState } from "react";

import { Chart } from "@/components/Chart";
import { ApiError, useApi } from "@/lib/api";
import { day, number } from "@/lib/format";
import type { KpiReport } from "@/lib/types";

function percent(part: number, whole: number): string {
  return whole ? `${number((100 * part) / whole, 1)}%` : "—";
}

export default function Kpi() {
  const { get } = useApi();
  const [days, setDays] = useState(30);
  const [report, setReport] = useState<KpiReport | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    get<KpiReport>(`/api/kpi?days=${days}`)
      .then((value) => {
        setReport(value);
        setError("");
      })
      .catch((caught: unknown) =>
        setError(caught instanceof ApiError ? caught.message : "Không tải được KPI."),
      );
  }, [days, get]);

  const chart = useMemo(
    () => ({
      labels: (report?.daily ?? []).map((d) => day(d.day).slice(0, 5)),
      series: [
        { name: "Lượt tra cứu", data: (report?.daily ?? []).map((d) => d.lookups), type: "bar" as const },
        { name: "Câu hỏi HR", data: (report?.daily ?? []).map((d) => d.hr_questions), type: "bar" as const },
      ],
    }),
    [report],
  );

  return (
    <>
      <h1>KPI sử dụng</h1>
      <div className="card row">
        <label style={{ margin: 0 }}>
          Khoảng thời gian
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={7}>7 ngày</option>
            <option value={30}>30 ngày</option>
            <option value={90}>90 ngày</option>
          </select>
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      {report && (
        <>
          <div className="grid">
            <Metric label="Lượt tra cứu" value={String(report.lookups)}
              note={`${percent(report.answered_lookups, report.lookups)} có câu trả lời`} />
            <Metric label="Thời gian phản hồi"
              value={`${number(report.median_latency_ms / 1000, 1)} giây`}
              note={`p95 ${number(report.p95_latency_ms / 1000, 1)} giây (chỉ tiêu < 60 giây)`}
              tone={report.p95_latency_ms < 60_000 ? "ok" : "bad"} />
            <Metric label="Tỷ lệ trả lời đúng (người dùng đánh giá)"
              value={percent(report.feedback_correct, report.feedback_total)}
              note={`${report.feedback_total} lượt đánh giá`} />
            <Metric label="Người dùng hoạt động 7 ngày"
              value={`${report.weekly_active_users}/${report.licensed_accounts}`}
              note={`${number(report.weekly_active_percent, 1)}% (chỉ tiêu ≥ 60%)`}
              tone={report.weekly_active_percent >= 60 ? "ok" : "warn"} />
            <Metric label="Câu hỏi HR tự xử lý" value={percent(report.hr_self_served, report.hr_questions)}
              note={`${report.hr_self_served}/${report.hr_questions} câu, ${report.tickets_created} phiếu`} />
            <Metric label="Bản tin đã gửi" value={String(report.briefings_sent)} note="lượt gửi thành công" />
            <Metric label="Lượt gọi mô hình AI" value={number(report.model_calls, 0)}
              note={`${number(report.prompt_tokens + report.completion_tokens, 0)} token`} />
          </div>
          <div className="card">
            <h2>
              Theo ngày ({day(report.start)} – {day(report.end)})
            </h2>
            <Chart labels={chart.labels} series={chart.series} />
          </div>
        </>
      )}
    </>
  );
}

function Metric(props: { label: string; value: string; note: string; tone?: "ok" | "warn" | "bad" }) {
  return (
    <div className="card metric">
      <div className="muted">{props.label}</div>
      <div className={`value ${props.tone ?? ""}`}>{props.value}</div>
      <div className="muted">{props.note}</div>
    </div>
  );
}
