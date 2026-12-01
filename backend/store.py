from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
MODEL = "gemini-3.1-flash-lite"
POLICY = "evidence-policy-2"

# Fixed accounts are the only principals accepted by the local login endpoint.
USERS = {
    "l1": ("L1 Analyst", "Mira Sen", "north"),
    "l1-south": ("L1 Analyst", "Priya Raman", "south"),
    "l2": ("L2 Investigator", "Dev Rao", "north"),
    "l2-south": ("L2 Investigator", "Neha Iyer", "south"),
    "qa": ("QA Reviewer", "Isha Shah", "north"),
    "owner": ("Agent Owner", "Arun Das", None),
    "cco": ("CCO / Compliance", "Tara Roy", None),
    "partner": ("Partner Operations Lead", "Neel Saha", "north"),
    "risk": ("Model Risk", "Ria Menon", None),
    "security": ("InfoSec", "Kabir Bose", None),
    "privacy": ("DPO", "Anya Nair", None),
}


def role_code(actor):
    return actor.removesuffix("-south")


CALLS_SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
 id INTEGER PRIMARY KEY, run TEXT NOT NULL REFERENCES runs(id), component TEXT NOT NULL,
 status TEXT NOT NULL, latency_ms INTEGER NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
 thinking_tokens INTEGER, total_tokens INTEGER, reported_usd TEXT, estimate_micro INTEGER, at TEXT NOT NULL,
 http_class TEXT, finish_reason TEXT, issues TEXT,
 attempt INTEGER NOT NULL DEFAULT 1 CHECK(attempt IN (1,2)),
 credential_alias TEXT CHECK(credential_alias IN ('primary','secondary')),
 UNIQUE(run, component, attempt)
);
"""


SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts (
 id TEXT PRIMARY KEY, team TEXT NOT NULL, assignee TEXT NOT NULL, age INTEGER NOT NULL,
 source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entitlements (
 actor TEXT NOT NULL, alert TEXT REFERENCES alerts(id), PRIMARY KEY(actor, alert)
);
CREATE TABLE IF NOT EXISTS sessions (
 id TEXT PRIMARY KEY, actor TEXT NOT NULL, csrf TEXT NOT NULL, expires INTEGER NOT NULL,
 revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS snapshots (
 id TEXT PRIMARY KEY, alert TEXT NOT NULL REFERENCES alerts(id), evidence TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS configs (
 id INTEGER PRIMARY KEY, model TEXT NOT NULL, analyst TEXT NOT NULL, critic TEXT NOT NULL,
 digest TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluations (
 id INTEGER PRIMARY KEY, config INTEGER NOT NULL REFERENCES configs(id),
 results TEXT NOT NULL, passed INTEGER NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
 evaluation INTEGER PRIMARY KEY REFERENCES evaluations(id), decision TEXT NOT NULL,
 actor TEXT NOT NULL, reason TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activations (
 id INTEGER PRIMARY KEY, config INTEGER NOT NULL REFERENCES configs(id),
 evaluation INTEGER REFERENCES evaluations(id), actor TEXT NOT NULL, reason TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS packs (
 id TEXT PRIMARY KEY, snapshot TEXT NOT NULL REFERENCES snapshots(id),
 actor TEXT NOT NULL, config INTEGER NOT NULL REFERENCES configs(id),
 status TEXT NOT NULL, summary TEXT, reason TEXT, at TEXT NOT NULL, cache_scope TEXT
);
CREATE TABLE IF NOT EXISTS served (
 session TEXT NOT NULL REFERENCES sessions(id), pack TEXT NOT NULL REFERENCES packs(id),
 at TEXT NOT NULL, viewed TEXT, PRIMARY KEY(session, pack)
);
CREATE TABLE IF NOT EXISTS reviews (
 alert TEXT PRIMARY KEY REFERENCES alerts(id), pack TEXT NOT NULL REFERENCES packs(id),
 actor TEXT NOT NULL, outcome TEXT NOT NULL, rationale TEXT NOT NULL, viewed TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
 alert TEXT PRIMARY KEY REFERENCES reviews(alert), pack TEXT NOT NULL REFERENCES packs(id),
 actor TEXT NOT NULL, outcome TEXT NOT NULL, rationale TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY, actor TEXT, alert TEXT REFERENCES alerts(id), pack TEXT,
 kind TEXT NOT NULL, detail TEXT, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, cache_key TEXT NOT NULL, alert TEXT NOT NULL REFERENCES alerts(id),
 actor TEXT NOT NULL, config INTEGER NOT NULL REFERENCES configs(id),
 day TEXT NOT NULL, at_epoch INTEGER NOT NULL, reserved INTEGER NOT NULL,
 status TEXT NOT NULL, pack TEXT REFERENCES packs(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS run_in_flight ON runs(cache_key) WHERE status = 'running';
CREATE TABLE IF NOT EXISTS demo_budget_carryover (
 day TEXT PRIMARY KEY, calls INTEGER NOT NULL CHECK(calls>=0), reserved INTEGER NOT NULL CHECK(reserved>=0)
);
""" + CALLS_SCHEMA

def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


@contextmanager
def connect(path, write=False, *, uri=False):
    db = sqlite3.connect(path, timeout=8, uri=uri)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def event(db, kind, actor=None, alert=None, pack=None, detail=None):
    db.execute("INSERT INTO events(actor,alert,pack,kind,detail,at) VALUES (?,?,?,?,?,?)",
               (actor, alert, pack, kind, detail, now()))


def rows(cursor):
    return [dict(row) for row in cursor]


def private_file(path):
    if Path(path).exists():
        os.chmod(path, 0o600)


def initialize(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # SQLite inherits the database mode for its journals and WAL sidecars.
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    private_file(path)
    for suffix in ("-wal", "-shm"):
        private_file(str(path) + suffix)
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    with connect(path, write=True) as db:
        additions = {
            "packs": {"cache_scope": "TEXT"},
            "sessions": {"method": "TEXT NOT NULL DEFAULT 'legacy'"},
            "evaluations": {"contract_digest": "TEXT", "dataset_digest": "TEXT", "result_digest": "TEXT"},
            "decisions": {"approval_digest": "TEXT"},
            "runs": {"provider": "TEXT", "mode": "TEXT", "total_latency_ms": "INTEGER", "contract_digest": "TEXT",
                     "price_version": "TEXT", "price_basis": "TEXT", "call_slots": "INTEGER NOT NULL DEFAULT 2"},
            "calls": {"http_class": "TEXT", "finish_reason": "TEXT", "issues": "TEXT"},
        }
        for table, columns in additions.items():
            existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            for column, definition in columns.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        if "attempt" not in {row["name"] for row in db.execute("PRAGMA table_info(calls)")}:
            db.execute("ALTER TABLE calls RENAME TO previous_calls")
            db.execute(CALLS_SCHEMA)
            columns = ("id,run,component,status,latency_ms,input_tokens,output_tokens,thinking_tokens,"
                       "total_tokens,reported_usd,estimate_micro,at,http_class,finish_reason,issues")
            db.execute(f"INSERT INTO calls({columns}) SELECT {columns} FROM previous_calls")
            db.execute("DROP TABLE previous_calls")
        for table in ("snapshots", "packs", "reviews", "findings", "configs", "evaluations", "decisions", "activations", "events", "calls"):
            for action in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action.lower()}
                            BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'historical row is immutable'); END""")
        db.execute("""CREATE TABLE IF NOT EXISTS revocations(
                   evaluation INTEGER PRIMARY KEY REFERENCES evaluations(id), actor TEXT NOT NULL,
                   reason TEXT NOT NULL, at TEXT NOT NULL)""")
        for action in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS immutable_revocations_{action.lower()}
                        BEFORE {action} ON revocations BEGIN SELECT RAISE(ABORT, 'revocation is immutable'); END""")
        if not db.execute("SELECT 1 FROM configs").fetchone():
            analyst = "Select material facts about the alert, KYC and transaction window."
            critic = "Check source linkage, completeness of limitations, and whether the selection is misleading."
            version = digest([MODEL, analyst, critic])
            db.execute("INSERT INTO configs VALUES (1,?,?,?,?,?,?)",
                       (MODEL, analyst, critic, version, "bootstrap", now()))
            db.execute("INSERT INTO activations VALUES (1,1,NULL,?,?,?)",
                       ("bootstrap", "Local demonstration baseline (bootstrap)", now()))
