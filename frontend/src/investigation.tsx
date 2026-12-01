import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, formatTime, readable } from "./api";
import type { Session } from "./api";
import { Badge, Empty, ErrorMessage, Stats } from "./components";

export type DocumentRef = { id: string; title: string; version: number; page: number; pages: number; status: string; issued: string };
type Evidence = { id: string; label: string; text: string; refs: string[]; document: DocumentRef | null; pack?: string };
type Clause = { text:string; evidence_ids:string[]; kind:"fact"|"comparison"|"limitation" };
type Narrative = { direct:Clause[]; supporting:Clause[]; verification_steps:string[] };
type Answer = {
  task: string; thread: string; question: string; status: string; reason: string | null; items: Evidence[];
  draft: string | null; action: string | null; pack: string | null; at: string;
  execution_mode?: string; historical?: boolean; history_notice?:string; narrative?: Narrative;
  trace: { tool: string; outcome: string; duration_ms: number }[];
};
type Action = { id: string; binding: string; alert: string; outcome: string; pack: string; rationale: string; destination: string };
type Thread = { id: string; at: string };
const suggestions: Record<string, string[]> = {
  l1: ["Why was this alert generated?", "Compare cash deposits with earlier activity and declared income",
    "Summarise the KYC documents and account statement", "What does the AML investigation SOP require?",
    "What evidence is missing?", "Draft investigation notes"],
  l2: ["Show the L1 handover rationale and reviewed pack", "Analyse historical transactions and linked accounts",
    "Summarise the source-of-funds declaration"],
  qa: ["Replay the reviewed evidence and compare it with the rationale", "What does the QA review checklist require?",
    "Prepare a QA finding for coaching"],
  cco: ["Show backlog ageing, throughput and QA findings", "What is the conditional capacity improvement?"],
  owner: ["How much estimated inference cost and token usage was recorded today?", "Show the operational fallback procedure"],
};

function docURL(doc: DocumentRef, alert?: string, suffix = "", download = false) {
  const params = new URLSearchParams();
  if (alert) params.set("alert", alert);
  if (download) params.set("download", "true");
  return `/investigation/documents/${doc.id}/${doc.version}${suffix}?${params}`;
}

export function DocumentViewer({ selection, alert, onClose }: { selection: DocumentRef; alert?: string; onClose: () => void }) {
  const [page, setPage] = useState(selection.page);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<{ text: string }>(docURL(selection, alert, `/pages/${page}`))
      .then((response) => { if (active) { setText(response.text); setError(""); } })
      .catch((e: Error) => { if (active) { setText(""); setError(e.message); } });
    return () => { active = false; };
  }, [selection, alert, page]);
  return <section className="panel padded stack document-viewer" aria-label="Document preview">
    <div className="section-title"><h2>{selection.title}</h2><button className="secondary" onClick={onClose}>Close preview</button></div>
    <div className="button-row">
      <Badge tone="amber">Synthetic — demo only</Badge>
      <span className="muted">{selection.id} · v{selection.version} · {selection.status} · {selection.issued}</span>
      <a className="link" href={"/api" + docURL(selection, alert, "", true)}>Download PDF</a>
      <a className="link" href={"/api" + docURL(selection, alert) + `#page=${page}`} target="_blank" rel="noreferrer">Open PDF in new tab</a>
    </div>
    <div className="button-row">
      <button className="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous page</button>
      <span>Page {page} of {selection.pages}</span>
      <button className="secondary" disabled={page >= selection.pages} onClick={() => setPage(page + 1)}>Next page</button>
    </div>
    <ErrorMessage message={error} />
    <iframe key={page} title={`${selection.title} PDF · page ${page}`}
      src={"/api" + docURL(selection, alert) + `#page=${page}&toolbar=0`} />
    <details><summary>Read accessible page text</summary><pre className="document-text">{text}</pre></details>
  </section>;
}

export function Investigation({ user, alert, pack, onSource, onDone, onDocument, onDraft, embedded = false }: {
  user: Session; alert?: string; pack?: string; onSource?: (ref: string, pack?:string) => void; onDone?: () => void;
  onDocument?: (doc: DocumentRef) => void; onDraft?: (draft: string) => void; embedded?: boolean;
}) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Answer[]>([]);
  const [thread, setThread] = useState<string>();
  const [histories, setHistories] = useState<Thread[]>([]);
  const [collection, setCollection] = useState(alert && user.role_code !== "qa" ? "customer" : "policy");
  const [docQuery, setDocQuery] = useState("");
  const [docs, setDocs] = useState<DocumentRef[] | null>(null);
  const [selected, setSelected] = useState<DocumentRef | null>(null);
  const [busy, setBusy] = useState(false);
  const [restoring,setRestoring] = useState(true);
  const [error, setError] = useState("");
  const [rationale, setRationale] = useState("");
  const [action, setAction] = useState<Action | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [completed, setCompleted] = useState("");
  const transcript = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const region=transcript.current;
    const latest=region?.querySelector<HTMLElement>(".chat-turn:last-of-type");
    if (latest && region) region.scrollTop += latest.getBoundingClientRect().top - region.getBoundingClientRect().top;
  }, [turns]);
  const last = turns.at(-1);
  const scope = alert ? `alert=${alert}&` : "";

  useEffect(() => {
    let active = true;
    setRestoring(true); setTurns([]);setThread(undefined);setHistories([]);
    api<Thread[]>(`/investigation/history?${scope}`).then(async (result) => {
      if (!active) return;
      setHistories(result);
      if (result[0]) {
        const saved = await api<Answer[]>(`/investigation/history?${scope}thread=${result[0].id}`);
        if (active) {setThread(result[0].id);setTurns(saved);}
      }
    }).catch((e: Error) => { if (active) setError(e.message); })
      .finally(()=>{ if(active) setRestoring(false); });
    return () => { active = false; };
  }, [scope, user.id]);

  async function ask(value: string) {
    if (!value.trim() || busy || restoring) return;
    setBusy(true); setError(""); setAction(null); setAcknowledged(false); setCompleted("");
    try {
      const result = await api<Answer>("/investigation/ask", { csrf: user.csrf, body: { question: value, alert, thread, pack } });
      setThread(result.thread); setTurns((old) => [...old, result]); setQuestion("");
      setHistories((old)=>[{id:result.thread,at:result.at},...old.filter(item=>item.id!==result.thread)]);
      setRationale(result.draft ?? "");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function load(id: string) {
    setError(""); setAction(null); setAcknowledged(false); setCompleted(""); setRationale(""); setQuestion("");
    if (!id) { setThread(undefined); setTurns([]); return; }
    setBusy(true);
    try {
      const saved = await api<Answer[]>(`/investigation/history?${scope}thread=${id}`);
      setTurns(saved); setThread(id);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function search(event: FormEvent) {
    event.preventDefault(); setError("");
    try {
      setDocs(await api<DocumentRef[]>(`/investigation/documents?${scope}collection=${collection}&q=${encodeURIComponent(docQuery)}`));
    } catch (e) { setError((e as Error).message); }
  }

  async function prepare() {
    if (!last) return;
    setBusy(true); setError("");
    try {
      setAction(await api<Action>("/investigation/prepare", { csrf: user.csrf, body: { alert, task: last.task, rationale } }));
      setAcknowledged(false);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function decide(decision: "confirm" | "cancel") {
    if (!action) return;
    setBusy(true); setError("");
    try {
      const result = await api<{ status: string; outcome: string }>("/investigation/confirm",
        { csrf: user.csrf, body: { id: action.id, binding: action.binding, decision } });
      setCompleted(result.status === "confirmed" ? `Recorded · ${readable(result.outcome)}` : "Preparation cancelled.");
      setAction(null); setAcknowledged(false);
      if (result.status === "confirmed") onDone?.();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  function renderCitations(parts: Evidence[], turn:Answer) {
    const refs = new Map<string,Evidence>();
    for (const part of parts) for (const ref of part.refs) {
      const key=`${part.pack ?? turn.pack ?? ""}:${ref}`;
      if (!refs.has(key) || part.document) refs.set(key,part);
    }
    return <span className="citations">{[...refs.entries()].map(([key,part]) => {
      const ref=key.slice(key.indexOf(":")+1);
      if (part.document && ref.startsWith(part.document.id + " "))
        return <button type="button" className="citation" key={key} onClick={() => part.document && inspect(part.document)}>{ref}</button>;
      if(onSource && ref.startsWith("SRC-"))
        return <button type="button" className="citation" key={key} onClick={() => onSource(ref,part.pack ?? turn.pack ?? undefined)}>{ref}</button>;
      return <span className="muted" key={key}>{ref}</span>;
    })}</span>;
  }

  function modeLabel(turn:Answer) {
    if(turn.status==="local") return "Deterministic";
    if(turn.status==="fallback") return "Deterministic fallback";
    if(turn.status==="verified") return turn.execution_mode==="mock" ? "Mock demonstration" :
      turn.execution_mode==="live" ? turn.trace.some(entry=>["transactions","movements","operations","usage"].includes(entry.tool)) ?
        "Live AI · verified calculations" : "Live AI · source-validated" : "Source-validated";
    return readable(turn.status);
  }

  const inspect = onDocument ?? setSelected;
  return <div className={`stack investigation-assistant ${embedded ? "embedded-copilot" : ""}`}>
    <section className="panel padded stack copilot-shell" aria-label="Investigation Assistant">
      <div className="section-title"><h2>{embedded ? "Investigation Copilot" : "Operations Copilot"}</h2><Badge tone="cyan">{user.ai_mode === "mock" ? "Mock mode" : user.assistant_provider ? `${user.assistant_provider} live` : "Local mode"}</Badge></div>
      <div className="button-row">
        <button className="secondary" disabled={busy || restoring} onClick={() => void load("")}>New conversation</button>
        <select aria-label="Private conversations" value={thread ?? ""} onChange={(e) => void load(e.target.value)} disabled={busy || restoring}>
          <option value="">Private conversations</option>
          {histories.map((entry) => <option key={entry.id} value={entry.id}>{entry.id === histories[0]?.id ? "Latest · " : ""}{formatTime(entry.at)}</option>)}
        </select>
      </div>
      <div className="button-row assistant-suggestions">{suggestions[user.role_code]?.map((prompt) =>
        <button className="secondary" key={prompt} disabled={busy || restoring} onClick={() => void ask(prompt)}>{prompt}</button>)}</div>
      <ErrorMessage message={error} />
      <div ref={transcript} className="stack chat-transcript" aria-live="polite">
        {!turns.length && <p className="muted">{restoring ? "Restoring conversation…" : "Ask a question about the evidence available in this workspace."}</p>}
        {turns.map((turn) => <article key={turn.task} className="chat-turn">
          <div className="section-title"><h3>{turn.question || "Investigation request"}</h3>
            <Badge tone={turn.status === "verified" ? "mint" : turn.status === "local" ? "cyan" : "amber"}>
              {modeLabel(turn)}
            </Badge></div>
          {turn.historical && <p className="muted">Historical evidence · case evidence has changed.</p>}
          {turn.history_notice && <p className="muted">{turn.history_notice}</p>}
          {turn.reason && <p className="muted">{turn.reason === "second_round_synthesis_limit" ? "Local evidence from both tool rounds is shown. This turn reached the limit for a final live synthesis and separate Critic check."
            : turn.status === "fallback" && ["provider_error","provider_rate_limit","provider_unavailable","timeout"].includes(turn.reason)
            ? `Live synthesis was unavailable (${readable(turn.reason)}). ${turn.items.length ? "The answer below uses verified local sources." : "No verified local answer was available for this request."}`
            : readable(turn.reason)}</p>}
          {turn.narrative && <>
            {[...turn.narrative.direct,...turn.narrative.supporting].map((clause,index)=>
              <p className={`chat-prose chat-${clause.kind}`} key={index}>
                {clause.kind==="limitation"&&<strong>Limitation. </strong>}{clause.text}
                {renderCitations(turn.items.filter((part)=>clause.evidence_ids.includes(part.id)),turn)}
              </p>)}
            {!!turn.narrative.verification_steps.length&&<div className="chat-checks"><strong>What to verify</strong>
              <ul>{turn.narrative.verification_steps.map(line=><li key={line}>{line}</li>)}</ul></div>}
          </>}
          {!!turn.items.length && <details open={turn.narrative ? undefined : true}><summary>Evidence details</summary>
            <dl className="chat-evidence">{turn.items.map((part) => <div key={part.id}>
              <dt>{part.label}</dt><dd>{part.text}</dd><dd>{renderCitations([part],turn)}</dd>
            </div>)}</dl></details>}
          {turn.draft && !turn.action && <details><summary>{user.role_code === "cco" ? "Draft management report" : "Draft investigation notes"}</summary><pre className="document-text">{turn.draft}</pre>{onDraft&&<button className="secondary" onClick={()=>onDraft(turn.draft!)}>Edit in private notes</button>}</details>}
          {turn.trace.length > 0 && <details><summary>Execution summary</summary>
            <ul>{turn.trace.map((entry,index) => <li key={`${entry.tool}-${index}`}>{readable(entry.tool)} · {entry.outcome} · {entry.duration_ms} ms</li>)}</ul>
          </details>}
        </article>)}
      {busy && <p className="muted" role="status">Checking authorised evidence…</p>}
      {last?.action && !completed && <section className="stack conversation-action" aria-label="Human workflow action">
        <h3>Pending confirmation · {last.action === "escalate" ? "Escalation" : last.action === "close" ? "Closure" : readable(last.action)} · {alert}</h3>
        {action ? <>
          <p>Destination · {action.destination}</p><details><summary>Bound evidence pack</summary><p className="mono">{action.pack}</p></details>
          <blockquote>{action.rationale}</blockquote>
          <label className="check"><input type="checkbox" checked={acknowledged} onChange={(e) => setAcknowledged(e.target.checked)} />
            I reviewed this pack and confirm this is my simulated decision.</label>
          <div className="button-row"><button className="primary" disabled={!acknowledged || busy} onClick={() => void decide("confirm")}>Confirm simulated action</button>
            <button className="secondary" disabled={busy || restoring} onClick={() => void decide("cancel")}>Cancel preparation</button></div>
        </> : <div className="form-stack">
          <label>Human rationale<textarea maxLength={1500} rows={4} value={rationale} onChange={(e) => setRationale(e.target.value)} /></label>
          <button className="secondary" disabled={busy || rationale.trim().length < 8} onClick={() => void prepare()}>Review action details</button>
        </div>}
      </section>}
      {completed && <p className="notice" role="status">{completed}</p>}
      </div>
      <form className="copilot-compose form-stack" onSubmit={(event) => { event.preventDefault(); void ask(question); }}>
        <label>Ask about this workspace<textarea value={question} rows={2} maxLength={900}
          onChange={(event) => setQuestion(event.target.value)} required /></label>
        <button className="primary" disabled={busy || restoring || !question.trim()}>Send question</button>
      </form>
    </section>
    {!embedded && <section className="panel padded stack" aria-label="Evidence library">
      <h2>Evidence library</h2>
      <form className="filters" onSubmit={search}>
        <select value={collection} aria-label="Document collection" onChange={(event) => setCollection(event.target.value)}>
          {alert && user.role_code !== "qa" && <option value="customer">Customer evidence</option>}
          <option value="policy">Internal policies</option>
        </select>
        <input aria-label="Search documents" placeholder="Search by document content" value={docQuery} maxLength={160}
          onChange={(event) => setDocQuery(event.target.value)} />
        <button className="secondary">Search documents</button>
      </form>
      {docs?.length === 0 && <Empty>No authorised documents matched.</Empty>}
      {docs && <ul className="document-list">{docs.map((doc) => <li key={doc.id + doc.page}>
        <button className="link" onClick={() => setSelected(doc)}>{doc.title} · p.{doc.page}</button>
        <small className="muted"> {doc.id} · {doc.status}</small>
        <button className="citation" disabled={busy || restoring} onClick={() => void ask(`Summarise ${doc.id}`)}>Summarise</button>
      </li>)}</ul>}
    </section>}
    {selected && <DocumentViewer key={selected.id + selected.page} selection={selected} alert={alert} onClose={() => setSelected(null)} />}
  </div>;
}

type ModelCall = {
  id: string; agent: string; stage: string; provider: string; model: string; mode: string; status: string; http_class: string | null;
  http_status?: number | null; validation_detail?: string | null; provider_limits?: string | null;
  latency_ms: number | null; input_tokens: number | null; output_tokens: number | null; thinking_tokens: number | null;
  cached_tokens: number | null; total_tokens: number | null; estimate_micro: number | null; reserved: number;
  price_version: string; alias: string | null; fallback_of: string | null; finish_reason?: string | null; issue_refs: string | null;
};
type Task = {
  id: string; actor: string; role: string; session_ref: string; thread: string; config: number; mode: string; status: string; at: string;
  contract_digest: string | null; guardrail: string | null;
  calls: ModelCall[]; tools: { id: string; name: string; permission: string; retrieval: string; status: string; latency_ms: number; metadata: string | null }[];
  actions: { outcome: string; status: string }[];
};
type BudgetPolicy = {
  mode: string; free_tier_declared: boolean; free_tier_confirmed: boolean; free_tier_status: string; daily_caps_disabled: boolean;
  daily_call_limit: number | null; daily_budget_micro: number | null; today_calls: number; today_reserved_micro: number;
  remaining_calls: number | null; remaining_budget_micro: number | null; today_estimated_micro: number | null;
  actual_billed_usd: string | null; rate_limit_events: number; failed_requests: number; critic_calls: number;
  provider_limits: { provider: string; model: string; http_status: number | null; at: string; headers: Record<string, string> } | null;
  confirmed_tier: { tier: string; limit_requests: number | null; limit_tokens: number | null; confirmed: number; at: string } | null;
  per_task_limits: { max_calls: number; max_total_calls: number; max_tools: number; max_rounds: number; timeout_seconds: number; workflow_timeout_seconds: number; input_bytes: number };
};
type TelemetrySummary = {
  tasks: number; verified_tasks: number; fallback_tasks: number; local_tasks: number; refused_tasks: number;
  requests: number; live_requests: number; mock_requests: number; succeeded: number; accepted: number; critic_flags: number;
  failed: number; validation_failures: number; rate_limits: number; avg_latency_ms: number | null;
  input_tokens: number | null; output_tokens: number | null; thinking_tokens: number | null; cached_tokens: number | null;
  known_total_tokens: number | null; unknown_usage_calls: number; estimated_micro: number | null; unknown_cost_calls: number;
  actual_billed_usd: string | null;
};
type AgentBreakdown = {
  agent: string; requests: number; succeeded: number; failed: number; validation_failures: number; rate_limits: number;
  avg_latency_ms: number | null; input_tokens: number | null; output_tokens: number | null; thinking_tokens: number | null;
  cached_tokens: number | null; known_total_tokens: number | null; estimated_micro: number | null; unknown_cost_calls: number;
  actual_billed_usd: string | null;
};
type AgentLedger = { agents: string[]; tasks: Task[]; summary?: TelemetrySummary; by_agent?: AgentBreakdown[]; budget_policy?: BudgetPolicy; methodology?: string };
const money = (micro: number) => `$${(micro / 1_000_000).toFixed(6)}`;
const countText = (value: number | null | undefined) => (value === null || value === undefined ? "Unknown" : value.toLocaleString("en-US"));

export function AgentTelemetry() {
  const [data, setData] = useState<AgentLedger | null>(null);
  const [agent, setAgent] = useState("");
  const [params, setParams] = useState("");
  const [selectedCall, setSelectedCall] = useState("");
  const [task, setTask] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    const filters = new URLSearchParams(params);
    if (agent) filters.set("agent", agent);
    api<AgentLedger>(`/investigation/telemetry?${filters}`).then((result) => { if (active) { setData(result); setError(""); } })
      .catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [agent, params]);
  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = new URLSearchParams();
    for (const [key, value] of new FormData(event.currentTarget)) if (value) next.set(key, String(value));
    setTask(""); setParams(next.toString());
  }
  const selection = data?.tasks.find((entry) => entry.id === task);
  const attempt = selection?.calls.find((call)=>call.id===selectedCall);
  const policy = data?.budget_policy;
  const summary = data?.summary;
  const byAgent = data?.by_agent ?? [];
  const headers = policy?.provider_limits?.headers;
  return <section className="panel padded stack" aria-label="Agent drill-down">
    <div className="section-title"><h2>Agent Owner Observability</h2><Badge tone="cyan">Recorded workspace activity</Badge></div>
    {summary && <Stats cards={[
      { label: "Total model requests", value: countText(summary.requests), hint: `${summary.live_requests} live · ${summary.mock_requests} mock` },
      { label: "Succeeded / failed", value: `${summary.succeeded} / ${summary.failed}`, hint: `${summary.accepted} accepted · ${summary.critic_flags} Critic flag`, tone: summary.failed ? "amber-text" : "mint-text" },
      { label: "Input / output tokens", value: `${countText(summary.input_tokens)} / ${countText(summary.output_tokens)}`, hint: `Thinking: ${countText(summary.thinking_tokens)} · Cached (subset): ${countText(summary.cached_tokens)}` },
      { label: "Known token total", value: countText(summary.known_total_tokens), hint: `${summary.unknown_usage_calls} unknown usage · no double-counting`, tone: "cyan-text" },
      { label: "Estimated commercial cost", value: summary.estimated_micro !== null ? money(summary.estimated_micro) : "Unknown", hint: `${summary.unknown_cost_calls} unknown cost call(s)`, tone: "cyan-text" },
      { label: "Actual billed expenditure", value: summary.actual_billed_usd ?? "Unreported", hint: "Provider API does not report billing" },
      { label: "Average latency", value: summary.avg_latency_ms !== null ? `${summary.avg_latency_ms} ms` : "—", hint: "Across requests with recorded timing" },
      { label: "Validation / fallbacks", value: `${summary.validation_failures} / ${summary.fallback_tasks}`, hint: `${summary.rate_limits} rate limits · ${summary.tasks} total tasks`, tone: summary.validation_failures || summary.fallback_tasks ? "amber-text" : undefined },
    ]} />}
    {policy && <section className="context-box stack" aria-label="Demonstration budget policy">
      <p><strong>Budget policy:</strong> {policy.daily_caps_disabled
        ? "Free-tier demo · local daily demo cap disabled (declared free tier; Groq headers match 1000 RPD / 8000 TPM limits — not definitive billing proof)"
        : policy.free_tier_status === "declared_unconfirmed"
          ? `Free-tier declared (unconfirmed) · local daily caps retained (${policy.remaining_calls ?? 0}/${policy.daily_call_limit ?? 0} calls, ${money(policy.remaining_budget_micro ?? 0)} remaining)`
          : `Capped local demonstration · ${policy.remaining_calls ?? 0}/${policy.daily_call_limit ?? 0} calls remaining · ${money(policy.remaining_budget_micro ?? 0)} remaining`}
      </p>
      <p className="muted">Today UTC: {policy.today_calls} daily reserved calls · {policy.today_estimated_micro !== null ? `${money(policy.today_estimated_micro)} estimated commercial-equivalent` : "no commercial estimate"} · Actual billed expenditure: {policy.actual_billed_usd ?? "Unreported by provider"} · {policy.critic_calls} Critic checks · {policy.failed_requests} failed requests · {policy.rate_limit_events} rate-limit events.</p>
      <p className="muted">Per-task bounds: {policy.per_task_limits.max_calls} normal calls ({policy.per_task_limits.max_total_calls} max), {policy.per_task_limits.max_tools} tools, {policy.per_task_limits.max_rounds} rounds, {policy.per_task_limits.workflow_timeout_seconds}s deadline.{headers ? ` Latest Groq limits: ${headers["x-ratelimit-remaining-requests"] ?? "?"}/${headers["x-ratelimit-limit-requests"] ?? "?"} reqs (${headers["x-ratelimit-reset-requests"] ?? "—"}), ${headers["x-ratelimit-remaining-tokens"] ?? "?"}/${headers["x-ratelimit-limit-tokens"] ?? "?"} tokens (${headers["x-ratelimit-reset-tokens"] ?? "—"}).` : ""}</p>
    </section>}
    {byAgent.length > 0 && <section className="stack" aria-label="Agent usage and cost breakdown">
      <h3>Agent-level usage &amp; cost breakdown</h3>
      <div className="table-scroll"><table>
        <thead><tr><th>Agent</th><th>Requests (ok / fail)</th><th>Avg latency</th><th>Input / output / thinking / known total</th><th>Cached (subset)</th><th>Estimated USD</th><th>Actual billed</th><th>Validation / 429</th></tr></thead>
        <tbody>{byAgent.map((row) => <tr key={row.agent}>
          <td><strong>{row.agent}</strong></td>
          <td className="mono">{row.requests} ({row.succeeded} / {row.failed})</td>
          <td className="mono">{row.avg_latency_ms !== null ? `${row.avg_latency_ms} ms` : "—"}</td>
          <td className="mono">{[row.input_tokens, row.output_tokens, row.thinking_tokens, row.known_total_tokens].map((v) => countText(v)).join(" / ")}</td>
          <td className="mono">{countText(row.cached_tokens)}</td>
          <td className="mono">{row.estimated_micro !== null ? money(row.estimated_micro) : "Unknown"}{row.unknown_cost_calls > 0 && <small> ({row.unknown_cost_calls} unknown)</small>}</td>
          <td className="mono">{row.actual_billed_usd ?? "Unreported"}</td>
          <td className="mono">{row.validation_failures} / {row.rate_limits}</td>
        </tr>)}</tbody>
      </table></div>
      {data?.methodology && <p className="muted">{data.methodology}</p>}
    </section>}
    <div className="agent-cards">
      {["All agents", ...(data?.agents ?? [])].map((name, index) => <button
        key={name} className="secondary" aria-pressed={(index ? name : "") === agent}
        onClick={() => { setAgent(index ? name : ""); setTask(""); }}>{name}</button>)}
    </div>
    <form className="filters" onSubmit={filter}>
      {[["since", "From"], ["until", "To"], ["mode", "Mode"], ["provider", "Provider"], ["model", "Model"],
        ["employee", "Employee"], ["role", "Role"], ["version", "Config version"], ["task_type", "Call stage"],
        ["tool", "Tool"], ["outcome", "Outcome"]].map(([key, label]) =>
        <input key={key} name={key} aria-label={label} placeholder={label}
          type={["since", "until"].includes(key) ? "date" : key === "version" ? "number" : "text"} />)}
      <button className="secondary">Filter workspace activity</button>
    </form>
    <ErrorMessage message={error} />
    <p className="muted">Role cards filter tasks by the employee who started them. Each request is attributed to one logical agent in its trace.</p>
    {data && !data.tasks.length && <Empty>No workspace tasks match these filters.</Empty>}
    {!!data?.tasks.length && <div className="table-scroll"><table>
      <thead><tr><th>Employee / session</th><th>Conversation / task</th><th>Outcome</th><th>Trace</th></tr></thead>
      <tbody>{data.tasks.map((entry) => <tr key={entry.id}>
        <td>{entry.actor}<small>{entry.session_ref} · {entry.role}</small></td>
        <td>{entry.thread.slice(0, 12)}<small>{entry.id.slice(0, 12)} · {formatTime(entry.at)}</small></td>
        <td>{readable(entry.status)}<small>{entry.mode} · v{entry.config}</small></td>
        <td><button className="link" onClick={() => {setTask(entry.id);setSelectedCall("");}}>Inspect task</button>
          <small>{entry.calls.length} requests · {entry.tools.length} tools</small></td>
      </tr>)}</tbody>
    </table></div>}
    {selection && <section className="stack" aria-label="Selected task trace">
      <h3>Task {selection.id.slice(0, 12)}</h3>
      {selection.guardrail&&<p className="notice warning">Guardrail · {readable(selection.guardrail)}</p>}
      {selection.contract_digest && <p className="muted mono" title={selection.contract_digest}>Contract {selection.contract_digest.slice(0, 16)}</p>}
      <div className="table-scroll"><table><thead><tr><th>Request / model</th><th>Outcome</th>
        <th>Input / output / thinking / cached / total tokens</th><th>Cost</th></tr></thead>
        <tbody>{selection.calls.map((call) => <tr key={call.id}>
          <td><button className="link" aria-pressed={selectedCall===call.id} onClick={()=>setSelectedCall(call.id)}>{call.stage} · {call.agent}</button><small>{call.id.slice(0, 12)} · {call.provider} · {call.model}</small>
            {call.alias && <small>{call.alias} credential alias</small>}{call.fallback_of && <small>Fallback for {call.fallback_of.slice(0, 12)}</small>}</td>
          <td>{readable(call.status)}<small>{[call.http_status ? `HTTP ${call.http_status}` : call.http_class, call.validation_detail, call.finish_reason].filter(Boolean).join(" · ")} · {call.latency_ms ?? "Unknown"} ms</small></td>
          <td>{[call.input_tokens, call.output_tokens, call.thinking_tokens, call.cached_tokens, call.total_tokens].map((n) => n ?? "Unknown").join(" / ")}</td>
          <td>{call.mode === "mock" ? "Mock · no model charge" : call.estimate_micro === null ? "Unknown" : money(call.estimate_micro) + " est."}
            <small>{money(call.reserved)} reserved · pricing {call.price_version}</small></td>
        </tr>)}</tbody></table></div>
      {attempt&&<p className="panel padded">{attempt.mode==="mock"?"Mock stage":"Provider attempt"} · {attempt.id.slice(0,12)}
        {attempt.issue_refs&&` · Critic issue references ${JSON.parse(attempt.issue_refs).join(", ") || "none"}`}</p>}
      <details><summary>Tool execution · {selection.tools.length}</summary><ul>{selection.tools.map((tool) => {
        const meta = tool.metadata ? JSON.parse(tool.metadata) as {round:number;references:{ref:string;version:number;page:number}[]} : null;
        return <li key={tool.id}>{readable(tool.name)} · {tool.permission} · {tool.retrieval} · {tool.latency_ms} ms
          {meta&&<small> · Round {meta.round}{meta.references.length>0&&` · ${meta.references.map(ref=>`${ref.ref} v${ref.version} p.${ref.page}`).join(", ")}`}</small>}</li>;
      })}</ul></details>
      {selection.actions.map((action, index) => <p key={index}>{readable(action.outcome)} · {readable(action.status)}</p>)}
    </section>}
  </section>;
}
