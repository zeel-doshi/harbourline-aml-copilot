export const groups = [
  { label: "L1 Analyst", identities: [
    ["l1", "North · Mira Sen", "20 assigned alerts", "▤"],
    ["l1-south", "South · Priya Raman", "10 assigned alerts", "▤"],
  ] },
  { label: "L2 Investigator", identities: [
    ["l2", "North · Dev Rao", "North handovers", "↳"],
    ["l2-south", "South · Neha Iyer", "South handovers", "↳"],
  ] },
  { label: "QA Reviewer", identities: [["qa", "Isha Shah", "Sampled reviews", "✓"]] },
  { label: "Agent Owner", identities: [["owner", "Arun Das", "Usage and configurations", "◈"]] },
  { label: "CCO / Compliance", identities: [["cco", "Tara Roy", "Metrics and approvals", "◇"]] },
  { label: "Partner Operations Lead", identities: [["partner", "Neel Saha", "Team workload", "▥"]] },
  { label: "Model Risk", identities: [["risk", "Ria Menon", "Versions and evaluations", "◎"]] },
  { label: "InfoSec", identities: [["security", "Kabir Bose", "Redacted security events", "▣"]] },
  { label: "DPO", identities: [["privacy", "Anya Nair", "Privacy evidence", "◉"]] },
] as const;

export type Identity = typeof groups[number]["identities"][number][0];
export type Role = Exclude<Identity, "l1-south" | "l2-south">;
export type Session = { id: Identity; role_code: Role; role: string; name: string; team: string | null; csrf: string; gemini_configured: boolean; ai_available: boolean; ai_mode: string; assistant_provider?: string | null; assistant_model?: string | null };
export type Alert = {
  id: string; customer: string; name: string; trigger: string; age: number; status: string; gaps: number; pack_status: string;
  qa_status?: "qa_pending" | "qa_completed"; synthetic_fixture?: boolean;
};
export type Fact = { id: string; kind: string; value: string | number | string[] | null; label: string; source_ids: string[] };
export type Gap = { id: string; code: string; label: string; source_ids: string[] };
export type Transaction = { id?: string | null; at: string; amount: string; direction: string; channel: string };
export type Source = {
  id: string; title: string; version: number; as_of: string | null;
  detail: Record<string, string | number | string[] | Transaction[]>;
};
export type Trigger = { code?: string; description?: string; observed_label?: string;
  observed?: string | null; threshold?: string | null; unit?: string | null; transactions: string[] };
export type Variant = { id: string; status: string; at: string; config: number };
export type SavedPack = Variant & { alert: string; customer: string };
export type Pack = {
  id: string; snapshot: string; config: number; status: string; reason: string | null; at: string; ai_mode?: string | null;
  summary: { observations: Fact[]; limitations: Gap[] } | null;
  evidence: {
    case: { id: string; customer: string; name: string; account: string; type: string; trigger: string; generated_at?: string; reference_at?: string;
      profile?: Record<string, string>; trigger_details?: Trigger };
    facts: Fact[]; gaps: Gap[]; sources: Source[]; as_of: string;
  };
};
export type Audit = { actor?: string; pack?: string; kind: string; detail: string | null; at: string };
export type SavedReview = { actor: string; pack: string; outcome: string; rationale: string; at: string };
export type History = { review: SavedReview | null; finding: SavedReview | null; events: Audit[]; variants?: Variant[] };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, options?: { csrf?: string; body?: object }) {
  const headers = new Headers();
  if (options?.csrf) headers.set("X-CSRF-Token", options.csrf);
  if (options?.body) headers.set("Content-Type", "application/json");
  const response = await fetch("/api" + path, {
    method: options ? "POST" : "GET",
    headers,
    credentials: "same-origin",
    body: options?.body ? JSON.stringify(options.body) : undefined,
  });
  const result = await response.json();
  if (!response.ok) throw new ApiError(response.status, result.detail ?? "Request failed.");
  return result as T;
}

export function readable(value: string) {
  const labels: Record<string, string> = {
    close: "Simulated close", escalate: "Escalated", accepted: "AI verified",
    deterministic: "Evidence ready", fallback: "Evidence fallback", assigned: "Assigned",
    gemini_unconfigured: "Gemini key is not configured",
    meets_standard: "Meets standard", needs_coaching: "Needs coaching", simulated_reopen: "Simulated reopening", missed_escalation: "Closure should have escalated",
  };
  return labels[value] ?? value.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());
}

export function valueText(fact: Fact) {
  if (fact.value === null) return "Unknown";
  if (["credits", "debits", "net", "declared_income"].includes(fact.kind)) return formatINR(String(fact.value));
  if (["trigger_observed", "trigger_threshold"].includes(fact.kind) && String(fact.value).includes(".")) {
    return formatINR(String(fact.value));
  }
  if (["window_start", "window_end"].includes(fact.kind)) return formatTime(String(fact.value));
  return Array.isArray(fact.value) ? fact.value.join(", ") || "None" : String(fact.value);
}

export function formatINR(value: string) {
    const [whole, fraction = "00"] = value.split(".");
    const sign = whole.startsWith("-") ? "−" : "";
    const digits = whole.replace(/^-/, "");
    const tail = digits.slice(-3);
    const prefix = digits.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
    return `${sign}₹${prefix ? prefix + "," : ""}${tail}.${fraction}`;
}

export function filterAlerts(alerts: Alert[], query: string, status: string) {
  const needle = query.toLowerCase().trim();
  return alerts.filter((row) => (!status || (row.qa_status ?? row.status) === status) &&
    [row.id, row.name, row.customer, row.trigger].some((text) => (text ?? "").toLowerCase().includes(needle)));
}

export function formatTime(value: string | null) {
  if (!value) return "Unknown";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium",
    timeStyle: "short", hourCycle: "h23" }).format(date) + " IST";
}
