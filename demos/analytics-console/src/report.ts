export const LIMIT = 65_536;
const STATUS = ["waiting_review", "complete", "denied", "needs_operator"] as const;
type Status = typeof STATUS[number];
type Day = { day: string; count: number };
export type Report = {
  thread_id: string; snapshot: string; intent: "count" | "daily"; start: string; end: string;
  status: Status; trace: string[]; decision?: "approve" | "deny";
  pending: { reason: string }[]; count?: number; days: Day[]; reason?: string;
};

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("Expected an analytics report object.");
  }
  return value as Record<string, unknown>;
}

function match(value: unknown, pattern: RegExp): string {
  if (typeof value !== "string" || !pattern.test(value)) {
    throw new Error("The report contains an invalid field.");
  }
  return value;
}

const asDate = (value: unknown) => {
  const date = match(value, /^\d{4}-\d{2}-\d{2}$/);
  const time = Date.parse(date);
  if (!Number.isFinite(time) || new Date(time).toISOString().slice(0, 10) !== date) {
    throw new Error("The report contains an invalid date.");
  }
  return date;
};

function count(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new Error("The report contains an invalid event count.");
  }
  return value;
}

export function parseReport(text: string): Report {
  if (text.length > LIMIT) throw new Error("The report exceeds 64 KB.");
  const input = record(JSON.parse(text));
  if (input.version !== 1) throw new Error("Unsupported analytics report version.");
  const thread_id = match(input.thread_id, /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i);
  const snapshot = match(input.snapshot, /^[\da-f]{64}$/);
  const start = asDate(input.start);
  const end = asDate(input.end);
  const span = (Date.parse(end) - Date.parse(start)) / 86_400_000;
  if (span < 1 || span > 31) throw new Error("The report window is invalid.");
  const intent = input.intent;
  if (intent !== "count" && intent !== "daily") throw new Error("Unknown report intent.");
  const status = STATUS.find(value => input.status === value);
  if (!status) throw new Error("Unknown workflow status.");
  const decision = input.decision;
  if (decision !== undefined && decision !== "approve" && decision !== "deny") {
    throw new Error("Unknown review decision.");
  }
  if (!Array.isArray(input.trace) || input.trace.length > 3 || !Array.isArray(input.pending)) {
    throw new Error("Invalid workflow trace or review state.");
  }
  const trace = input.trace.map(value => match(value, /^(review|event_count|events_by_day|fill_days)$/));
  if (input.pending.length !== Number(status === "waiting_review")) {
    throw new Error("The review state does not match the report status.");
  }
  const pending = input.pending.map(value => {
    const pause = record(value);
    if (pause.source_sha256 !== snapshot || pause.start !== start || pause.end_exclusive !== end) {
      throw new Error("The review and report evidence disagree.");
    }
    return { reason: match(pause.reason, /^[\w -]{1,120}$/) };
  });
  const report: Report = { thread_id, snapshot, start, end, intent, status, trace, pending, decision, days: [] };
  if (status === "needs_operator") {
    report.reason = match(record(input.result).reason, /^(warehouse_error|catalog_mismatch)$/);
  }
  if (status === "complete") {
    const result = record(input.result);
    report.count = count(result.count);
    if (intent === "daily") {
      if (!Array.isArray(result.days) || result.days.length !== span) {
        throw new Error("The daily totals do not cover the report window.");
      }
      report.days = result.days.map((value, index) => {
        const row = record(value);
        const day = asDate(row.day);
        if (Date.parse(day) !== Date.parse(start) + index * 86_400_000) {
          throw new Error("The daily totals are out of order.");
        }
        return { day, count: count(row.count) };
      });
      if (report.days.reduce((sum, day) => sum + day.count, 0) !== report.count) {
        throw new Error("The daily totals do not reconcile.");
      }
    }
  }
  return report;
}

