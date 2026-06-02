/**
 * CSV Export Utilities
 *
 * Provides client-side CSV generation and download for:
 * - Account export (email, platform, level, status, trial_end_date)
 * - Usage report export (period, total_calls, success_calls, fail_calls)
 */

function escapeCsvField(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const str = String(value);
  if (str.includes(",") || str.includes('"') || str.includes("\n")) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function arrayToCsv<T>(rows: T[], columns: (keyof T)[]): string {
  const header = columns.map((col) => escapeCsvField(String(col))).join(",");
  const body = rows.map((row) =>
    columns.map((col) => escapeCsvField(row[col] as string | number | null | undefined)).join(",")
  );
  return [header, ...body].join("\n");
}

function downloadCsv(content: string, filename: string): void {
  const BOM = "\uFEFF";
  const blob = new Blob([BOM + content], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export interface AccountExportRow {
  email: string;
  platform: string;
  account_level: string;
  status: string;
  trial_end_date: string | null;
  created_at: string;
}

export function exportAccountsCsv(rows: AccountExportRow[]): void {
  const columns: (keyof AccountExportRow)[] = [
    "email",
    "platform",
    "account_level",
    "status",
    "trial_end_date",
    "created_at",
  ];
  const csv = arrayToCsv(rows, columns);
  const timestamp = new Date().toISOString().slice(0, 10);
  downloadCsv(csv, `accounts-${timestamp}.csv`);
}

export interface UsageExportRow {
  period: string;
  total_calls: number;
  success_calls: number;
  fail_calls: number;
}

export function exportUsageCsv(
  rows: UsageExportRow[],
  options?: {
    filename?: string;
    includePlatformBreakdown?: { platform: string; total_calls: number; percentage: number }[];
    includeTopUsers?: { user_id: string | null; total_calls: number }[];
  }
): void {
  const timestamp = new Date().toISOString().slice(0, 10);
  const lines: string[] = [];

  lines.push("\uFEFF# 用量统计报告");
  lines.push(`# 生成时间: ${new Date().toLocaleString()}`);
  lines.push("");

  if (options?.includePlatformBreakdown && options.includePlatformBreakdown.length > 0) {
    lines.push("# 平台占比");
    lines.push("平台,调用量,占比");
    options.includePlatformBreakdown.forEach((p) => {
      lines.push([p.platform ?? "unknown", p.total_calls, `${p.percentage.toFixed(1)}%`].join(","));
    });
    lines.push("");
  }

  lines.push("# 日用量明细");
  const columns: (keyof UsageExportRow)[] = ["period", "total_calls", "success_calls", "fail_calls"];
  lines.push(arrayToCsv(rows, columns));

  if (options?.includeTopUsers && options.includeTopUsers.length > 0) {
    lines.push("");
    lines.push("# Top 用户");
    lines.push("用户,总调用量");
    options.includeTopUsers.forEach((u, idx) => {
      lines.push([`${idx + 1}. ${u.user_id ?? "anonymous"}`, u.total_calls].join(","));
    });
  }

  downloadCsv(lines.join("\n"), options?.filename ?? `usage-report-${timestamp}.csv`);
}
