"""Archive the prior demos and initialise a fresh workspace from the recorded corpus."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from . import banking, investigation, workflow
from .evidence import pack_id, snapshot
from .seed import seed
from .store import ROOT, connect, event, private_file

BANK_TABLES = (
    "banking_version","banking_customers","banking_accounts","banking_transactions",
    "banking_documents","banking_pages","banking_chunks","banking_relationships",
    "banking_account_grants","banking_policy_fts","banking_customer_fts",
)
ESCALATIONS = (3,5,8,10,21,23)
CLOSURES = (1,6,7,9,12,15)
COMPLETED_QA = (1,7)


def backup(source, target):
    if not source.is_file():
        raise FileNotFoundError(source)
    with target.open("xb"):
        pass
    private_file(target)
    with connect(target) as new:
        old = sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)
        try:
            old.backup(new)
        finally:
            old.close()
        assert new.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def initialise_fresh(archive, target, *, carry_budget):
    with target.open("xb"):
        pass
    private_file(target)
    seed(target)
    investigation.initialize(target)
    with connect(target) as db:
        db.executescript(banking.SCHEMA)
    with connect(target,write=True,uri=True) as db:
        db.execute("ATTACH DATABASE ? AS archived", (archive.as_uri()+"?mode=ro&immutable=1",))
        db.execute("UPDATE alerts SET source=(SELECT source FROM archived.alerts AS original WHERE original.id=alerts.id)")
        for table in BANK_TABLES:
            db.execute(f"INSERT INTO {table} SELECT * FROM archived.{table}")
            assert not db.execute(f"SELECT * FROM {table} EXCEPT SELECT * FROM archived.{table} LIMIT 1").fetchone()
        config = workflow.active(db)["id"]
        now = datetime.now(timezone.utc)
        for number in (*ESCALATIONS,*CLOSURES):
            case = db.execute("SELECT * FROM alerts WHERE id=?", (f"ALT-{number:03}",)).fetchone()
            key, evidence = snapshot(db,case)
            viewed = now - timedelta(hours=26,minutes=number)
            pack = pack_id(db,key,case["assignee"],config,reason="synthetic_demo_fixture",
                           at=viewed.isoformat(timespec="milliseconds"))
            outcome = "escalate" if number in ESCALATIONS else "close"
            gaps = " ".join(gap["label"] for gap in evidence["gaps"])
            conclusion = ("Request L2 review of the recorded activity and source limits." if outcome == "escalate"
                          else "Recorded an illustrative closure after reviewing the same cited evidence and any limitations.")
            reason = (f"Synthetic demonstration fixture. Reviewed {evidence['case']['trigger']} against SRC-R01 "
                      f"and the transaction extract SRC-T01. {gaps} {conclusion}")
            at = (viewed + timedelta(minutes=3)).isoformat(timespec="milliseconds")
            db.execute("INSERT INTO reviews VALUES (?,?,?,?,?,?,?)",
                       (case["id"],pack,case["assignee"],outcome,reason,viewed.isoformat(timespec="milliseconds"),at))
            event(db,"synthetic_demo_review",case["assignee"],case["id"],pack,outcome)
            if outcome == "close":
                db.execute("INSERT OR IGNORE INTO entitlements VALUES ('qa',?)",(case["id"],))
            if number in COMPLETED_QA:
                db.execute("INSERT INTO findings VALUES (?,?,?,?,?,?)",
                           (case["id"],pack,"qa","meets_standard",
                            "Synthetic demonstration fixture. Replayed the original snapshot and its cited sources.",
                            (viewed+timedelta(minutes=40)).isoformat(timespec="milliseconds")))
                event(db,"synthetic_demo_qa_finding","qa",case["id"],pack,"meets_standard")
        # The archived ledger stays intact. Carry today's reservations, without copying private tasks or live call rows.
        if carry_budget:
            day = now.date().isoformat()
            with connect(archive) as old:
                calls, reserved = workflow.daily_reservations(old,day,"live")
            db.execute("INSERT INTO demo_budget_carryover VALUES (?,?,?)",(day,calls,reserved))
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-source", type=Path, required=True)
    parser.add_argument("--mock-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.parent != ROOT / ".local":
        parser.error("Use a new directory immediately below .local.")
    output.mkdir(mode=0o700)
    for label, source in (("live",args.live_source),("mock",args.mock_source)):
        archive = output / f"previous-{label}.sqlite3"
        backup(source.resolve(),archive)
        initialise_fresh(output / "previous-live.sqlite3",output / f"demo-{label}.sqlite3",carry_budget=label=="live")
