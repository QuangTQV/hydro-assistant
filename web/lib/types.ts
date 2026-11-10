// Contracts returned by the backend API (mirrors backend/src/hydro/models).

export type Profile = {
  id: string;
  name: string;
  roles: string[];
  employee_id: string | null;
  can_upload_documents: boolean;
  can_approve_documents: boolean;
  can_load_reports: boolean;
  can_view_kpi: boolean;
  knowledge_groups: string[];
};

export type Citation = {
  document_id: string;
  document_title: string;
  version: number;
  page: number;
  section_path: string[];
  quote: string;
};

export type AnswerPoint = { text: string; citations: Citation[] };

export type Answer = {
  status: "answered" | "no_information";
  message: string;
  points: AnswerPoint[];
  ai_generated: boolean;
  answer_id: string;
};

export type TicketSuggestion = {
  category: string;
  category_name: string;
  department_name: string;
  title: string;
};

export type HrAnswer = {
  kind: "personal" | "policy" | "ticket_suggestion" | "handoff";
  message: string;
  knowledge: Answer | null;
  suggestion: TicketSuggestion | null;
  answer_id: string;
};

export type DocumentView = {
  id: string;
  title: string;
  group: string;
  status: string;
  current_version: number;
};

export type VersionRecord = {
  document_id: string;
  version: number;
  status: string;
  uploaded_by: string;
  approved_by: string | null;
  error: string | null;
};

export type Provenance = { source_file: string; source_sha256: string; source_location: string };

export type MetricCard = {
  code: string;
  name: string;
  unit: string;
  aggregation: "sum" | "last" | "avg";
  decimals: number;
  day_value: string | null;
  month_to_date: string | null;
  plan_month: string | null;
  plan_percent: string | null;
  expected_percent: string | null;
  contract_month: string | null;
  sources: Provenance[];
};

export type Anomaly = { kind: string; subject: string; message: string };

export type RepairTask = {
  id: string;
  title: string;
  unit: string;
  due_date: string;
  percent_done: string;
  note: string;
};

export type Briefing = {
  plant_name: string;
  day: string;
  cards: MetricCard[];
  anomalies: Anomaly[];
  repairs: RepairTask[];
  commentary: string;
  commentary_note: string;
};

export type MetricValue = { metric: string; period: string; value: string; provenance: Provenance };

export type Ticket = {
  id: string;
  requester_id: string;
  category: string;
  department: string;
  title: string;
  description: string;
  status: "open" | "in_progress" | "resolved" | "rejected" | "cancelled";
  assignee_id: string | null;
  due_at: string;
  created_at: string;
};

export type TicketEvent = { actor_id: string; kind: string; note: string; at: string };

export type KpiReport = {
  start: string;
  end: string;
  lookups: number;
  answered_lookups: number;
  median_latency_ms: number;
  p95_latency_ms: number;
  feedback_total: number;
  feedback_correct: number;
  weekly_active_users: number;
  licensed_accounts: number;
  weekly_active_percent: number;
  hr_questions: number;
  hr_self_served: number;
  tickets_created: number;
  briefings_sent: number;
  model_calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  daily: { day: string; lookups: number; hr_questions: number }[];
};
