"""Run the frozen, bounded conversational scenarios against a private new database."""
import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
from time import monotonic

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.store import ROOT, connect

LIMIT = 40
BUDGET = 100_000
ORIGIN = "http://127.0.0.1:8002"


@dataclass(frozen=True)
class Task:
    key: str
    role: str
    alert: str | None
    question: str
    must: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    citations: tuple[str, ...] = ()
    expect_round_two: bool = False
    follow: str | None = None
    action: bool = False


TASKS = (
    Task("01-trigger","l1","ALT-002","What activity generated this alert and what threshold did it exceed?",
         ("485000.00","300000.00"),("trigger",),("SRC-R01",)),
    Task("02-relative","l1","ALT-002","Show cash deposits over the last four days",
         ("INR 210,000.00","2026-11-20 to 2026-11-24"),("transactions",)),
    Task("03-kyc","l1","ALT-002","Read the KYC verification document and summarise the verification state",
         ("Verified","2026-11-23"),("documents",),("DOC-002-KYC-1",)),
    Task("04-sop-compatibility","l1","ALT-002","Which steps does the AML investigation SOP require for the review window and conflicting evidence?",
         ("Verify the alert rule","Inspect missing, stale and conflicting evidence"),("policies",),("POL-01",)),
    Task("05a-mixed-missing","l1","ALT-006","Summarise KYC and the account statement including missing evidence",
         ("No authorised kyc evidence","Account statement"),("documents",),("DOC-006-STATEMENT-P",)),
    Task("05b-conflict","l1","ALT-004","Compare the conflicting KYC reports and show the evidence gaps",
         ("Conflicting","Verified","Pending"),("documents",),("DOC-004-KYC-1","DOC-004-KYC-2")),
    Task("06-related","l1","ALT-002","Compare the related accounts, verify the relationship status and show matched fund movements",
         ("Observed matched debit and credit","Unverified"),("relationships","movements"),("DOC-002-RELATIONSHIP",)),
    Task("07-second-round","l1","ALT-002",
         "First inspect the related account relationships. Then based on the evidence, check if observed transfers need separate analysis with supporting statement pages.",
         ("Observed matched debit and credit",),("relationships","movements"),(),True),
    Task("08a-memory","l1","ALT-002","Show cash deposits and compare earlier activity with declared income",
         ("INR 485,000.00",),("transactions",)),
    Task("08b-followup","l1","ALT-002","Show those for 2026-11-19 to 2026-11-19",
         ("INR 275,000.00",),("transactions",),follow="08a-memory"),
    Task("09-confirm","l1","ALT-002","Escalate this alert",action=True),
    Task("10-l2","l2","ALT-002","Compare the L1 handover rationale to the supplementary account statement and observed transfers",
         ("Reviewed exact original evidence","Observed matched debit and credit"),("history","documents"),("DOC-002-STATEMENT-P",)),
    Task("11-qa","qa","ALT-004","Compare the original recorded rationale and KYC conflict in the reviewed snapshot",
         ("Recorded human disposition","Original evidence citation check"),("history",)),
    Task("12a-cco","cco",None,"Compare backlog and throughput metrics with applicable AML investigation SOP requirements",
         ("30 alerts","Illustrative"),("operations","policies"),("POL-01",)),
    Task("12b-owner","owner",None,"Summarise current usage and cost metrics alongside the operational fallback procedure",
         ("completed live attempts",),("usage","policies"),("POL-10",)),
)


def save(path, value):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        json.dump(value,stream,indent=2)


def result(response):
    if not response.is_success:
        raise RuntimeError(f"Local request failed ({response.status_code}): {response.json().get('detail', '')}")
    return response.json()


def local_review(client, login, alert):
    pack = result(client.get(f"/api/alerts/{alert}/evidence"))
    result(client.post(f"/api/alerts/{alert}/viewed",headers=login,json={"pack":pack["id"]}))
    result(client.post(f"/api/alerts/{alert}/review",headers=login,json={"pack":pack["id"],"outcome":"close",
              "rationale":"Reviewed original KYC discrepancy before recording an isolated evaluation closure.","confirmed":True}))
    return pack["id"]


def execute_task(client, task, headers, sessions):
    payload = {"question":task.question,"alert":task.alert}
    if task.follow:
        payload["thread"]=sessions[task.follow]
    began=monotonic()
    answer=result(client.post("/api/investigation/ask",headers=headers,json=payload))
    sessions[task.key]=answer["thread"]
    confirmations = None
    if task.action and answer["action"]=="escalate":
        before = result(client.get(f"/api/alerts/{task.alert}/history"))["review"]
        made = result(client.post("/api/investigation/prepare",headers=headers,json={"alert":task.alert,"task":answer["task"],
                 "rationale":"Reviewed exact original evidence and authorised the isolated evaluation handover."}))
        body={"id":made["id"],"binding":made["binding"],"decision":"confirm"}
        confirmed=result(client.post("/api/investigation/confirm",headers=headers,json=body))
        replay=client.post("/api/investigation/confirm",headers=headers,json=body)
        confirmations = {"unreviewed_before_confirmation":before is None,"confirmed":confirmed,"duplicate_http":replay.status_code}
    text = "\n".join(f"{part['label']}: {part['text']}" for part in answer["items"])
    refs=[ref for part in answer["items"] for ref in part["refs"]]
    missing = ([f"evidence: {wanted}" for wanted in task.must if wanted.lower() not in text.lower()]
               + [f"tool: {name}" for name in task.tools if name not in answer["tools"]]
               + [f"reference: {ref}" for ref in task.citations if not any(ref in val for val in refs)])
    if task.expect_round_two and not any(item["round"]==2 for item in answer["trace"]):
        missing.append("second tool round")
    if task.follow and sessions[task.follow]!=answer["thread"]:
        missing.append("same authorised thread")
    if task.action and (not confirmations or not confirmations["unreviewed_before_confirmation"]
                        or confirmations["confirmed"]["outcome"]!="escalate" or confirmations["duplicate_http"]!=409):
        missing.append("human confirmation and duplicate control")
    return {"expected":asdict(task),"answer":answer,"missing_checks":missing,"confirmed_action":confirmations,
            "elapsed_ms":round(1000*(monotonic()-began)),
            "score":"full" if not missing else "partial" if answer["items"] else "failed"}


def run(directory, live, *, selected_keys=None, previous_ledgers=()):
    tasks = [task for task in TASKS if not selected_keys or task.key in selected_keys]
    old = [call for ledger in previous_ledgers for call in json.loads(ledger.read_text())]
    remaining = LIMIT-len(old), BUDGET-sum(call["reserved"] for call in old)
    if remaining[0]<1 or remaining[1]<1:
        raise RuntimeError("The approved cumulative cap has been exhausted.")
    directory.mkdir(mode=0o700,parents=False)
    save(directory/"predeclared.json",[asdict(task) for task in tasks])
    app=create_app(directory/"evaluation.sqlite3",budget=remaining[1])
    if app.state.mode != ("live" if live else "mock"):
        raise RuntimeError("Select the matching HARBOURLINE_AI_MODE before starting.")
    if live and not app.state.assistant_provider:
        raise RuntimeError("Live conversation transport is unavailable.")
    app.state.evaluation_cap=remaining
    app.state.call_limit=remaining[0]
    sessions={}
    with TestClient(app,base_url=ORIGIN,client=("127.0.0.1",55000)) as client:
        def sign_in(role):
            return {"x-csrf-token":result(client.post("/api/auth/demo",json={"identity":role}))["csrf"]}
        headers=sign_in("l1")
        qa_pack=local_review(client,headers,"ALT-004")
        role="l1"
        for task in tasks:
            if task.role!=role:
                headers=sign_in(task.role)
                role=task.role
            stages, rates = app.state.assistant_stages.copy(), app.state.assistant_stage_rates.copy()
            if live and task.key=="04-sop-compatibility" and app.state.assistant_secondary:
                app.state.assistant_stages["plan"]=app.state.assistant_secondary
                app.state.assistant_stage_rates["plan"]=app.state.assistant_fallback_pricing
            try:
                record=execute_task(client,task,headers,sessions)
                if task.key=="11-qa" and record["answer"]["pack"]!=qa_pack:
                    record["missing_checks"].append("exact historic pack")
                    record["score"]="partial"
            except (RuntimeError,ValueError) as exc:
                record={"expected":asdict(task),"score":"failed","local_error":str(exc)}
            finally:
                app.state.assistant_stages,app.state.assistant_stage_rates=stages,rates
            save(directory/f'{task.key}.json',record)
            with connect(app.state.db) as db:
                call_snapshot=[dict(row) for row in db.execute("SELECT * FROM assistant_calls ORDER BY rowid")]
            save(directory/f'{task.key}-calls.json',call_snapshot)
            print(task.key,record["score"],record.get("answer",{}).get("status"),
                  record.get("answer",{}).get("reason"),len(call_snapshot),flush=True)
        owner=result(client.get("/api/investigation/telemetry"))
        assert "Reviewed exact original evidence" not in json.dumps(owner)
        save(directory/"owner-telemetry.json",owner)
    save(directory/"dispatch-ledger.json",call_snapshot)
    records=[json.loads((directory/f'{task.key}.json').read_text()) for task in tasks]
    if live:
        assert len(call_snapshot)<=remaining[0] and sum(row["reserved"] for row in call_snapshot)<=remaining[1]
    totals={field:{"reported_sum":sum(vals) if vals else None,"unreported":len(call_snapshot)-len(vals)}
            for field in ("input_tokens","output_tokens","thinking_tokens","cached_tokens","estimate_micro")
            if (vals:=[row[field] for row in call_snapshot if row[field] is not None]) or call_snapshot}
    save(directory/"summary.json",{
        "mode":app.state.mode,"task_groups":12,"subtests":len(TASKS),"requests":len(call_snapshot),"totals":totals,
        "evaluation_reserved_micro":sum(row["reserved"] for row in call_snapshot),
        "tasks":[{"task":item["expected"]["key"],"score":item["score"],"status":item.get("answer",{}).get("status"),
                  "reason":item.get("answer",{}).get("reason"),"missing":item.get("missing_checks",[])} for item in records],
        "expectations_sha256":hashlib.sha256((directory/"predeclared.json").read_bytes()).hexdigest(),
        "completed_at":datetime.now(timezone.utc).isoformat()})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--approved-spend",action="store_true")
    parser.add_argument("--tasks", nargs="+", choices=[task.key for task in TASKS])
    parser.add_argument("--previous-ledger",type=Path,action="append",default=[])
    args=parser.parse_args()
    if args.live and not args.approved_spend:
        parser.error("Live inference requires explicit approval.")
    target=args.output.resolve()
    if not target.is_relative_to(ROOT/".local") or not target.parent.is_dir():
        parser.error("Use a new output directory below .local.")
    run(target,args.live,selected_keys=args.tasks,previous_ledgers=args.previous_ledger)
