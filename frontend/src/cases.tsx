import { DocumentViewer, Investigation } from "./investigation";
import type { DocumentRef } from "./investigation";
import { AccountTransactions, EvidenceDocuments, RelatedAccounts } from "./case-data";
import type { CaseAccounts } from "./case-data";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, filterAlerts, formatINR, formatTime, readable, valueText } from "./api";
import type { Alert, Fact, Gap, History, Pack, SavedPack, Session, Source, Transaction } from "./api";
import { Badge, Empty, ErrorMessage, PageTitle, Stats, Status } from "./components";

const statusOptions = [
  ["", "All review states"], ["assigned", "Assigned"], ["close", "Simulated close"], ["escalate", "Escalated"],
];
const caseTitles: Record<string, string> = {
  l1: "Assigned Alert Queue", l2: "L2 Handover", qa: "Quality & Audit", cco: "Entitled Case Replay",
};
const caseDescriptions: Record<string, string> = {
  l1: "Open an assigned alert to inspect its evidence and record a simulated review.",
  l2: "Review the exact evidence and rationale saved at L1 escalation.",
  qa: "Replay entitled L1 reviews and record simulated quality findings.",
  cco: "Review the historical evidence pack for cases with an explicit Compliance entitlement.",
};

export function CaseQueue({ user, onOpen, page }: {
  user: Session; onOpen: (id: string) => void; page: string;
}) {
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");

  useEffect(() => {
    let ignore = false;
    api<Alert[]>("/alerts").then((data) => { if (!ignore) setAlerts(data); })
      .catch((err: Error) => { if (!ignore) setError(err.message); });
    return () => { ignore = true; };
  }, []);

  if (page === "guidelines") return <>
    <PageTitle section="Investigation" title="AI Usage Guidelines">Guidance for reviewing synthetic AML evidence.</PageTitle>
    <section className="panel padded guidelines">
      <h2>Review the cited evidence</h2>
      <p>Open each relevant source and verify its version, cutoff, linkage and completeness. Treat conflicts and unknowns as review limitations.</p>
      <h2>Generate only when useful</h2>
      <p>The Copilot receives masked evidence and source references. The Critic checks selected answers before they are shown. Live generation can incur usage charges.</p>
      <h2>Confirm your own disposition</h2>
      <p>Acknowledge the pack you viewed and record your reasoning. Close and escalate are local simulations. You can review with deterministic evidence whenever AI is unavailable.</p>
    </section>
  </>;

  const items = (alerts ?? []).filter((row) => page !== "history" || row.status !== "assigned");
  const filtered = filterAlerts(items, query, status);
  const main = user.role_code === "l1";
  const title = page === "overview" ? "My Overview" : page === "history" ? "My Review History" : page === "packs" ? "Evidence Packs" : caseTitles[user.role_code];

  return <>
    <PageTitle section={main ? "Investigation" : "Review & replay"} title={title}
      right={user.team && <Badge tone="cyan">{user.team === "south" ? "South Team" : "North Team"}</Badge>}>
      {page === "history" ? "Replay the packs and decisions saved in your reviews." : caseDescriptions[user.role_code]}
    </PageTitle>
    {main && page !== "history" && <Stats cards={[
      { label: "Assigned portfolio", value: alerts?.length ?? "—", hint: "Alerts in your scope" },
      { label: "Awaiting review", value: alerts ? alerts.filter((r) => r.status === "assigned").length : "—", hint: "Open synthetic alerts", tone: "cyan-text" },
      { label: "Evidence gaps", value: alerts ? alerts.filter((r) => r.gaps > 0).length : "—", hint: "Alerts with flagged evidence", tone: "amber-text" },
      { label: "Reviewed", value: alerts ? alerts.filter((r) => r.status !== "assigned").length : "—", hint: "Human decisions recorded", tone: "mint-text" },
    ]} />}
    <ErrorMessage message={error} />
    {page !== "overview" && <section className="panel queue-panel">
      <div className="panel-heading"><h2>{main ? "Alert ledger" : "Entitled alerts"}</h2><span className="mono muted">{alerts ? `${filtered.length} / ${items.length}` : "—"}</span></div>
      <div className="filters">
        <label className="search-field"><span aria-hidden="true">⌕</span><input aria-label="Search alerts" placeholder="Search customer, alert or rule" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
        <select aria-label="Review status" value={status} onChange={(e) => setStatus(e.target.value)}>
          {(user.role_code === "qa" ? [["","All review states"],["qa_pending","QA pending"],["qa_completed","QA completed"]] : statusOptions)
            .map(([value, label]) => <option value={value} key={value}>{label}</option>)}
        </select>
      </div>
      {!alerts ? <Empty>{error ? "The alert ledger is unavailable." : "Loading alerts…"}</Empty> :
        filtered.length === 0 ? <Empty>{query || status ? "No alerts match these filters." : "No alerts in this workspace yet."}</Empty> :
        <div className="table-scroll"><table><thead><tr>
          <th>Alert reference</th><th>Customer</th><th>Vendor rule</th><th>Age</th><th>Review state</th><th>Gaps</th><th>Pack status</th><th><span className="sr-only">Open alert</span></th>
        </tr></thead><tbody>
          {filtered.map((row) => <tr key={row.id}>
            <td><button className="link mono" onClick={() => onOpen(row.id)}>{row.id}</button></td>
            <td><strong>{row.name}</strong><small className="mono">{row.customer}</small></td><td>{row.trigger}</td>
            <td className={row.age > 30 ? "mono amber-text" : "mono"}>{row.age}d</td>
            <td><Status value={row.qa_status ?? row.status} />{row.synthetic_fixture && <small>Synthetic fixture</small>}</td>
            <td>{row.gaps ? <Badge tone="amber">{row.gaps} flagged</Badge> : <span className="muted">None</span>}</td>
            <td><Status value={row.pack_status} /></td>
            <td><button className="open-row" aria-label={`Open ${row.id}`} onClick={() => onOpen(row.id)}>↗</button></td>
          </tr>)}
        </tbody></table></div>}
    </section>}
  </>;
}

export function PackLibrary({ onOpen }: { onOpen: (alert: string, pack: string) => void }) {
  const [packs, setPacks] = useState<SavedPack[] | null>(null);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<SavedPack[]>("/evidence-packs").then((result) => { if (active) setPacks(result); })
      .catch((err: Error) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, []);
  const items = packs?.filter((pack) => !filter || pack.status === filter);
  return <>
    <PageTitle section="Investigation" title="Evidence Packs">Replay saved packs previously served to your identity.</PageTitle>
    <ErrorMessage message={error} />
    <section className="panel padded">
      <label>Pack state <select value={filter} onChange={(event) => setFilter(event.target.value)}>
        <option value="">All</option><option value="accepted">AI validated</option><option value="deterministic">Deterministic</option>
        <option value="fallback">Fallback</option>
      </select></label>
      {items?.length ? <div className="table-scroll"><table><thead><tr><th>Alert</th><th>Customer</th><th>Status</th><th>Saved</th></tr></thead>
        <tbody>{items.map((pack) => <tr key={pack.id}><td><button className="link" onClick={() => onOpen(pack.alert, pack.id)}>
          {pack.alert}</button></td><td>{pack.customer}</td><td><Status value={pack.status} /></td><td>{formatTime(pack.at)}</td></tr>)}</tbody></table></div>
        : <Empty>{packs ? "No saved packs match this filter." : "Loading packs…"}</Empty>}
    </section>
  </>;
}

function Sources({ refs, onSource }: { refs: string[]; onSource: (ref: string) => void }) {
  return <span className="citations">{refs.map((ref) => <button key={ref} className="citation" onClick={() => onSource(ref)}>{ref}</button>)}</span>;
}

function FactList({ facts, onSource }: { facts: Fact[]; onSource: (ref: string) => void }) {
  return <dl className="fact-list">{facts.map((fact) => <div key={fact.id}>
    <dt>{fact.label}</dt><dd>{valueText(fact)} <Sources refs={fact.source_ids} onSource={onSource} /></dd>
  </div>)}</dl>;
}

function GapList({ gaps, onSource }: { gaps: Gap[]; onSource: (ref: string) => void }) {
  return gaps.length ? <ul className="gap-list">{gaps.map((gap) => <li key={gap.id}>
    {gap.label} <Sources refs={gap.source_ids} onSource={onSource} />
  </li>)}</ul> : <p className="muted">No gaps flagged by evidence assembly.</p>;
}

function SourceDetails({ source }: { source: Source }) {
  return <>
    <div className="muted mono source-time">Version {source.version} · As of {formatTime(source.as_of)}</div>
    {Object.entries(source.detail).map(([key, value]) => key === "records" ?
      <div className="table-scroll" key={key}><table><thead><tr><th>Transaction</th><th>Timestamp</th><th>Direction</th><th>INR</th><th>Channel</th></tr></thead>
        <tbody>{(value as Transaction[]).map((tx, i) => <tr key={i}>
          <td>{tx.id ?? "—"}</td><td className="mono">{formatTime(tx.at)}</td><td>{readable(tx.direction)}</td><td className="mono">{formatINR(tx.amount)}</td><td>{tx.channel}</td>
        </tr>)}</tbody></table></div> :
      <div className="source-detail" key={key}><span>{readable(key)}</span> <strong>{Array.isArray(value) ? value.join(", ") || "None" : value}</strong></div>)}
  </>;
}

const evidenceTabs = ["Overview", "Customer Profile", "Transactions", "Documents", "Related Accounts", "Evidence Gaps", "History"] as const;
type EvidenceTab = typeof evidenceTabs[number];

export function EvidenceWorkspace({ user, alert, initialPack, onBack }: {
  user: Session; alert: string; initialPack?: string | null; onBack: () => void;
}) {
  const [pack, setPack] = useState<Pack | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [caseAccounts, setCaseAccounts] = useState<CaseAccounts>();
  const [selectedSource, setSelectedSource] = useState<Source>();
  const [pdf, setPdf] = useState<DocumentRef>();
  const [error, setError] = useState("");
  const [accountError, setAccountError] = useState("");
  const [busy, setBusy] = useState("");
  const [viewed, setViewed] = useState(false);
  const [rationale, setRationale] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [note,setNote] = useState("");
  const [noteStatus,setNoteStatus] = useState("");
  const [outcome, setOutcome] = useState("");
  const [replay, setReplay] = useState(initialPack ?? null);
  const [tab, setTab] = useState<EvidenceTab>("Overview");
  const [mobileCopilot, setMobileCopilot] = useState(false);
  const modal = useRef<HTMLDialogElement>(null);
  const reviewDialog = useRef<HTMLDialogElement>(null);
  const reviewButton = useRef<HTMLButtonElement>(null);
  const evidenceRegion = useRef<HTMLElement>(null);
  const supplement = user.role_code === "l1" || user.role_code === "l2";
  const canChat = supplement || user.role_code === "qa";

  useEffect(() => {
    let active = true;
    const path = replay ? `/alerts/${alert}/packs/${replay}` : `/alerts/${alert}/evidence`;
    Promise.all([api<Pack>(path), api<History>(`/alerts/${alert}/history`)]).then(([current, saved]) => {
      if (active) { setPack(current); setHistory(saved); }
    }).catch((err: Error) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [alert, replay]);
  useEffect(() => {
    if (!supplement) return;
    let active = true;
    api<{note:string}>(`/investigation/notes/${alert}`).then((result)=>{ if(active) setNote(result.note); })
      .catch((err:Error)=>{ if(active) setNoteStatus(err.message); });
    api<CaseAccounts>(`/investigation/accounts/${alert}`).then((data) => {
      if (active) setCaseAccounts(data);
    }).catch((err: Error) => { if (active) setAccountError(err.message); });
    return () => { active = false; };
  }, [alert,supplement]);
  useEffect(() => { if ((pdf || selectedSource) && !modal.current?.open) modal.current?.showModal(); }, [pdf,selectedSource]);

  function openSource(ref: string, citedPack?:string) {
    function show(source?:Source) {
      if (source) {setPdf(undefined);setSelectedSource(source);}
    }
    if (citedPack && citedPack!==pack?.id) {
      void api<Pack>(`/alerts/${alert}/packs/${citedPack}`)
        .then(archived=>show(archived.evidence.sources.find(entry=>entry.id===ref)))
        .catch((e:Error)=>setError(e.message));
      return;
    }
    show(pack?.evidence.sources.find((entry) => entry.id === ref));
  }
  function openPdf(doc: DocumentRef) {
    setSelectedSource(undefined);
    setPdf(doc);
  }
  function closeViewer() {
    modal.current?.close();
  }
  function chooseTab(value: EvidenceTab) {
    setMobileCopilot(false);
    setTab(value);
    evidenceRegion.current?.scrollTo(0,0);
  }

  async function act(action: string, body: object) {
    setBusy(action); setError("");
    try {
      if (action === "summary") {
        setPack(await api<Pack>(`/alerts/${alert}/summary`, { csrf:user.csrf,body }));
        setViewed(false); setConfirmed(false);
      } else {
        await api(`/alerts/${alert}/${action}`, { csrf:user.csrf,body });
        if (action === "viewed") setViewed(true);
        else { reviewDialog.current?.close(); setConfirmed(false); }
      }
      setHistory(await api<History>(`/alerts/${alert}/history`));
    } catch(err) {setError((err as Error).message);}
    finally{setBusy("");}
  }

  async function savePrivateNote(event: FormEvent) {
    event.preventDefault();
    try {
      await api(`/investigation/notes/${alert}`,{csrf:user.csrf,body:{note}});
      setNoteStatus("Private note saved");
    } catch(err) { setNoteStatus((err as Error).message); }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!pack || !confirmed) return;
    const body = {pack:pack.id,outcome,rationale};
    void act(user.role_code === "qa" ? "finding" : "review", {...body, confirmed:true});
  }

  if (!pack) return <section><button className="link back" onClick={onBack}>← Back to alerts</button>
    <ErrorMessage message={error}/>{!error&&<Empty>Loading case evidence…</Empty>}</section>;

  const evidence = pack.evidence;
  const trigger = evidence.case.trigger_details;
  const profile = evidence.case.profile;
  const saved = history?.review;
  const isQa = user.role_code === "qa";
  const editable = user.role_code === "l1" && !saved && !replay || isQa && !!saved && !history?.finding && !replay;
  const windowStart = evidence.facts.find((fact) => fact.kind==="window_start");
  const windowEnd = evidence.facts.find((fact) => fact.kind==="window_end");
  const primary = caseAccounts?.accounts.find((account)=>account.kind==="Primary")?.id;
  const txSource = evidence.sources.find((source)=>source.id==="SRC-T01");
  const tabs = evidenceTabs.filter((entry)=>supplement || !["Documents","Related Accounts"].includes(entry));
  const show = (value: string | undefined | null) => !value ? "Unknown" :
    trigger?.unit === "INR" ? formatINR(value) : `${value} ${trigger?.unit ?? ""}`;

  const reviewedEvidence = <><h2>Original reviewed evidence</h2><FactList facts={evidence.facts.filter(f=>
    ["vendor_trigger","trigger_observed","trigger_threshold","credits","debits","count","country","kyc_state","links"].includes(f.kind))}
    onSource={openSource}/><h3>Discrepancies and omissions</h3><GapList gaps={evidence.gaps} onSource={openSource}/></>;

  return <div className="case-desk">
    <header className="case-heading">
      <button className="link back" onClick={onBack}>← Back to alerts</button>
      <div className="case-heading-row">
        <div><p className="eyebrow">{isQa?"Historical quality review":user.role_code==="l2"?"Investigation handover":"Investigation workspace"}</p>
          <h1>{alert} <span>{evidence.case.name}</span></h1></div>
        <div className="button-row"><Status value={saved?.outcome ?? "assigned"}/><Badge>{replay?"Historical replay":"Synthetic case"}</Badge></div>
      </div>
      <p className="case-context">{evidence.case.trigger} <span aria-hidden="true">·</span> {windowStart?valueText(windowStart):"Unknown"} to {windowEnd?valueText(windowEnd):"Unknown"}</p>
      {replay&&<button className="link" onClick={()=>{setReplay(null);setPack(null);}}>Return to current case</button>}
    </header>
    <ErrorMessage message={error}/>
    <div className="desk-mobile button-row"><button className="secondary" aria-pressed={!mobileCopilot} onClick={()=>setMobileCopilot(false)}>Evidence</button>
      {canChat&&<button className="secondary" aria-pressed={mobileCopilot} onClick={()=>setMobileCopilot(true)}>Copilot</button>}</div>
    <div className={`desk-grid ${!canChat?"desk-evidence-only":""} ${mobileCopilot?"desk-show-copilot":""}`}>
      <section className="desk-evidence panel" aria-label="Case evidence">
        <nav className="desk-tabs" aria-label="Evidence sections">{tabs.map((name)=><button key={name}
          aria-current={name===tab?"page":undefined} onClick={()=>chooseTab(name)}>{name}</button>)}</nav>
        <section className="desk-scroll stack" ref={evidenceRegion} tabIndex={0} aria-label={tab}>
          {tab==="Overview"&&<>
            {saved && (isQa ? <div className="qa-comparison"><section className="panel padded stack"><h2>Original rationale</h2>
              <Status value={saved.outcome}/><p>{saved.rationale}</p><small className="muted">{formatTime(saved.at)}</small></section>
              <section className="panel padded stack">{reviewedEvidence}</section></div>
              : <section className="panel padded stack"><h2>{user.role_code==="l2"?"L1 handover rationale":"Recorded decision"}</h2>
                <Status value={saved.outcome}/><p>{saved.rationale}</p><small className="muted">Original decision · {formatTime(saved.at)}</small>
                <h3>Unresolved evidence</h3><GapList gaps={evidence.gaps} onSource={openSource}/></section>)}
            {!isQa&&<section className="panel padded stack">
              <div className="section-title"><h2>Why was this alert generated?</h2>{trigger?.code&&<Badge tone="cyan">{trigger.code}</Badge>}</div>
              <p>{trigger?.description ?? evidence.case.trigger}</p>
              <dl className="identity-grid"><div><dt>{trigger?.observed_label ?? "Observed activity"}</dt><dd>{show(trigger?.observed)}</dd></div>
                <div><dt>Fictional threshold</dt><dd>{show(trigger?.threshold)}</dd></div>
                <div><dt>Evidence cutoff</dt><dd>{formatTime(evidence.as_of)}</dd></div>
                <div><dt>Triggering postings</dt><dd>{trigger?.transactions.join(", ") || "Unavailable"}</dd></div></dl>
              <Sources refs={trigger?["SRC-R01","SRC-T01"]:["SRC-01"]} onSource={openSource}/>
            </section>}
            {!saved&&<section className="panel padded"><h2>Material gaps</h2><GapList gaps={evidence.gaps} onSource={openSource}/></section>}
          </>}
          {tab==="Customer Profile"&&<section className="panel padded stack"><h2>Customer and KYC</h2>
            <dl className="identity-grid"><div><dt>Name</dt><dd>{evidence.case.name}</dd></div><div><dt>Customer type</dt><dd>{evidence.case.type}</dd></div>
              <div><dt>Account</dt><dd>{evidence.case.account}</dd></div><div><dt>Declared annual income or turnover</dt><dd>{profile?.annual_income?formatINR(profile.annual_income):"Unknown"}</dd></div>
              <div><dt>Opened</dt><dd>{formatTime(profile?.opened_at ?? null)}</dd></div><div><dt>Original profile</dt><dd>{profile?.activity ?? "Unknown"}</dd></div></dl>
            {caseAccounts?.profile&&<p className="muted">Supplementary profile · {caseAccounts.profile.activity} · Declared annual {formatINR((caseAccounts.profile.annual_minor/100).toFixed(2))}</p>}
            {profile?.baseline&&<p>{profile.baseline}</p>}
            <FactList facts={evidence.facts.filter(f=>["country","kyc_state","links"].includes(f.kind))} onSource={openSource}/>
          </section>}
          {tab==="Transactions"&&<>
            <section className="panel padded stack"><h2>Original alert window</h2>
              <FactList facts={evidence.facts.filter(f=>["credits","debits","net","count","channels"].includes(f.kind))} onSource={openSource}/>
              {txSource&&<button className="secondary" onClick={()=>openSource(txSource.id)}>Open original postings</button>}</section>
            <ErrorMessage message={accountError}/>
            {primary&&<AccountTransactions account={primary} alert={alert} onDocument={openPdf}/>}
          </>}
          {tab==="Documents"&&<EvidenceDocuments alert={alert} onDocument={openPdf}/>}
          {tab==="Related Accounts"&&<>
            <section className="panel padded"><h2>Original alert relationships</h2>
              <FactList facts={evidence.facts.filter(f=>f.kind==="links")} onSource={openSource}/>
              <p className="muted">Additional relationships below come from the separately versioned banking register.</p></section>
            <ErrorMessage message={accountError}/><RelatedAccounts alert={alert} data={caseAccounts} onDocument={openPdf}/>
            <EvidenceDocuments alert={alert} onDocument={openPdf} relationshipOnly/>
          </>}
          {tab==="Evidence Gaps"&&<section className="panel padded stack"><h2>Evidence gaps and conflicts</h2>
            <GapList gaps={evidence.gaps} onSource={openSource}/>
            {evidence.sources.filter(s=>s.title==="KYC extract").map(s=><article className="source-row" key={s.id}>
              <span>{String(s.detail.country)} · {String(s.detail.state)}</span><Sources refs={[s.id]} onSource={openSource}/>
            </article>)}</section>}
          {tab==="History"&&<section className="panel padded stack"><h2>Case history</h2>
            {supplement&&<form className="form-stack" onSubmit={savePrivateNote}>
              <label>Private investigation notes<textarea value={note} onChange={e=>setNote(e.target.value)} maxLength={2000} rows={4}/></label>
              <small className="muted">Only you can reopen these notes. Record the final decision rationale separately.</small>
              <div className="button-row"><button className="secondary">Save private notes</button><p role="status">{noteStatus}</p></div>
            </form>}
            {saved&&<p>Human decision · {readable(saved.outcome)} · {formatTime(saved.at)}</p>}
            {history?.finding&&<p>QA finding · {readable(history.finding.outcome)} · {history.finding.rationale}</p>}
            {history?.variants?.map((variant)=><div className="source-row" key={variant.id}><span>{formatTime(variant.at)} <Status value={variant.status}/></span>
              <button className="link" disabled={replay===variant.id} onClick={()=>{setPack(null);setReplay(variant.id);setViewed(false);}}>Replay pack</button></div>)}
            <details><summary>Audit details and saved summaries</summary>
              {history?.events.map((event,i)=><p key={i}>{formatTime(event.at)} · {readable(event.kind)} · {event.actor}</p>)}
              <p className="mono">Pack {pack.id}</p>
              {pack.reason&&<p className="notice warning">{pack.reason==="configuration_unavailable"?"The active configuration requires a current approval.":readable(pack.reason)}</p>}
              {pack.summary&&<FactList facts={pack.summary.observations} onSource={openSource}/>}
              {user.role_code==="l1"&&!saved&&!replay&&<button className="secondary" disabled={!user.ai_available||!!busy}
                onClick={()=>void act("summary",{pack:pack.id})}>Generate evidence summary</button>}
            </details>
          </section>}
        </section>
      </section>
      {canChat&&<aside aria-label="Case Copilot" className="desk-copilot"><Investigation embedded user={user} alert={alert} pack={pack.id}
        onSource={openSource} onDocument={openPdf}
        onDraft={supplement?(draft)=>{setNote(draft);chooseTab("History");}:undefined}
        onDone={()=>void api<History>(`/alerts/${alert}/history`).then(setHistory).catch((err:Error)=>setError(err.message))}/></aside>}
    </div>
    <footer className="desk-review">
      <div><strong>{history?.finding?"QA finding recorded":saved?readable(saved.outcome):"Human decision pending"}</strong>
        <p className="muted">{saved?"Recorded against the reviewed evidence pack.":"Review the evidence before recording your decision."}</p></div>
      {editable&&<button ref={reviewButton} className="primary" onClick={()=>reviewDialog.current?.showModal()}>{isQa?"Record QA finding":"Review and decide"}</button>}
    </footer>
    <dialog ref={modal} className="evidence-drawer" aria-label={pdf?"PDF viewer":"Source details"}
      onClose={()=>{setPdf(undefined);setSelectedSource(undefined);}}>
      {pdf&&<DocumentViewer key={pdf.id+pdf.page} selection={pdf} alert={alert} onClose={closeViewer}/>}
      {selectedSource&&<section className="panel padded stack"><div className="section-title"><h2>{selectedSource.title}</h2>
        <button className="secondary" onClick={closeViewer}>Close source</button></div><SourceDetails source={selectedSource}/></section>}
    </dialog>
    <dialog ref={reviewDialog} className="review-dialog panel padded" aria-label={isQa?"QA finding":"Human review"}
      onClose={()=>reviewButton.current?.focus()}>
      <div className="section-title"><h2>{isQa?"Record QA finding":"Record your decision"}</h2>
        <button className="secondary" type="button" onClick={()=>reviewDialog.current?.close()}>Cancel</button></div>
      <p className="muted">{alert} · {isQa?"Original reviewed evidence":"Current evidence pack"} · Simulation</p>
      <ErrorMessage message={error}/>
      {!isQa&&<button className="secondary" disabled={viewed||!!busy} onClick={()=>void act("viewed",{pack:pack.id})}>
        {viewed?"Pack view acknowledged":"Acknowledge viewed pack"}</button>}
      <form className="form-stack" onSubmit={submit}>
        <label>Outcome<select value={outcome} required onChange={e=>setOutcome(e.target.value)}><option value="">Select an outcome</option>
          {(isQa?["meets_standard","needs_coaching","simulated_reopen",...(saved?.outcome==="close"?["missed_escalation"]:[])]:["close","escalate"])
            .map(key=><option key={key} value={key}>{key==="escalate"?"Simulated escalation":readable(key)}</option>)}</select></label>
        <label>Rationale<textarea value={rationale} onChange={e=>setRationale(e.target.value)} rows={4} minLength={8} maxLength={1500} required/></label>
        <label className="check"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/> I confirm this is my simulated decision.</label>
        <button className="primary" disabled={!outcome||rationale.trim().length<8||!confirmed||!isQa&&!viewed||!!busy}>
          {isQa?"Save QA finding":"Record simulated review"}</button>
      </form>
    </dialog>
  </div>;
}
