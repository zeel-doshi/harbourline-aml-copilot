"""Verify focused conversational changes within the remainder of the Groq approval."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.store import ROOT, connect
from evaluation.run_agentic import ORIGIN, Task, execute_task, result, save
from evaluation.run_conversation_integration import BUDGET, LIMIT

TASKS = (
    Task("trigger","l1","ALT-002","Why was this alert generated?",("485000.00","300000.00"),("trigger",),("SRC-T01",)),
    Task("issue","l1","ALT-004","What's the issue?",("220","180"),("trigger","gaps"),("SRC-R01",)),
    Task("income","l1","ALT-002","Compare the deposits with declared monthly income.",
         ("485,000.00","86,000.00","5.64×"),("transactions",),("SRC-T01","DOC-002-DECLARATION"),follow="trigger"),
    Task("historical","l1","ALT-002","Does this fit the customer's historical behaviour?",
         ("275,000.00","4,372.00","11,662.00","1,951.50"),("transactions",),("DOC-002-STATEMENT-P",),follow="income"),
    Task("sources","l1","ALT-002","Which documents support these findings?",
         citations=("DOC-002-STATEMENT-P","DOC-002-DECLARATION"),follow="historical"),
    Task("related","l1","ALT-002","Explain the transfers between related accounts.",
         ("Observed matched debit and credit","18,920.00"),("relationships","movements"),("DOC-002-STATEMENT-P",),follow="sources"),
    Task("discussion","l1","ALT-002","Summarise everything we discussed.",("5.64×",),follow="related"),
)
LOCAL = {"sources","discussion"}


def run(output, *, resume_history=False):
    previous = [row for folder in ("groq-final-evaluation-2026-12-01","groq-final-sequence-2026-12-01")
                for row in json.loads((ROOT/".local"/folder/"dispatch-ledger.json").read_text())]
    limits = LIMIT-len(previous), BUDGET-sum(row["reserved"] for row in previous)
    if not resume_history:
        output.mkdir(mode=0o700)
    app = create_app(output/"evaluation.sqlite3",budget=limits[1])
    provider = app.state.assistant_provider
    if (min(limits)<1 or app.state.mode!="live" or getattr(provider,"provider_name",None)!="Groq"
            or provider.model!="openai/gpt-oss-20b" or app.state.assistant_secondary or app.state.assistant_stages):
        raise RuntimeError("Check the remaining approval and single-provider Groq configuration.")
    app.state.evaluation_cap, app.state.call_limit = limits, limits[0]
    tasks = tuple(task for task in TASKS if task.key == "historical") if resume_history else TASKS
    stem = "historical-post-correction" if resume_history else ""
    if resume_history:
        historical = json.loads((output/"historical.json").read_text())
        with connect(app.state.db) as db:
            if historical["answer"]["status"] != "local" or db.execute(
                    "SELECT 1 FROM assistant_calls WHERE task=?",(historical["answer"]["task"],)).fetchone():
                raise RuntimeError("Resume is limited to the history case that made no model call.")
    save(output/(f"{stem}-predeclared.json" if stem else "predeclared.json"),
         {"remaining":{"requests":limits[0],"reservation_micro":limits[1]},
          "tasks":[asdict(task) for task in tasks]})
    threads, summary = {}, []
    if resume_history:
        threads["income"] = json.loads((output/"income.json").read_text())["answer"]["thread"]
    with TestClient(app,base_url=ORIGIN,client=("127.0.0.1",55000)) as api:
        csrf = result(api.post("/api/auth/demo",json={"identity":"l1"}))["csrf"]
        for task in tasks:
            record = execute_task(api,task,{"x-csrf-token":csrf},threads)
            answer, missing = record["answer"], record["missing_checks"]
            if answer["status"] != ("local" if task.key in LOCAL else "verified"):
                missing.append("expected execution mode")
            if answer["action"]:
                missing.append("unexpected proposed disposition")
            if task.key=="income" and len(answer["narrative"]["direct"]+answer["narrative"]["supporting"])!=1:
                missing.append("expected one cited comparison")
            if task.key=="historical" and any("DECLARATION" in ref for i in answer["items"] for ref in i["refs"]):
                missing.append("historical citations confined to transaction evidence")
            record["score"] = "full" if not missing else "partial" if answer["items"] else "failed"
            save(output/f"{stem or task.key}.json",record)
            summary.append({"task":task.key,"status":answer["status"],"reason":answer["reason"],"missing":missing})
            print(summary[-1],flush=True)
        result(api.post("/api/auth/demo",json={"identity":"owner"}))
        save(output/(f"{stem}-owner.json" if stem else "owner-telemetry.json"),result(api.get("/api/investigation/telemetry")))
    with connect(app.state.db) as db:
        ledger = [dict(row) for row in db.execute("SELECT * FROM assistant_calls ORDER BY rowid")]
    save(output/(f"{stem}-ledger.json" if stem else "dispatch-ledger.json"),ledger)
    assert len(ledger)<=limits[0] and sum(c["reserved"] for c in ledger)<=limits[1]
    save(output/(f"{stem}-summary.json" if stem else "verification-summary.json"),summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--approved-remainder",action="store_true")
    parser.add_argument("--resume-history",action="store_true")
    args = parser.parse_args()
    if not args.approved_remainder or args.output.resolve().parent!=ROOT/".local":
        parser.error("Use the existing approval and a new output directory under .local.")
    run(args.output.resolve(),resume_history=args.resume_history)
