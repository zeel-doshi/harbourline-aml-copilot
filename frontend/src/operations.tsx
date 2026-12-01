import { AgentTelemetry, Investigation } from "./investigation";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, formatTime, readable } from "./api";
import type { Audit, Session } from "./api";
import { Badge, Empty, ErrorMessage, PageTitle, Stats, Status } from "./components";

type Call = {
  id: number; at: string; run: string; alert: string; actor: string; config: number; model: string; pack: string | null;
  component: string; status: string; latency_ms: number; total_latency_ms: number | null;
  provider: string | null; mode: string; http_class: string | null; finish_reason: string | null;
  credential_alias: "primary" | "secondary" | null; attempt: number;
  price_version: string | null; price_basis: string | null; contract_digest: string | null; issues: { id: string; source_ids: string[]; category?: string }[];
  input_tokens: number | null; output_tokens: number | null;
  thinking_tokens: number | null; total_tokens: number | null; reported_usd: string | null; estimate_micro: number | null;
};
type Totals = { calls: number; input_tokens: number | null; output_tokens: number | null; thinking_tokens: number | null;
  estimate_micro: number | null; reported_usd: string | null; unknown_cost: number };
type Rollup = Totals & { key: string };
type Usage = { calls: Call[]; events: (Audit & { alert: string | null })[]; price_basis: string; price_version: string;
  totals: Totals; alerts: Rollup[]; packs: Rollup[]; completed_runs: number; fallback_runs: number; cache_hits: number };
type Version = { id: number; model: string; digest: string; actor: string; at: string; analyst?: string; critic?: string };
type Evaluation = { id: number; config: number; at: string; passed: number; decision: string | null; reason: string | null; revoked_at?: string; contract_digest?: string;
  results: { basis: string; checks: Record<string, boolean>; model_calls: number };
};
type RuntimeSummary = {
  mode: string; provider: string; model: string | null; contract: string; agents: string[];
  free_tier_declared: boolean; free_tier_confirmed: boolean; free_tier_status: string;
  legacy_pack_model: string; prompt_management: string;
};
type Configs = { active: number; policy: string; choices?: { analyst: string[]; critic: string[] }; versions: Version[]; evaluations: Evaluation[];
  activations: { id: number; config: number; evaluation: number | null; actor: string; reason: string | null; at: string }[];
  active_runtime?: RuntimeSummary;
};
type Metrics = { scope: string; alerts: number; reviewed: number; escalated: number; aged: number; oldest: number | null;
  assisted: number; median_seconds: number | null; interval_samples: number; target_minutes: number;
  qa_sampled: number; qa_reopen: number; qa_closed: number; qa_missed: number; qa_missed_rate: number | null;
  reviews_last_7_days:number; conversation: { turns: number; live_verified: number; mock_verified: number; employees: number };
};
type Controls = { controls: string[]; events?: Audit[]; policy?: string; data_scope?: string; privacy_blocks?: number; basis?: string; privacy_categories?: { detail: string; count: number }[] };

function usd(micros: number) { return `$${(micros / 1_000_000).toFixed(6)}`; }

export function Telemetry() {
  const [data, setData] = useState<Usage | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let ignore = false;
    api<Usage>(`/ops/usage?${query}`).then((value) => {
      if (!ignore) { setData(value); setError(""); }
    }).catch((e: Error) => { if (!ignore) setError(e.message); });
    return () => { ignore = true; };
  }, [query, refresh]);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const params = new URLSearchParams();
    for (const [key, value] of new FormData(event.currentTarget)) if (value) params.set(key, String(value));
    setQuery(params.toString());
    setRefresh((previous) => previous + 1);
  }

  const calls = data?.calls ?? [];
  const estimates = calls.filter((c) => c.reported_usd === null && c.estimate_micro !== null);
  const reported = calls.filter((c) => c.reported_usd !== null);
  const unknown = data?.totals.unknown_cost ?? 0;
  const fallbacks = (data?.events ?? []).filter((event) => event.kind === "fallback").length;

  return <>
    <PageTitle section="Agent operations" title="AI Operations & Telemetry" right={<Badge tone="cyan">Execution metadata</Badge>}>
      Inspect recorded model attempts, costs and fallback events.
    </PageTitle>
    <AgentTelemetry />
    <details className="panel padded legacy-ledger"><summary>Historical evidence-pack execution ledger</summary>
    <Stats cards={[
      { label: "Model attempts", value: data ? calls.length : "—", hint: "Calls matching filters" },
      { label: "Estimated charges", value: estimates.length ? usd(estimates.reduce((sum, c) => sum + (c.estimate_micro ?? 0), 0)) : "—", hint: `${estimates.length} estimated · ${unknown} unknown`, tone: "cyan-text" },
      { label: "Reported charges", value: reported.length ? usd(Math.round(reported.reduce((sum, c) => sum + Number(c.reported_usd), 0) * 1_000_000)) : "—", hint: `${reported.length} with provider charges` },
      { label: "Fallback events", value: data ? fallbacks : "—", hint: data ? `${data.fallback_runs}/${data.completed_runs} finished runs with calls · ${data.cache_hits} cache hits` : undefined, tone: "amber-text" },
    ]} />
    <ErrorMessage message={error} />
    <section className="panel">
      <div className="panel-heading"><h2>Execution Trace Ledger</h2><span className="mono muted">{calls.length} attempts</span></div>
      <form className="filters" onSubmit={apply}>
        <select name="component" aria-label="Model component"><option value="">All components</option><option>analyst</option><option>critic</option></select>
        <select name="mode" aria-label="Execution provenance"><option value="">All modes</option>
          <option value="live">Live</option><option value="mock">Mock</option><option value="legacy">Legacy unknown</option></select>
        <select name="status" aria-label="Call status"><option value="">All call statuses</option>
          {["accepted", "critic_flag", "validation_failure", "material_omission", "timeout", "provider_error", "blocked", "token_limit"].map((value) =>
            <option key={value} value={value}>{readable(value)}</option>)}</select>
        <input name="alert" aria-label="Alert reference" placeholder="ALT-001" pattern="ALT-[0-9]{3}" className="short" />
        <input name="min_latency" aria-label="Minimum latency in milliseconds" type="number" min={0} placeholder="Min ms" className="short" />
        <select name="tokens" aria-label="Token usage"><option value="">All token usage</option><option value="known">Usage reported</option><option value="unknown">Usage incomplete</option></select>
        <select name="cost" aria-label="Cost basis"><option value="">All cost bases</option><option value="estimate">Estimated</option><option value="reported">Reported</option><option value="unknown">Unknown</option></select>
        <label className="check"><input type="checkbox" name="fallback_only" value="true" /> Fallback only</label>
        <button className="secondary">Apply filters</button>
      </form>
      {calls.length === 0 ? <Empty>{data ? "No model attempts match this view." : "Loading recorded telemetry…"}</Empty> : <div className="table-scroll">
        <table><thead><tr><th>Timestamp / trace</th><th>Alert / pack</th><th>Component</th><th>Configuration</th><th>Status</th><th>Latency</th><th>Tokens in / out / thinking / total</th><th>USD / basis</th></tr></thead>
          <tbody>{calls.map((c) => <tr key={c.id}>
            <td className="mono">{formatTime(c.at)}<small title={c.run}>{c.run.slice(0, 12)}</small></td>
            <td className="mono">{c.alert} <small title={c.pack ?? undefined}>{c.pack?.slice(0, 12) ?? "No pack"}</small></td>
            <td>{readable(c.component)}<small>{c.actor.toUpperCase()} · {c.provider ?? "Unknown provider"} · {c.mode}</small>
              {c.credential_alias && <small>{c.credential_alias} credential · attempt {c.attempt}</small>}</td>
            <td>{c.model}<small>Version {c.config} · {c.contract_digest?.slice(0, 12) ?? "Legacy contract"}</small>
              <small title={c.price_basis ?? undefined}>Price basis {c.price_version ?? "Unknown"}</small></td>
            <td><Status value={c.status} /><small>{[c.http_class, c.finish_reason].filter(Boolean).join(" · ")}</small>
              {c.issues.length > 0 && <small>{c.issues.map((issue) => `${issue.id} · ${issue.source_ids.join(", ")}${issue.category ? " · " + readable(issue.category) : ""}`).join(" / ")}</small>}</td>
            <td className="mono">{c.latency_ms} ms<small>Run {c.total_latency_ms ?? "Unknown"}{c.total_latency_ms !== null && " ms"}</small></td>
            <td className="mono">{[c.input_tokens, c.output_tokens, c.thinking_tokens, c.total_tokens].map((v) => v ?? "Unknown").join(" / ")}</td>
            <td className="mono">{c.reported_usd !== null ? `$${c.reported_usd} reported` : c.estimate_micro !== null ? `${usd(c.estimate_micro)} est.` : c.mode === "mock" ? "Mock · no charge" : "Unknown"}</td>
          </tr>)}</tbody></table></div>}
      {data && <p className="panel-foot">Current price basis {data.price_version} · {data.price_basis}</p>}
    </section>
    {data && <section className="panel padded">
      <h2>Cumulative usage</h2><UsageRollup items={[{ key: "Filtered total", ...data.totals }]} />
      <details><summary>Per-alert attribution</summary><UsageRollup items={data.alerts} /></details>
      <details><summary>Per-pack attribution</summary><UsageRollup items={data.packs} /></details>
      <p className="muted">Fallback denominator includes completed generations represented by the selected calls. Request-time fallback events are shown separately.</p>
    </section>}
    <section className="panel padded"><h2>Guardrail & Fallback Events</h2><EventList events={data?.events ?? []} /></section>
    </details>
  </>;
}

function UsageRollup({ items }: { items: Rollup[] }) {
  return <div className="table-scroll"><table><thead><tr><th>Scope</th><th>Calls</th><th>Known tokens in / out / thinking</th>
    <th>Estimated USD</th><th>Reported USD</th><th>Unknown cost calls</th></tr></thead>
    <tbody>{items.map((row) => <tr key={row.key}><td title={row.key}>{row.key.slice(0, 22)}</td><td>{row.calls}</td>
      <td>{[row.input_tokens, row.output_tokens, row.thinking_tokens].map((v) => v ?? "Unknown").join(" / ")}</td>
      <td>{row.estimate_micro === null ? "—" : usd(row.estimate_micro)}</td>
      <td>{row.reported_usd ?? "—"}</td><td>{row.unknown_cost}</td></tr>)}</tbody>
  </table></div>;
}

function EventList({ events }: { events: (Audit & { alert?: string | null })[] }) {
  return events.length ? <ul className="audit-list">{events.map((event, i) =>
    <li key={i}><strong>{readable(event.kind)} {event.alert && <span className="mono cyan-text">{event.alert}</span>}</strong>
      <span className="muted">{formatTime(event.at)}{event.detail && ` · ${readable(event.detail)}`}</span></li>)}</ul>
    : <p className="muted">No recorded events in this view.</p>;
}

export function Configuration({ user }: { user: Session }) {
  const [data, setData] = useState<Configs | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState<number | null>(null);
  const [evaluation, setEvaluation] = useState("");
  const [reason, setReason] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [notice, setNotice] = useState("");
  const risk = user.id === "risk";
  const owner = user.id === "owner";
  const path = risk ? "/oversight" : "/ops/configs";

  useEffect(() => {
    let ignore = false;
    api<Configs>(path).then((next) => { if (!ignore) setData(next); })
      .catch((e: Error) => { if (!ignore) setError(e.message); });
    return () => { ignore = true; };
  }, [path]);

  async function submit(suffix: string, body: object | undefined, message: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await api<{ version?: number }>(`/ops/configs${suffix}`, { csrf: user.csrf, body });
      setData(await api<Configs>(path));
      if (response.version) {
        setVersion(response.version);
        setDrafting(false);
      }
      setReason("");
      setNotice(message);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const selected = data?.versions.find((item) => item.id === (version ?? data.active));
  const evaluations = data?.evaluations.filter((entry) => entry.config === selected?.id) ?? [];
  const selectedEvaluation = evaluations.find((entry) => entry.id === (Number(evaluation) || evaluations[0]?.id));
  const eligible = !!selectedEvaluation?.passed && selectedEvaluation.decision === "approve" && !selectedEvaluation.revoked_at;
  const previous = data?.activations.some((item) => item.config === selected?.id);

  return <>
    <PageTitle section={risk ? "Independent oversight" : owner ? "Agent operations" : "Bank governance"}
      title={risk ? "Model Risk & Evaluation" : "Configuration Governance"}
      right={data && <Badge tone="mint">Pack baseline v{data.active} active</Badge>}>
      {risk ? "Inspect active Copilot runtime metadata, legacy model versions, synthetic checks and Compliance decisions." : "Inspect the active conversational Copilot runtime alongside immutable legacy evidence-pack governance (evaluation, separate Compliance decisions and activation)."}
    </PageTitle>
    <ErrorMessage message={error} />
    {notice && <p className="notice" role="status">{notice}</p>}
    {data && selected && <>
      {data.active_runtime && <section className="panel padded stack">
        <div className="section-title"><h2>Active Conversational Copilot Runtime</h2>
          <Badge tone={data.active_runtime.mode === "live" ? "mint" : "cyan"}>
            {data.active_runtime.provider}{data.active_runtime.model ? ` · ${data.active_runtime.model}` : ""}
          </Badge></div>
        <div className="filters plain">
          <Badge tone="cyan">Mode: {readable(data.active_runtime.mode)}</Badge>
          <Badge>Contract {data.active_runtime.contract}</Badge>
          <Badge tone={data.active_runtime.free_tier_confirmed ? "mint" : "amber"}>
            Free tier: {readable(data.active_runtime.free_tier_status)}
          </Badge>
          <Badge>Legacy pack model: {data.active_runtime.legacy_pack_model}</Badge>
        </div>
        <p className="muted">{data.active_runtime.prompt_management}</p>
        <p className="muted">Logical agents: {data.active_runtime.agents.join(" · ")}</p>
      </section>}
      <section className="panel padded">
        <div className="section-title"><h2>Legacy Evidence-Pack Version Registry</h2>{owner && <button className="secondary" onClick={() => setDrafting(!drafting)}>{drafting ? "Cancel draft" : "New configuration"}</button>}</div>
        <p className="muted">Versions 1..N govern legacy fixed evidence-pack synthesis ({selected.model}) and remain active for immutable versioning, regression checks, separate Compliance approval and rollback.</p>
        <div className="filters plain">
          <label>Version <select aria-label="Version" value={selected.id} onChange={(e) => { setVersion(Number(e.target.value)); setEvaluation(""); setReason(""); }}>
            {data.versions.map((item) => <option key={item.id} value={item.id}>Version {item.id}{item.id === data.active ? " · active" : ""}</option>)}
          </select></label>
          <Badge tone="cyan">{selected.model} (legacy pack)</Badge><Badge>Policy {data.policy}</Badge>
        </div>
        <p className="mono muted wrap">{selected.digest}</p>
        {selected.actor === "bootstrap" && <p className="notice warning">Local demonstration baseline. Independent approval is pending.</p>}
        {!risk && <div className="dual"><div className="context-box"><span className="eyebrow">Analyst task template</span><p>{selected.analyst}</p></div>
          <div className="context-box"><span className="eyebrow">Critic task template</span><p>{selected.critic}</p></div></div>}
        {drafting && <form className="form-stack" key={selected.id} onSubmit={(e) => {
          e.preventDefault(); const fields = new FormData(e.currentTarget);
          void submit("", { analyst: fields.get("analyst"), critic: fields.get("critic") }, "Configuration draft saved.");
        }}>
          {(["analyst", "critic"] as const).map((stage) => <label key={stage}>{readable(stage)} task template
            <select name={stage} defaultValue={selected[stage]} required>
              {data.choices?.[stage].map((item) => <option key={item}>{item}</option>)}
            </select></label>)}
          <button className="primary" disabled={busy}>Save immutable draft</button>
        </form>}
      </section>
      <section className="panel padded">
        <div className="section-title"><h2>Synthetic Regression</h2>
          {owner && <button className="secondary" disabled={busy} onClick={() => {
            setEvaluation(""); void submit(`/${selected.id}/evaluate`, undefined, "Regression results recorded.");
          }}>Run local checks</button>}</div>
        {selectedEvaluation ? <>
          <div className="filters plain"><label>Recorded evaluation <select value={selectedEvaluation.id} onChange={(e) => setEvaluation(e.target.value)}>
            {evaluations.map((e) => <option value={e.id} key={e.id}>#{e.id} · {formatTime(e.at)}</option>)}
          </select></label><Badge tone={selectedEvaluation.passed ? "mint" : "amber"}>{selectedEvaluation.passed ? "Passed" : "Failed"}</Badge>
          <Badge tone={selectedEvaluation.decision === "approve" ? "mint" : "neutral"}>{selectedEvaluation.revoked_at ? "Revoked" : selectedEvaluation.decision ? readable(selectedEvaluation.decision) : "Decision pending"}</Badge></div>
          <p className="muted">{selectedEvaluation.results.basis}</p>
          {selectedEvaluation.contract_digest && <p className="mono muted wrap">Contract {selectedEvaluation.contract_digest}</p>}
          <ul className="audit-list">{Object.entries(selectedEvaluation.results.checks).map(([check, pass]) =>
            <li key={check}><span>{readable(check)}</span><Badge tone={pass ? "mint" : "amber"}>{pass ? "Pass" : "Fail"}</Badge></li>)}</ul>
          {selectedEvaluation.reason && <p className="context-box">{selectedEvaluation.reason}</p>}
          {!risk && ((owner && eligible) || (!owner && (!selectedEvaluation.decision || eligible))) &&
            <div className="form-stack"><label>Decision rationale<textarea rows={2} value={reason} maxLength={1500}
              onChange={(e) => setReason(e.target.value)} /></label>
              <div className="button-row">{owner ?
                <button className="primary" disabled={busy || reason.trim().length < 8} onClick={() => void submit(
                  `/${selected.id}/activate`, { evaluation: selectedEvaluation.id, reason }, "Active configuration updated.")}>
                  {previous ? "Roll back to this version" : "Activate version"}</button> :
                (eligible ? ["revoke"] : ["approve", "reject"]).map((decision) => <button className={decision === "approve" ? "primary" : "secondary"} key={decision}
                  disabled={busy || reason.trim().length < 8 || (decision === "approve" && !selectedEvaluation.passed)}
                  onClick={() => void submit(`/${selected.id}/decision`, { evaluation: selectedEvaluation.id, reason, decision }, "Compliance decision recorded.")}>
                  {readable(decision)} version</button>)}</div>
            </div>}
        </> : <p className="muted">No evaluated results have been recorded for this version.</p>}
      </section>
      <section className="panel padded"><h2>Activation History</h2>
        <ul className="audit-list">{data.activations.map((item) => <li key={item.id}><strong>Version {item.config} · {item.reason ?? "Activation recorded"}</strong>
          <span className="muted">{item.actor} · {formatTime(item.at)}</span></li>)}</ul></section>
    </>}
  </>;
}

export function Management({ user }: { user: Session }) {
  const [data, setData] = useState<Metrics | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let ignore = false;
    api<Metrics>("/metrics").then((next) => { if (!ignore) setData(next); })
      .catch((e: Error) => { if (!ignore) setError(e.message); });
    return () => { ignore = true; };
  }, []);
  return <>
    <PageTitle section="Management & governance" title="Operational Oversight" right={<Badge tone="cyan">{data?.scope ?? user.role}</Badge>}>
      Workload, evidence adoption and human review activity in the synthetic alert ledger.
    </PageTitle>
    <ErrorMessage message={error} />
    {data && <div className={user.role_code==="cco"?"management-copilot":undefined}>
      <div className="stack">
        <Stats cards={[
          {label:"Open workload",value:data.alerts-data.reviewed,hint:`${data.alerts} alerts in scope`},
          {label:"Older than 30 days",value:data.aged,hint:`Oldest open alert · ${data.oldest ?? "Unknown"} days`,tone:"amber-text"},
          {label:"Recorded reviews",value:data.reviewed,hint:`${data.reviews_last_7_days} reviews in last 7 days · ${data.escalated} escalations total`,tone:"mint-text"},
          {label:"QA findings",value:data.qa_sampled,hint:`${data.qa_missed} / ${data.qa_closed} sampled closures flagged`},
        ]}/>
        <section className="panel padded stack"><h2>Investigation assistance</h2>
          <p><strong>{data.conversation.turns}</strong> saved L1 turns from {data.conversation.employees} employee identities.
            {" "}{data.conversation.mock_verified} mock and {data.conversation.live_verified} live turns passed reference checks.</p>
          <p><strong>{data.assisted} / {data.reviewed}</strong> recorded reviews used an accepted legacy evidence summary.</p>
          <p className="muted">Human handling time has not been measured.</p>
        </section>
        <section className="panel padded stack"><h2>Business case assumptions</h2>
          <p>Fictional baseline · 46,000 monthly alerts and 22 minutes per L1 review. Proposed assisted review · 10 minutes.</p>
          <p>At 80% adoption, the scenario yields 7,360 hours of monthly capacity. This is a projection based on the stated assumptions.</p>
          <p className="muted">Local QA · {data.qa_missed_rate===null?"Missed-escalation rate unavailable.":`${(data.qa_missed_rate*100).toFixed(1)}% of sampled closures marked as missed escalations.`}</p>
        </section>
      </div>
      {user.role_code==="cco"&&<Investigation user={user} embedded/>}
    </div>}
  </>;
}

export function Oversight({ user }: { user: Session }) {
  const [data, setData] = useState<Controls | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let ignore = false;
    api<Controls>("/oversight").then((next) => { if (!ignore) setData(next); })
      .catch((e: Error) => { if (!ignore) setError(e.message); });
    return () => { ignore = true; };
  }, []);
  return <>
    <PageTitle section="Independent oversight" title={user.id === "security" ? "InfoSec Control Evidence" : "Privacy & Minimisation"}
      right={<Badge tone="purple">Read-only</Badge>}>
      {user.id === "security" ? "Review enforced access controls and redacted operational events." : "Inspect how the demo minimises evidence sent to external models."}
    </PageTitle>
    <ErrorMessage message={error} />
    {data && <>
      <section className="panel padded"><h2>Control evidence</h2><p className="muted">{data.basis}</p><ul className="audit-list">
        {data.controls.map((control) => <li key={control}><span>{control}</span><Badge>Design description</Badge></li>)}
      </ul></section>
      {data.events && <section className="panel padded"><h2>Redacted Security Events</h2><EventList events={data.events} /></section>}
      {data.policy && <section className="panel padded"><h2>Minimisation Evidence</h2><p>{data.data_scope} · {data.policy}</p><p>{data.privacy_blocks} requests blocked by the privacy guard.</p>
        <ul className="audit-list">{data.privacy_categories?.map((row) =>
          <li key={row.detail}>{readable(row.detail)}<Badge>{row.count}</Badge></li>)}</ul></section>}
    </>}
  </>;
}
