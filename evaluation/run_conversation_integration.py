"""Verify the conversational provider correction in an isolated SQLite database."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.store import ROOT, connect
from evaluation.run_agentic import ORIGIN, Task, execute_task, result, save

LIMIT = 20
BUDGET = 50_000
TASKS = (
    Task("overview","l1","ALT-004","What is the issue?",("220","180"),("trigger",)),
    Task("trigger","l1","ALT-004","Why was this alert generated?",
         ("220","180"),("trigger",),("SRC-R01",)),
    Task("guidance","l1","ALT-004","What should I do now?",
         ("KYC","Verify the alert rule","Document unresolved gaps"),("gaps","policies"),
         ("POL-01","POL-02"),follow="trigger"),
    Task("kyc","l1","ALT-004","Summarise the conflicting KYC verification documents",
         ("Verified","Pending"),("documents",),("DOC-004-KYC-1","DOC-004-KYC-2")),
    Task("discrepancy","l1","ALT-004","Explain the KYC discrepancy",("KYC",),("documents","gaps"),
         ("DOC-004-KYC-1","DOC-004-KYC-2"),follow="kyc"),
    Task("recalled-docs","l1","ALT-004","Show me the documents you mentioned",
         tools=(),citations=("DOC-004-KYC-1",),follow="discrepancy"),
    Task("related","l1","ALT-002","Compare the related accounts and show matched fund movements",
         ("Observed matched debit and credit",),("relationships","movements"),("DOC-002-RELATIONSHIP",)),
    Task("multi-tool","l1","ALT-002",
         "First inspect the related account relationships. Then, based on those results, check whether transfers actually moved between those accounts.",
         ("Observed matched debit and credit",),("relationships","movements"),expect_round_two=True),
    Task("draft","l1","ALT-004","Summarise the investigation and draft notes",("KYC",),("draft",)),
    Task("memory","l1","ALT-004","Explain the previous finding",("KYC",),follow="kyc"),
    Task("escalation","l1","ALT-002","Prepare an escalation to L2",tools=("prepare",)),
)
INFERENCE_TASKS = {"guidance","kyc","discrepancy","related","multi-tool","draft"}
SEQUENCE = Task("policy-sequence","l1","ALT-004",
                "First summarise the conflicting KYC verification documents. Then use the results to find the applicable evidence verification policy.",
                ("Verified","Pending"),("documents","policies"),("DOC-004-KYC-1","POL-05"),expect_round_two=True)


def run(directory, *, live, previous=None):
    directory.mkdir(mode=0o700)
    earlier = json.loads(previous.read_text()) if previous else []
    limits = LIMIT-len(earlier), BUDGET-sum(call["reserved"] for call in earlier)
    if min(limits) < 1:
        raise RuntimeError("The combined evaluation budget is exhausted.")
    tasks = (SEQUENCE,) if previous else TASKS
    app = create_app(directory / "evaluation.sqlite3", budget=limits[1])
    if app.state.mode != ("live" if live else "mock"):
        raise RuntimeError("Start with the matching evaluation mode.")
    if live and (getattr(app.state.assistant_provider,"model",None) != "openai/gpt-oss-20b"
                 or getattr(app.state.assistant_provider,"provider_name",None) != "Groq"
                 or app.state.assistant_secondary or app.state.assistant_stages):
        raise RuntimeError("The integration requires Groq GPT OSS 20B with no model or stage fallback.")
    app.state.evaluation_cap = limits
    app.state.call_limit = limits[0]
    save(directory / "predeclared.json", {"limits":{"requests":limits[0],"reservation_micro":limits[1]},
                                         "tasks":[asdict(task) for task in tasks]})
    threads, summary = {}, []
    with TestClient(app,base_url=ORIGIN,client=("127.0.0.1",55000)) as api:
        headers = {"x-csrf-token":result(api.post("/api/auth/demo",json={"identity":"l1"}))["csrf"]}
        for task in tasks:
            record = execute_task(api, task, headers, threads)
            answer, missing = record["answer"], record["missing_checks"]
            if task.key == "guidance" and ("trigger" in answer["tools"] or answer["action"]):
                missing.append("guidance excludes repeated trigger and unrequested disposition")
            if (task.key in INFERENCE_TASKS or task == SEQUENCE) and answer["status"] != "verified":
                missing.append("source-validated model composition")
            if task.key in {"memory","recalled-docs"} and not any(part.get("historical") for part in answer["items"]):
                missing.append("labelled previous evidence")
            if task.key == "escalation":
                prepared = result(api.post("/api/investigation/prepare",headers=headers,json={
                    "alert":task.alert,"task":answer["task"],"rationale":"Reviewed the cited evidence for a proposed handover."}))
                if prepared["outcome"] != "escalate" or result(api.get(f"/api/alerts/{task.alert}/history"))["review"]:
                    missing.append("pending human decision without a recorded disposition")
            record["score"] = "full" if not missing else "partial" if answer["items"] else "failed"
            save(directory / f"{task.key}.json", record)
            summary.append({"task":task.key,"status":answer["status"],"reason":answer["reason"],"missing":missing})
            print(task.key,answer["status"],answer["reason"],missing,flush=True)
        result(api.post("/api/auth/demo",json={"identity":"owner"}))
        save(directory / "owner-telemetry.json",result(api.get("/api/investigation/telemetry")))
    with connect(app.state.db) as db:
        calls = [dict(row) for row in db.execute("SELECT * FROM assistant_calls ORDER BY rowid")]
    save(directory / "dispatch-ledger.json", calls)
    reserved = sum(row["reserved"] for row in calls)
    assert len(calls) <= limits[0] and reserved <= limits[1]
    usage = {field:{"reported_sum":sum(known) if known else None,"unreported":len(calls)-len(known)}
             for field in ("input_tokens","output_tokens","thinking_tokens","estimate_micro")
             if (known := [row[field] for row in calls if row[field] is not None]) or calls}
    save(directory / "summary.json", {"mode":app.state.mode,"tasks":summary,"requests":len(calls),
                                      "reservation_micro":reserved,"usage":usage})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--approved-spend",action="store_true")
    parser.add_argument("--previous-ledger",type=Path)
    args = parser.parse_args()
    if args.live and not args.approved_spend:
        parser.error("Live inference requires explicit approval for this separate evaluation.")
    directory = args.output.resolve()
    if directory.parent != ROOT / ".local":
        parser.error("Use a fresh directory immediately below .local.")
    run(directory,live=args.live,previous=args.previous_ledger)
