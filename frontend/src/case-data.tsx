import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, formatINR, formatTime } from "./api";
import { Badge, Empty, ErrorMessage } from "./components";
import type { DocumentRef } from "./investigation";

export type CaseAccounts = {
  version: number;
  accounts: { id: string; kind: string }[];
  profile?: { activity: string; kind: string; annual_minor: number };
  relationships: { id: string; kind: string; verification: string; issued: string; provenance: string; account: string | null; access: string }[];
  movements: { reference: string; origin: string; destination: string; posted: string; minor: number; debit: string; credit: string }[];
  external_totals?: { credits: number; debits: number };
  limitation: string | null;
};
type AccountHistory = {
  account: { kind: string; id: string; cutoff: string; opening_minor: number; closing_minor: number };
  totals: { credits: number; debits: number; count: number };
  postings: { id: string; posted: string; direction: string; minor: number; channel: string; narration: string;
    counterparty: string; balance_minor: number; source: string }[];
  recurring: { counterparty: string; count: number; volume: number }[];
  documents: DocumentRef[];
};
const money = (minor: number) => formatINR((minor/100).toFixed(2));

export function EvidenceDocuments({ alert, onDocument, relationshipOnly = false }: { alert: string; onDocument: (r: DocumentRef) => void; relationshipOnly?: boolean }) {
  const [params, setParams] = useState("collection=customer");
  const [data, setData] = useState<DocumentRef[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<DocumentRef[]>(`/investigation/documents?alert=${alert}&${params}${relationshipOnly ? "&kind=relationship" : ""}`).then((docs) => { if (active) { setData(docs); setError(""); } })
      .catch((e: Error) => { if (active) setError(e.message); });
    return () => { active=false; };
  }, [alert,params,relationshipOnly]);
  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setParams(new URLSearchParams(Array.from(new FormData(event.currentTarget)).map(([key,value]) => [key,String(value)])).toString());
  }
  return <section className="panel padded stack">
    <h2>{relationshipOnly?"Relationship verification documents":"Evidence library"}</h2>
    <p className="muted">Supplementary customer PDFs and shared internal policies.</p>
    {!relationshipOnly&&<form className="filters plain" onSubmit={search}>
      <select name="collection" aria-label="Document collection"><option value="customer">Customer evidence</option><option value="policy">Internal policies</option></select>
      <input name="q" aria-label="Search documents" placeholder="Search page content" maxLength={160} />
      <button className="secondary">Search documents</button>
    </form>}
    <ErrorMessage message={error} />
    {data?.length ? <div className="table-scroll"><table><thead><tr><th>Document</th><th>Status</th><th>Issued</th></tr></thead>
      <tbody>{data.map((doc) => <tr key={doc.id+doc.page}>
        <td><button className="link" onClick={() => onDocument(doc)}>{doc.title}</button><small>Version {doc.version} · Page {doc.page}</small></td>
        <td><Badge tone={["Conflicting","Stale","Incomplete","Partial extract"].includes(doc.status) ? "amber" : "neutral"}>{doc.status}</Badge></td><td>{doc.issued}</td>
      </tr>)}</tbody></table></div> : <Empty>{data ? "No matching documents." : "Loading documents…"}</Empty>}
  </section>;
}

export function AccountTransactions({ alert, account, onDocument }: { alert: string; account: string; onDocument: (r: DocumentRef) => void }) {
  const [data,setData] = useState<AccountHistory>();
  const [filters,setFilters] = useState("");
  const [error,setError] = useState("");
  useEffect(() => {
    let active=true;
    api<AccountHistory>(`/investigation/accounts/${alert}/${encodeURIComponent(account)}?${filters}`)
      .then((value) => { if(active) { setData(value); setError(""); } })
      .catch((e: Error) => { if(active) setError(e.message); });
    return () => { active=false; };
  },[alert,account,filters]);
  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFilters(new URLSearchParams(Array.from(new FormData(event.currentTarget))
      .filter(([,value])=>value).map(([key,value])=>[key,String(value)])).toString());
  }
  return <section className="panel padded stack">
    <div className="section-title"><h2>{data?.account.kind ?? "Authorised"} account history</h2><Badge tone="cyan">Supplementary</Badge></div>
    <ErrorMessage message={error} />
    <form onSubmit={filter} className="filters plain ledger-filters">
      <input name="q" aria-label="Search postings" placeholder="Counterparty or narration" maxLength={100}/>
      <label>From <input type="date" name="start" aria-label="Start date" /></label>
      <label>To <input type="date" name="end" aria-label="End date" /></label>
      <select name="channel" aria-label="Channel"><option value="">All channels</option>{["NEFT","RTGS","IMPS","UPI","ATM","Card","Cash","Internal"].map(c=><option key={c}>{c}</option>)}</select>
      <select name="direction" aria-label="Direction"><option value="">Credits and debits</option><option value="credit">Credits</option><option value="debit">Debits</option></select>
      <button className="secondary">Filter postings</button>
    </form>
    {data && <>
      <div className="button-row"><Badge>Opening {money(data.account.opening_minor)}</Badge><Badge>Closing {money(data.account.closing_minor)}</Badge></div>
      <p>{data.totals.count} matching postings · Credits {money(data.totals.credits)} · Debits {money(data.totals.debits)}</p>
      <p className="muted">Evidence cutoff {formatTime(data.account.cutoff)}.</p>
      <div className="table-scroll ledger-scroll"><table><thead><tr><th>Posted</th><th>Channel</th><th>Counterparty</th><th>Credit</th><th>Debit</th><th>Balance</th></tr></thead>
        <tbody>{data.postings.map((item)=><tr key={item.id}><td>{formatTime(item.posted)}<small>{item.id}</small></td>
          <td>{item.channel}</td><td>{item.counterparty}<small>{item.narration}</small></td>
          <td>{item.direction==="credit"?money(item.minor):"—"}</td><td>{item.direction==="debit"?money(item.minor):"—"}</td><td>{money(item.balance_minor)}</td></tr>)}</tbody>
      </table></div>
      {!data.postings.length && <Empty>No matching postings.</Empty>}
      <details><summary>Recurring counterparties</summary><ul>{data.recurring.map(row=><li key={row.counterparty}>{row.counterparty} · {row.count} postings · {money(row.volume)}</li>)}</ul></details>
      <div className="button-row">{data.documents.map(d=><button className="link" key={d.id} onClick={()=>onDocument(d)}>{d.title} PDF</button>)}</div>
    </>}
  </section>;
}

export function RelatedAccounts({ alert, data, onDocument }: { alert: string; data?: CaseAccounts; onDocument:(r:DocumentRef)=>void }) {
  const [account,setAccount]=useState("");
  if (!data) return <Empty>Loading relationship register…</Empty>;
  return <div className="stack">
    <section className="panel padded stack">
      <div className="section-title"><h2>Relationship register</h2><Badge tone="cyan">Supplementary v{data.version}</Badge></div>
      <p className="muted">Relationship evidence and observed transfers are separate. Restricted links show only status and type.</p>
      {data.limitation && <p>{data.limitation}</p>}
      <div className="account-network" aria-label="Account relationship diagram">
        <span className="network-root">Alert account</span><span aria-hidden="true">→</span>
        <div>{data.relationships.map(edge=>edge.account?<button key={edge.id} className="secondary" aria-pressed={account===edge.account}
          onClick={()=>setAccount(edge.account!)}>{edge.kind} · {edge.account.slice(-3)}</button>
          :<span key={edge.id} className="network-restricted">{edge.kind} · Restricted</span>)}</div>
      </div>
      {data.relationships.length?<div className="table-scroll"><table><thead><tr><th>Relationship</th><th>Status</th><th>Source</th><th>Access</th></tr></thead>
        <tbody>{data.relationships.map(edge=><tr key={edge.id}><td>{edge.kind}</td><td>{edge.verification}</td>
          <td>{edge.issued}<small>{edge.provenance}</small></td><td>{edge.account?<button className="link" onClick={()=>setAccount(edge.account!)}>Inspect account</button>:edge.access}</td></tr>)}</tbody></table></div>
        :<p>No supplementary relationships are recorded.</p>}
      {data.external_totals&&<p>External activity across authorised accounts · {money(data.external_totals.credits)} credits · {money(data.external_totals.debits)} debits. Internal transfers excluded.</p>}
      <details><summary>Observed internal fund movements · {data.movements.length}</summary>
        <p className="muted">Chronological matched postings. The record does not establish the source of specific funds.</p>
        <div className="table-scroll"><table><thead><tr><th>Posted</th><th>Reference</th><th>Movement</th><th>Amount</th></tr></thead>
          <tbody>{data.movements.map(m=><tr key={m.reference}><td>{formatTime(m.posted)}</td><td>{m.reference}</td>
            <td>{m.origin} → {m.destination}</td><td>{money(m.minor)}</td></tr>)}</tbody></table></div></details>
    </section>
    {account && <AccountTransactions key={account} account={account} alert={alert} onDocument={onDocument} />}
  </div>;
}
