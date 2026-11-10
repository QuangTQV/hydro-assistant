// Vietnamese number and date formatting for display.

export function number(value: string | number | null, decimals = 1): string {
  if (value === null || value === "") return "—";
  const parsed = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(parsed)) return "—";
  return parsed.toLocaleString("vi-VN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function day(iso: string): string {
  const [year, month, date] = iso.slice(0, 10).split("-");
  return `${date}/${month}/${year}`;
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
}

export function yesterday(): string {
  const value = new Date(Date.now() - 86_400_000);
  return value.toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" });
}

export const TICKET_STATUS: Record<string, string> = {
  open: "Mới",
  in_progress: "Đang xử lý",
  resolved: "Đã xử lý",
  rejected: "Từ chối",
  cancelled: "Đã hủy",
};

export const DOCUMENT_STATUS: Record<string, string> = {
  pending: "Chờ duyệt",
  indexing: "Đang nạp",
  indexed: "Đã nạp",
  failed: "Lỗi nạp",
  withdrawn: "Đã thu hồi",
};
