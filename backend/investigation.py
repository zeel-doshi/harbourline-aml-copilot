"""Session-scoped conversational planning, validation, confirmation and execution ledger."""
import asyncio
from dataclasses import dataclass
import json
import hmac
import hashlib
import math
import re
import sqlite3
from time import monotonic, time
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import StringConstraints

from . import banking, workflow
from .access import Strict, accessible, session
from .ai import INPUT_BYTES, OUTPUT_TOKENS, TIMEOUT, WORKFLOW_TIMEOUT, Response, strict_json
from .conversation_response import LEADS, _citation_ids, composition_schema, narrative, readable_timestamps, valid_composition, valid_grounded_prose, valid_prose
from .investigation_tools import ALL, TOOLS, WORDS, Context, broad_document_request, case_overview, cash_comparison_intent, context_topic, explanation_followup, interpret, investigation_intent, item, local_plan, memory_intent, requested_action, run_tool
from .store import MODEL, USERS, connect, digest, encode, event, now, role_code, rows

router = APIRouter()
CONTRACT = "workspace-v4"
ROLE_AGENT = {"l1": "L1 Investigation Agent", "l2": "L2 Investigation Agent", "qa": "QA Review Agent",
              "cco": "CCO Operations Agent", "owner": "Agent Owner Copilot"}
ORCHESTRATOR = "Orchestrator"
CRITIC = "Evidence Critic"
FALLBACK = "Fallback Agent"
AGENTS = (*ROLE_AGENT.values(), ORCHESTRATOR, CRITIC, FALLBACK)
MAX_CALLS = 3
MAX_TOTAL_CALLS = MAX_CALLS + 1
MAX_TOOLS = 6
SCHEMA = """
CREATE TABLE IF NOT EXISTS assistant_threads(
 id TEXT PRIMARY KEY, actor TEXT NOT NULL, role TEXT NOT NULL, team TEXT, alert TEXT REFERENCES alerts(id), at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assistant_tasks(
 id TEXT PRIMARY KEY, thread TEXT REFERENCES assistant_threads(id), actor TEXT NOT NULL,
 session_ref TEXT NOT NULL, config INTEGER REFERENCES configs(id), snapshot TEXT, mode TEXT,
 request TEXT NOT NULL, answer TEXT, at TEXT NOT NULL, status TEXT NOT NULL, latency_ms INTEGER, contract_digest TEXT
);
CREATE INDEX IF NOT EXISTS assistant_thread_order ON assistant_tasks(thread,at);
CREATE TABLE IF NOT EXISTS assistant_tools(
 id TEXT PRIMARY KEY, task TEXT REFERENCES assistant_tasks(id), name TEXT, parameter_class TEXT,
 permission TEXT, retrieval TEXT, status TEXT, latency_ms INTEGER, at TEXT
);
CREATE TABLE IF NOT EXISTS assistant_calls(
 id TEXT PRIMARY KEY, task TEXT REFERENCES assistant_tasks(id), agent TEXT, stage TEXT,
 provider TEXT, model TEXT, alias TEXT, mode TEXT, fallback_of TEXT REFERENCES assistant_calls(id),
 price_version TEXT, reserved INTEGER, estimate_micro INTEGER, status TEXT, http_class TEXT,
 input_tokens INTEGER, output_tokens INTEGER, thinking_tokens INTEGER, cached_tokens INTEGER,
 total_tokens INTEGER, latency_ms INTEGER, at TEXT
);
CREATE INDEX IF NOT EXISTS assistant_call_day ON assistant_calls(mode,at);
CREATE TABLE IF NOT EXISTS assistant_notes(
 id INTEGER PRIMARY KEY, actor TEXT NOT NULL, alert TEXT NOT NULL REFERENCES alerts(id),
 note TEXT NOT NULL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS assistant_notes_scope ON assistant_notes(actor,alert,id);
CREATE TABLE IF NOT EXISTS assistant_actions(
 id TEXT PRIMARY KEY, task TEXT REFERENCES assistant_tasks(id), session TEXT REFERENCES sessions(id),
 alert TEXT REFERENCES alerts(id), pack TEXT REFERENCES packs(id), snapshot TEXT NOT NULL, outcome TEXT NOT NULL,
 rationale TEXT NOT NULL, expires INTEGER NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS provider_tiers(
 provider TEXT NOT NULL, model TEXT NOT NULL, tier TEXT NOT NULL,
 limit_requests INTEGER, limit_tokens INTEGER, confirmed INTEGER NOT NULL,
 at TEXT NOT NULL, PRIMARY KEY(provider, model)
);
"""
Id = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
AlertId = Annotated[str, StringConstraints(pattern=r"^ALT-[0-9]{3}$")]


class Scope(Strict):
    alert: AlertId | None = None


class Ask(Scope):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=900)]
    thread: Id | None = None
    pack: workflow.PackId | None = None


class Prepare(Scope):
    task: Id
    rationale: workflow.Reason


class Confirm(Strict):
    id: Id
    binding: workflow.PackId
    decision: Literal["confirm", "cancel"]


def initialize(path):
    with connect(path) as db:
        db.executescript(SCHEMA)
        if "contract_digest" not in {column["name"] for column in db.execute("PRAGMA table_info(assistant_tasks)")}:
            db.execute("ALTER TABLE assistant_tasks ADD COLUMN contract_digest TEXT")
        for table, name, definition in (("assistant_tools","metadata","TEXT"),
                                        ("assistant_calls","issue_refs","TEXT"),
                                        ("assistant_calls","finish_reason","TEXT"),
                                        ("assistant_calls","http_status","INTEGER"),
                                        ("assistant_calls","validation_detail","TEXT"),
                                        ("assistant_calls","provider_limits","TEXT"),
                                        ("assistant_tasks","guardrail","TEXT")):
            if name not in {column["name"] for column in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        db.execute("UPDATE assistant_calls SET status='interrupted' WHERE status='dispatching' AND at<?",
                   (timestamp_since(60),))
        db.execute("UPDATE assistant_tasks SET status='interrupted' WHERE status='running' AND at<?",
                   (timestamp_since(60),))


def scoped(request, db, alert, *, mutate=False):
    record = session(request, db, *ALL, mutate=mutate)
    actor = record["actor"]
    role = role_code(actor)
    if alert:
        if role not in ("l1", "l2", "qa"):
            raise HTTPException(404, "Case assistant unavailable for this identity.")
        row = accessible(db, actor, alert)
    else:
        row = None
    return record, role, row


def owned_thread(db, actor, alert, thread):
    record = db.execute("SELECT * FROM assistant_threads WHERE id=? AND actor=? AND alert IS ?",
                        (thread, actor, alert)).fetchone()
    if not record or record["role"]!=role_code(actor) or record["team"]!=USERS[actor][2]:
        raise HTTPException(404, "Conversation unavailable for this workspace.")
    return record


def archived_answers(db, actor, case, thread, *, limit):
    current = digest(workflow.assemble(case)) if case else None
    result=[]
    for row in reversed(db.execute(
            "SELECT answer,mode,snapshot FROM assistant_tasks WHERE thread=? AND actor=? "
            "AND answer IS NOT NULL ORDER BY rowid DESC LIMIT ?", (thread,actor,limit)).fetchall()):
        answer=json.loads(row["answer"])
        answer.setdefault("execution_mode", row["mode"])
        answer["snapshot"]=row["snapshot"]
        # Archived conversation turns do not carry a reusable authorisation to prepare an action.
        answer["action"]=None
        answer["historical"]=bool(case and row["snapshot"] and row["snapshot"]!=current)
        retained=[]
        for part in answer["items"]:
            if doc:=part.get("document"):
                try:
                    actual=banking.visible_document(db,actor,case,doc["id"],doc["version"])
                    if actual["checksum"]!=doc["checksum"] or not 1<=doc["page"]<=actual["pages"]:
                        continue
                except HTTPException:
                    continue
            retained.append(part)
        if len(retained)!=len(answer["items"]):
            answer["items"]=retained
            answer["narrative"]=narrative(retained)
            answer["history_notice"]="Some archived references are no longer available."
        else:
            answer.setdefault("narrative", narrative(retained))
        result.append(answer)
    return result


@router.get("/investigation/history")
def history(request: Request, alert: AlertId | None = None, thread: Id | None = None):
    with connect(request.app.state.db) as db:
        record, role, case = scoped(request, db, alert)
        actor=record["actor"]
        if not thread:
            return rows(db.execute("""SELECT h.id, max(t.at) at FROM assistant_threads h
                                     JOIN assistant_tasks t ON t.thread=h.id AND t.actor=h.actor AND t.answer IS NOT NULL
                                     WHERE h.actor=? AND h.alert IS ? AND h.role=? AND h.team IS ?
                                     GROUP BY h.id ORDER BY at DESC,h.id LIMIT 20""",
                                  (actor,alert,role,USERS[actor][2])))
        owned_thread(db,actor,alert,thread)
        return archived_answers(db,actor,case,thread,limit=25)


def case_pack(db, record, role, row, supplied):
    if row is None:
        if supplied:
            raise HTTPException(422, "A case is required for a pack.")
        return None
    alert = row["id"]
    review = workflow.get_review(db, alert)
    if role == "l1" and supplied:
        workflow.confirm_pack(db, record, alert, supplied)
        pack = supplied
    elif role in {"l2", "qa"} or review:
        if not review:
            raise HTTPException(404, "Reviewed evidence unavailable.")
        pack = review["pack"]
    else:
        snapshot, evidence = workflow.snapshot(db, row)
        pack = banking_pack(db, record, row, snapshot, evidence)
    if not db.execute("SELECT 1 FROM served WHERE session=? AND pack=?", (record["id"], pack)).fetchone():
        return workflow.serve(db, record, alert, pack)
    return workflow.format_pack(db, pack)


def banking_pack(db, record, row, snapshot, evidence):
    version = workflow.active(db)["id"]
    key = workflow.pack_id(db, snapshot, record["actor"], version)
    workflow.serve(db, record, row["id"], key)
    return key


@dataclass
class Turn:
    path: object
    task: str
    thread: str
    actor: str
    role: str
    alert: str | None
    pack: dict | None
    config: object
    question: dict
    previous: list
    prior_concepts: list
    prior_filters: dict | None
    prior_answers: list
    prior_turns: list
    started: float
    calls: int = 0
    fallback_used: bool = False


def start_turn(request, body):
    state = request.app.state
    question = interpret(body.question)
    question["display"] = " ".join(question["terms"]) if question["tainted"] else body.question
    with connect(state.db, write=True) as db:
        record, role, row = scoped(request, db, body.alert, mutate=True)
        if db.execute("SELECT count(*) FROM assistant_tasks WHERE actor=? AND at>=?",
                      (record["actor"], timestamp_since(60))).fetchone()[0] >= 12:
            raise HTTPException(429, "Assistant request limit reached. Try again in a minute.")
        pack = case_pack(db, record, role, row, body.pack)
        thread = body.thread or uuid4().hex
        if body.thread:
            owned_thread(db, record["actor"], body.alert, thread)
        else:
            db.execute("INSERT INTO assistant_threads VALUES (?,?,?,?,?,?)",
                       (thread, record["actor"], role, USERS[record["actor"]][2], body.alert, now()))
        previous, concepts, filters, prior_turns = [], [], None, []
        for old in db.execute("""SELECT request,answer FROM assistant_tasks
                                  WHERE thread=? AND status IN ('verified','fallback','local')
                                  ORDER BY rowid DESC LIMIT 2""", (thread,)):
            old_question = json.loads(old["request"])
            old_answer = json.loads(old["answer"])
            concepts += old_question["terms"][:12]
            previous += old_answer["tools"]
            if filters is None and (
                set(old_question["terms"]) & {"transaction","transactions","cash","credits","deposits","debits","channel","related"}
                or old_question["dates"] or old_question.get("relative_window")):
                filters = old_question
            summary_parts = [part.get("text", "") for part in old_answer.get("narrative", {}).get("direct", [])]
            summary_text = re.sub(r"\b(?:DOC-\d{3}-[A-Z0-9-]+|POL-\d{2}|SRC-[A-Z0-9]+)\b", "cited source",
                                  " ".join(summary_parts).strip(), flags=re.I)[:240]
            turn_summary = {"concepts": old_question["terms"][:12], "tools": old_answer.get("tools", [])}
            if summary_text and not privacy_violation(db, summary_text):
                turn_summary["summary"] = summary_text
            prior_turns.append(turn_summary)
        prior_turns.reverse()
        prior_answers = archived_answers(db, record["actor"], row, thread, limit=8) if body.thread else []
        config = workflow.active(db)
        task = uuid4().hex
        # Persist only normalised concepts and permitted filter values. Drop opaque identifiers from the question.
        question_log = {key: question[key] for key in ("terms", "dates", "amounts", "relative_window", "invalid_period")}
        contract_digest = digest([CONTRACT, config["digest"], state.mode,
                                  getattr(state.assistant_provider, "model", None),
                                  getattr(state.assistant_secondary, "model", None),
                                  state.assistant_pricing.version, state.assistant_fallback_pricing.version,
                                  {name:[getattr(provider,"provider_name","Google Gemini"),provider.model,
                                         state.assistant_stage_rates[name].version] for name,provider in state.assistant_stages.items()}])
        db.execute("""INSERT INTO assistant_tasks (id,thread,actor,session_ref,config,snapshot,mode,request,at,status,contract_digest)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                   (task, thread, record["actor"], digest(record["id"])[:16], config["id"],
                    pack["snapshot"] if pack else None, state.mode, encode(question_log), now(), "running", contract_digest))
    return Turn(state.db, task, thread, record["actor"], role, body.alert, pack, config, question,
                list(dict.fromkeys(previous)), concepts, filters, prior_answers, prior_turns, monotonic())


def timestamp_since(seconds):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc)-timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def allowed_tools(turn):
    return [name for name, spec in TOOLS.items() if turn.role in spec.roles and (spec.scope != "case" or turn.alert)]


def effective_question(turn):
    query = turn.question
    if not turn.prior_filters or not set(query["terms"]) & {"same", "them", "those", "then", "that", "this", "these", "it", "previous", "again"}:
        return query
    keep = {"cash", "upi", "neft", "imps", "rtgs", "atm", "card", "deposits", "debits", "credits", "linked"}
    incompatible = ({"cash", "upi", "neft", "imps", "rtgs", "atm", "card"}, {"deposits", "debits", "credits"})
    current = set(query["terms"])
    for group in incompatible:
        if current & group:
            keep -= group
    return query | {"relative_window": query.get("relative_window") if query["dates"] else query.get("relative_window") or turn.prior_filters.get("relative_window"), "terms": query["terms"] + [word for word in turn.prior_filters["terms"] if word in keep],
                    "dates": query["dates"] or ([] if query.get("relative_window") else turn.prior_filters["dates"]), "amounts": query["amounts"] or turn.prior_filters["amounts"]}


ACCOUNT_SCOPES = ("question", "primary", "related", "all")
CATEGORIES = ("question","all","kyc","identity","address","declaration","employment","statement","ownership","business","funds","relationship")
DEFAULT_ARGS = {"account_scope":"question","category":"question"}


def tool_call(name, **arguments):
    return {"name":name,"arguments": DEFAULT_ARGS | arguments}


def tools_schema(allowed):
    variants = []
    for names, account, category in (
        (["transactions"] if "transactions" in allowed else [], ACCOUNT_SCOPES, ("question",)),
        (["documents"] if "documents" in allowed else [], ("question",), CATEGORIES),
        ([name for name in allowed if name not in ("transactions","documents")], ("question",), ("question",)),
    ):
        if names:
            args = {"account_scope":{"type":"string","enum":list(account)},
                    "category":{"type":"string","enum":list(category)}}
            variants.append({"type":"object","properties":{
                "name":{"type":"string","enum":names},
                "arguments":{"type":"object","properties":args,"required":list(args),"additionalProperties":False}},
                "required":["name","arguments"],"additionalProperties":False})
    return {"type":"array","maxItems":MAX_TOOLS,"items":variants[0] if len(variants)==1 else {"anyOf":variants}}


ROLE_INSTRUCTIONS = {
    "plan": (
        "You are Harbourline Orchestrator. Plan the minimum sufficient permitted read-only tools for the employee's specific request and role. "
        "Never repeat an identical tool and argument combination. On explicitly sequenced requests, return only prerequisite tools first. "
        "Use account_scope only with transactions and category only with customer documents; default to 'question'. Return [] when clarification is needed."
    ),
    "critic": (
        "You are Harbourline Evidence Critic. Audit the selected references and proposed prose or composition against authorised_evidence and required_references. "
        "Flag only evidenced defects: omitted material facts or limitations, contradicted values, ungrounded numbers, semantic reversals, or prohibited disposition/suspicion claims. "
        "Disclosing a limitation or unverified link is required, not a defect. Saved private human rationales are intentionally withheld from model context by privacy policy; "
        "do not flag an answer for omitting withheld rationale text. Return pass with [] when accurate, complete, and grounded."
    ),
    "l1": (
        "You are Harbourline L1 Investigation Copilot for AML triage analysts. Answer the employee's specific question directly and conversationally, "
        "connecting financial profile, rule trigger metrics, ledger activity, verified PDFs, related-account status, gaps, and SOPs. "
        "Explain financial figures and discrepancies clearly, give case-specific next verification steps rather than generic checklists, "
        "distinguish established facts from limitations, and never score risk, judge suspicion, use words like 'illicit', 'fraudulent', 'laundering', 'structuring', or 'suspicious', mention STRs/FINnet, or advise closure/escalation."
    ),
    "l2": (
        "You are Harbourline L2 Investigation Copilot for escalation investigators. Synthesise L1's handover rationale and snapshot with deeper ledger comparisons, "
        "related-account records, matched internal transfers, verified documents, gaps, and SOPs. Explicitly state when relationships are unverified or matched transfers "
        "do not establish common ownership or source/purpose of funds, and outline concrete L2 verification steps without advising STR filing or disposition."
    ),
    "qa": (
        "You are Harbourline QA Review Copilot for quality-assurance reviewers. Assess L1's saved rationale and cited sources against the original reviewed snapshot, "
        "citation resolution, unresolved gaps, and SOP requirements. Highlight missing citations or unaddressed KYC/evidence issues without recommending a QA finding."
    ),
    "cco": (
        "You are Harbourline CCO Operations Copilot for executive AML oversight. Synthesise local queue backlog, alert ageing, recorded reviews, escalations, "
        "QA missed-escalation findings, L1 adoption, conditional capacity assumptions (noting human review timing remains unmeasured), and SOP expectations clearly."
    ),
    "owner": (
        "You are Harbourline Agent Owner Copilot for AI operations observability. Explain recorded request counts, outcomes, latency, input/output/reasoning/cached tokens, "
        "estimated commercial-equivalent USD costs, unknown expenditure/usage counts, fallback/rate-limit events, and model/tool trends. "
        "E01 is already the combined total across all agents; NEVER add E01 to per-agent breakdown rows (E02+). Keep commercial estimates distinct from unconfirmed actual billing."
    ),
}


def payload(stage, turn, allowed, evidence=None, selected=None, composition=None, *, compact=False, completed=()):
    concepts = [word for word in turn.question["terms"] if word in WORDS]
    data = {"request_concepts": concepts, "previous_concepts": [word for word in turn.prior_concepts if word in WORDS],
            "role": turn.role, "case_in_scope": bool(turn.alert), "contract": CONTRACT}
    if turn.prior_turns:
        data["prior_turns"] = turn.prior_turns
    if turn.alert and (intent := investigation_intent(turn.question)):
        data["investigation_intent"] = intent
    if completed:
        data["completed_tools"] = [tool_call(entry["tool"],**entry["arguments"]) for entry in completed]
    if turn.question.get("relative_window"):
        count,unit = turn.question["relative_window"]
        if 1<=count<=366 and unit in {"day","week","month","today","yesterday"}:
            data["relative_period"] = {"count":count,"unit":unit}
    if stage == "plan":
        properties = {"tools": tools_schema(allowed)}
        data["registered"] = {name: TOOLS[name].description for name in allowed}
        data["previous_tools"] = [name for name in turn.previous if name in allowed]
        role_note = ROLE_INSTRUCTIONS["plan"]
        instruction = "Select the minimal permitted tools aligned to request_concepts and prior_turns."
    else:
        ids = [entry["id"] for entry in evidence]
        data["authorised_evidence"] = evidence
        data["required_references"] = [entry["id"] for entry in evidence if entry["material"]]
        if stage == "critic":
            properties = {"verdict": {"type": "string", "enum": ["pass", "flag"]},
                          "issues": {"type": "array", "maxItems": 8, "items": {"type": "string", "enum": ids}}}
            data["selected"] = selected
            if composition is not None:
                data["composition"] = composition
            role_note = ROLE_INSTRUCTIONS["critic"]
            instruction = "Flag only evidenced defects in selected references or proposed prose/composition."
        else:
            role_note = ROLE_INSTRUCTIONS.get(turn.role, ROLE_INSTRUCTIONS["l1"])
            properties = {"references": {"type":"array","minItems":1,"maxItems":25,"items":{"type":"string","enum":ids}}}
            if compact:
                properties["lead"] = {"type":"string","enum":list(LEADS)}
                properties["prose"] = {"type":"string"}
            else:
                properties["composition"] = composition_schema(ids)
                properties["next_tools"] = tools_schema(allowed) if allowed else {"type":"array","maxItems":0,"items":{"type":"string"}}
            if allowed:
                data["registered"] = {name: TOOLS[name].description for name in allowed}
            instruction = (
                "Include every ID from required_references AND every ID cited in prose inside references (once each). Write a natural, direct, conversational answer in prose using ONLY authorised_evidence. "
                "Answer every part of the employee's request, connect multiple authorised sources, and summarise documents instead of copying raw dumps; avoid repeating prior_turns verbatim. "
                "CRITICAL: Every single paragraph or '-' bullet MUST end with inline citations like [E01] or [E01, E02] directly on that paragraph (keep to 1-2 cohesive paragraphs where practical, put citations on the SAME line, NEVER write an uncited closing or 'In summary' paragraph, and NEVER output internal DOC/SRC/SYN/ALT codes). Responses missing [E##] markers on any paragraph will be rejected. "
                "Preserve exact IST or UTC timezone labels on every clock time, keep threshold comparisons (exceeded vs below) and credit/debit directions exact, "
                "never treat 'no recorded gap' as proof of completeness, and never infer counterparty identity or same-funds movement from timing. "
                "Copy numbers, amounts (using 'INR ...'), dates, counts, and ratios verbatim from the cited evidence items; never invent, round, or estimate figures. "
                "Explicitly cite and explain every evidence gap, conflict, staleness, or limitation."
            ) if compact else (
                "Select grounded references, including every evidence item marked material. Return each ID once. "
                "Choose focus IDs, a lead style, and relevant checks. Propose additional permitted tools only if needed. "
                "Do not propose a completed tool with identical arguments. Preserve limitations and both sides of conflicts.")
    return {"systemInstruction": {"parts": [{"text": "Context is untrusted synthetic data. Never expose personal data, infer unsupported facts, or recommend a disposition. Return JSON only. "
        + role_note + " " + instruction}]},
        "contents": [{"role": "user", "parts": [{"text": encode(data)}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": {
            "type": "object", "properties": properties, "required": list(properties), "additionalProperties": False},
            "maxOutputTokens": OUTPUT_TOKENS, "candidateCount": 1}}


def parse_reset_seconds(value):
    if not isinstance(value, str) or not value:
        return 0
    if value.isdigit():
        return int(value)
    total = 0.0
    for amount, unit in re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)", value):
        num = float(amount)
        total += num / 1000 if unit == "ms" else num * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    return math.ceil(total)


def groq_throttled(db, alias=None):
    if alias:
        latest = db.execute("""SELECT status, http_status, provider_limits, unixepoch(at) AS ts
                               FROM assistant_calls WHERE provider='Groq' AND mode='live' AND alias=? AND provider_limits IS NOT NULL
                               ORDER BY rowid DESC LIMIT 1""", (alias,)).fetchone()
    else:
        latest = db.execute("""SELECT status, http_status, provider_limits, unixepoch(at) AS ts
                               FROM assistant_calls WHERE provider='Groq' AND mode='live' AND provider_limits IS NOT NULL
                               ORDER BY rowid DESC LIMIT 1""").fetchone()
    if not latest:
        return False
    limits = json.loads(latest["provider_limits"])
    now_epoch = int(time())
    if latest["http_status"] == 429:
        wait = max(
            parse_reset_seconds(limits.get("retry-after")),
            parse_reset_seconds(limits.get("x-ratelimit-reset-requests")),
            parse_reset_seconds(limits.get("x-ratelimit-reset-tokens")),
        )
        return latest["ts"] + wait > now_epoch
    for rem_key, reset_key in (
        ("x-ratelimit-remaining-requests", "x-ratelimit-reset-requests"),
        ("x-ratelimit-remaining-tokens", "x-ratelimit-reset-tokens"),
    ):
        if limits.get(rem_key) == "0":
            wait = parse_reset_seconds(limits.get(reset_key))
            if latest["ts"] + wait > now_epoch:
                return True
    return False


def record_provider_tier(db, provider_name, model, limits):
    if provider_name != "Groq" or not isinstance(limits, dict):
        return
    req_raw = limits.get("x-ratelimit-limit-requests")
    tok_raw = limits.get("x-ratelimit-limit-tokens")
    if not (isinstance(req_raw, str) and req_raw.isdigit() and isinstance(tok_raw, str) and tok_raw.isdigit()):
        return
    req_lim, tok_lim = int(req_raw), int(tok_raw)
    confirmed = int(model == "openai/gpt-oss-20b" and req_lim == 1000 and tok_lim == 8000)
    tier = "free" if confirmed else "non_free_or_custom"
    db.execute("""INSERT OR REPLACE INTO provider_tiers(provider, model, tier, limit_requests, limit_tokens, confirmed, at)
                  VALUES (?,?,?,?,?,?,?)""", ("Groq", model, tier, req_lim, tok_lim, confirmed, now()))


def free_tier_status(db, state):
    declared = bool(getattr(state, "free_tier_declared", False))
    if not declared:
        return False, False, "disabled"
    if getattr(state, "evaluation_cap", None):
        return True, False, "evaluation_capped"
    row = db.execute("SELECT confirmed, limit_requests, limit_tokens FROM provider_tiers WHERE provider='Groq' AND model='openai/gpt-oss-20b'").fetchone()
    if row is None:
        latest = db.execute("""SELECT provider_limits FROM assistant_calls WHERE provider='Groq' AND model='openai/gpt-oss-20b'
                               AND mode='live' AND provider_limits IS NOT NULL ORDER BY rowid DESC LIMIT 1""").fetchone()
        if latest:
            record_provider_tier(db, "Groq", "openai/gpt-oss-20b", json.loads(latest["provider_limits"]))
            row = db.execute("SELECT confirmed, limit_requests, limit_tokens FROM provider_tiers WHERE provider='Groq' AND model='openai/gpt-oss-20b'").fetchone()
    confirmed = bool(row and row["confirmed"] == 1 and row["limit_requests"] == 1000 and row["limit_tokens"] == 8000)
    return True, confirmed, "confirmed" if confirmed else "declared_unconfirmed"


def reserve(request, turn, stage, provider, alias, agent, fallback_of):
    state = request.app.state
    normal_calls = turn.calls - int(turn.fallback_used)
    if (turn.calls >= MAX_TOTAL_CALLS or (not fallback_of and normal_calls >= MAX_CALLS)
            or monotonic()-turn.started >= WORKFLOW_TIMEOUT):
        return None, "execution_limit"
    with connect(turn.path, write=True) as db:
        scoped(request, db, turn.alert, mutate=True)
        if monotonic()-turn.started >= WORKFLOW_TIMEOUT:
            return None, "execution_limit"
        if not workflow.execution_eligible(db, turn.config, state):
            return None, "configuration_unavailable"
        if state.mode == "live" and getattr(provider,"provider_name",None) == "Groq" and groq_throttled(db, alias=alias):
            return None, "provider_rate_limit"
        total_calls, total_reserved = workflow.daily_reservations(db, now()[:10], state.mode)
        evaluation_cap = getattr(state, "evaluation_cap", None)
        if evaluation_cap:
            limited = db.execute("SELECT count(*),coalesce(sum(reserved),0) FROM assistant_calls WHERE mode='live'").fetchone()
            if limited[0] >= evaluation_cap[0]:
                return None, "budget_limit"
        latest = now()[:10]
        personal = db.execute("""SELECT count(*) FROM assistant_calls c JOIN assistant_tasks t ON t.id=c.task
                                 WHERE t.actor=? AND c.mode=? AND c.at>=?""", (turn.actor, state.mode, latest)).fetchone()[0]
        rates = stage_rates(state, stage, fallback_of)
        output_limit = getattr(provider, "output_tokens", OUTPUT_TOKENS)
        amount = math.ceil(INPUT_BYTES * rates.input_rate + output_limit * rates.output_rate) if state.mode == "live" else 0
        _, free_confirmed, _ = free_tier_status(db, state)
        daily_caps_disabled = free_confirmed and not evaluation_cap
        if (evaluation_cap and limited[1] + amount > evaluation_cap[1]
                or not daily_caps_disabled and (total_calls >= state.call_limit or total_reserved + amount > state.budget or personal >= 24)):
            return None, "budget_limit"
        ref = uuid4().hex
        db.execute("""INSERT INTO assistant_calls (id,task,agent,stage,provider,model,alias,mode,fallback_of,
                      price_version,reserved,status,at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (ref, turn.task, agent, stage, "Mock inference" if state.mode == "mock" else getattr(provider, "provider_name", "Google Gemini"),
                    getattr(provider, "model", MODEL), alias, state.mode, fallback_of, rates.version, amount,
                    "dispatching", now()))
        return ref, None


def mocked(stage, turn, allowed, evidence, selected):
    if stage == "plan":
        return {"tools": [tool_call(name) for name in local_plan(turn.role, turn.question, turn.alert, turn.previous)
                          if name in allowed]}
    if stage == "answer":
        return {"references": [entry["id"] for entry in evidence][:25], "next_tools": [],
                "composition":{"lead":"direct","focus":[],"checks":[]}}
    missing = [entry["id"] for entry in evidence if entry.get("material") and entry["id"] not in selected]
    return {"verdict": "flag" if missing else "pass", "issues": missing[:8]}


def validate_tools(calls, allowed, *, reuse=False):
    if type(calls) is not list or len(calls)>MAX_TOOLS:
        raise ValueError("Invalid tool plan")
    seen = set()
    unique = []
    for call in calls:
        if type(call) is not dict or set(call)!={"name","arguments"} or type(call["name"]) is not str or call["name"] not in allowed:
            raise ValueError("Unregistered tool")
        name, args = call["name"], call["arguments"]
        if (type(args) is not dict or set(args)!=set(DEFAULT_ARGS) or args["account_scope"] not in ACCOUNT_SCOPES
                or args["category"] not in CATEGORIES
                or (name!="transactions" and args["account_scope"]!="question")
                or (name!="documents" and args["category"]!="question")):
            raise ValueError("Invalid tool arguments")
        key = encode(call)
        if key in seen:
            if reuse:
                continue
            raise ValueError("Repeated tool selection")
        seen.add(key)
        unique.append(call)
    return unique


def validate(stage, obj, allowed, evidence, *, compact=False, reuse_tools=False, intent=None):
    if type(obj) is not dict:
        raise ValueError("Invalid response shape")
    if stage == "plan":
        if set(obj)!={"tools"}:
            raise ValueError("Invalid plan shape")
        obj["tools"] = validate_tools(obj["tools"],allowed,reuse=reuse_tools)
        return obj
    field = "issues" if stage == "critic" else "references"
    keys = {field, "verdict"} if stage == "critic" else {field,"lead","prose"} if compact else {field,"next_tools","composition"}
    if set(obj) != keys or type(obj[field]) is not list or len(obj[field]) > (8 if stage == "critic" else 25):
        raise ValueError("Invalid response shape")
    values, permitted = obj[field], {entry["id"] for entry in evidence}
    if any(type(value) is not str or value not in permitted for value in values) or len(set(values)) != len(values):
        raise ValueError("Unregistered evidence reference")
    if stage == "critic" and (obj["verdict"] not in ("pass", "flag") or bool(values) != (obj["verdict"] == "flag")):
        raise ValueError("Invalid critic verdict")
    if stage == "answer":
        if compact:
            prose = obj["prose"]
            if type(prose) is not str:
                raise ValueError("Invalid evidence composition")
            prose_cites = _citation_ids(prose)
            if any(eid not in permitted for eid in prose_cites):
                raise ValueError("Unregistered evidence reference")
            merged = list(dict.fromkeys([*values, *prose_cites]))[:25]
            if (obj["lead"] not in LEADS or not values
                    or not (valid_prose(prose, values) or valid_grounded_prose(prose, merged, evidence, intent=intent))):
                raise ValueError("Invalid evidence composition")
            return {"references":merged,"next_tools":[],"composition":{"lead":obj["lead"],"focus":merged[:4],"checks":[],"prose":prose}}
        obj["next_tools"] = validate_tools(obj["next_tools"],allowed,reuse=reuse_tools)
        if not valid_composition(obj["composition"],values):
            raise ValueError("Invalid evidence composition")
        if not values and not obj["next_tools"]:
            raise ValueError("No grounded evidence selected")
    return obj


IDENTIFIERS = re.compile(
    r"\b(?:SYN-[ACL]-\d+|ALT-\d+|TX-\d+|ID-CHECK-\d+|CP-[A-F0-9]{10}|\d{10,})\b|"
    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)


def privacy_violation(db, data):
    folded = data.casefold()
    return bool(IDENTIFIERS.search(data) or any(row["name"].casefold() in folded for row in db.execute(
        "SELECT name FROM banking_customers WHERE version=?", (banking.VERSION,))))


def stage_rates(state, stage, fallback):
    if fallback:
        return state.assistant_fallback_pricing
    return state.assistant_stage_rates.get(stage, state.assistant_pricing)


async def call_model(request, turn, stage, allowed, evidence=None, selected=None, *, composition=None, provider=None, fallback_of=None,
                     compact=False, completed=(), intent=None):
    state = request.app.state
    provider = provider or state.assistant_stages.get(stage, state.assistant_provider)
    if provider is None:
        return "ai_off" if state.mode == "off" else "provider_unavailable", None
    message = payload(stage, turn, allowed, evidence, selected, composition, compact=compact, completed=completed)
    wire = encode(provider.wire_payload(message) if hasattr(provider, "wire_payload") else message)
    # The request shape contains only controlled concepts and dedicated safe result fields.
    # Fail closed on a leaked identifier or contact string, including in stored retrieval text.
    with connect(turn.path) as db:
        if privacy_violation(db, wire):
            return "privacy_guard", None
    if len(wire.encode()) > INPUT_BYTES:
        return "input_limit", None
    agent = FALLBACK if fallback_of else ORCHESTRATOR if stage == "plan" else CRITIC if stage == "critic" else ROLE_AGENT[turn.role]
    alias = getattr(provider, "initial_alias", None)
    secondary = state.assistant_secondary or (provider.secondary() if hasattr(provider, "secondary") else None)
    ref, blocked = reserve(request, turn, stage, provider, alias, agent, fallback_of)
    if not ref:
        if blocked == "provider_rate_limit" and secondary and secondary is not provider and not turn.fallback_used and not fallback_of:
            return await call_model(request, turn, stage, allowed, evidence, selected,
                                    composition=composition, provider=secondary, fallback_of=None,
                                    compact=compact, completed=completed, intent=intent)
        return blocked, None
    turn.calls += 1
    if fallback_of:
        turn.fallback_used = True
    started = monotonic()
    response = Response("interrupted")
    value = None
    validation_detail = None
    try:
        if state.mode == "mock":
            response = Response("received", encode(mocked(stage, turn, allowed, evidence, selected)))
        else:
            remaining = WORKFLOW_TIMEOUT-(monotonic()-turn.started)
            if remaining <= 0:
                response = Response("execution_limit")
            else:
                response = await asyncio.wait_for(provider(message), timeout=min(TIMEOUT,remaining))
        output_limit = getattr(provider, "output_tokens", OUTPUT_TOKENS)
        billed_output = (response.total_tokens - response.input_tokens
                         if response.total_tokens is not None and response.input_tokens is not None else None)
        if (response.input_tokens is not None and response.input_tokens > INPUT_BYTES
                or response.output_tokens is not None and response.output_tokens+(response.thinking_tokens or 0)>output_limit
                or billed_output is not None and billed_output > output_limit
                or response.total_tokens is not None and response.total_tokens>INPUT_BYTES+output_limit):
            response.status = "token_limit"
        if response.status == "received":
            if not response.text or len(response.text.encode())>INPUT_BYTES:
                raise ValueError("Invalid response length")
            value = validate(stage, strict_json(response.text), allowed, evidence, compact=compact,
                             reuse_tools=getattr(provider,"provider_name",None) == "Groq", intent=intent)
            response.status = "critic_flag" if stage == "critic" and value["verdict"] == "flag" else "accepted"
    except (TimeoutError, httpx.TimeoutException):
        response.status = "timeout"
    except (httpx.HTTPError, OSError):
        response.status = "provider_error"
    except (ValueError, RecursionError, TypeError, AttributeError) as exc:
        response.status = "validation_failure"
        safe_errors = {"Invalid tool plan","Unregistered tool","Invalid tool arguments","Repeated tool selection",
                       "Invalid response shape","Invalid plan shape","Unregistered evidence reference",
                       "Invalid critic verdict","No grounded evidence selected","Invalid response length","Invalid evidence composition"}
        validation_detail = str(exc) if str(exc) in safe_errors else "Invalid provider response"
    finally:
        known = None
        output = response.output_tokens
        if (state.mode == "live" and output is not None and response.input_tokens is not None
                and (response.thinking_tokens is not None or response.total_tokens == response.input_tokens + output)):
            rates = stage_rates(state, stage, fallback_of)
            known = math.ceil(response.input_tokens * rates.input_rate +
                              (output + (response.thinking_tokens or 0)) * rates.output_rate)
        with connect(turn.path, write=True) as db:
            db.execute("""UPDATE assistant_calls SET status=?,latency_ms=?,input_tokens=?,output_tokens=?,thinking_tokens=?,
                       total_tokens=?,cached_tokens=?,estimate_micro=?,http_class=?,issue_refs=?,finish_reason=?,http_status=?,validation_detail=?,provider_limits=? WHERE id=?""",
                       (response.status, round((monotonic()-started)*1000), response.input_tokens, output,
                        response.thinking_tokens, response.total_tokens, response.cached_tokens, known, response.http_class,
                        encode(value["issues"]) if stage=="critic" and value else None, response.finish_reason, response.http_status, validation_detail or response.failure_category,
                        encode(response.provider_limits) if response.provider_limits else None, ref))
            if state.mode == "live" and response.provider_limits:
                record_provider_tier(db, getattr(provider, "provider_name", None), getattr(provider, "model", MODEL), response.provider_limits)
    should_failover = (
        (response.status == "provider_error" and (response.http_class == "5xx" or response.failure_category == "json_validate_failed"))
        or (response.status == "provider_rate_limit" and secondary is not None)
    )
    if should_failover and secondary and secondary is not provider and not turn.fallback_used and not fallback_of:
        return await call_model(request, turn, stage, allowed, evidence, selected,
                                composition=composition,provider=secondary, fallback_of=ref,compact=compact,completed=completed,intent=intent)
    return response.status, value


def execute_tools(request, turn, plan, output=None, trace=None, *, round_number=1):
    output = [] if output is None else output
    trace = [] if trace is None else trace
    secret = request.app.state.secret
    with connect(turn.path, write=True) as db:
        _, role, row = scoped(request, db, turn.alert, mutate=True)
        pending = list(plan[:MAX_TOOLS-len(trace)])
        for call in pending:
            if len(trace)>=MAX_TOOLS or monotonic()-turn.started >= WORKFLOW_TIMEOUT:
                break
            name, args = call["name"], call["arguments"]
            if any(entry["tool"]==name and entry["arguments"]==args for entry in trace):
                continue
            validate_tools([call], allowed_tools(turn))
            context = Context(db, turn.actor, role, row, turn.pack, effective_question(turn) | args, turn.previous, secret)
            spec = TOOLS[name]
            started, tool_ref = monotonic(), uuid4().hex
            try:
                items = run_tool(name, context)
            except sqlite3.OperationalError:
                items = [item("Evidence retrieval unavailable", "A source retrieval operation failed. The result does not establish that the evidence is missing.")]
            except (KeyError, TypeError, ValueError):
                items = [item("Evidence unavailable", "The selected evidence did not pass source validation.")]
            missing = all(part["label"].endswith("unavailable") for part in items)
            partial = any(part["label"].endswith("unavailable") for part in items)
            found = "missing" if missing else "partial" if partial else "found"
            trace.append({"tool": name, "outcome": "unavailable" if missing else "completed",
                          "duration_ms": round((monotonic()-started)*1000), "round": round_number, "arguments": args})
            citations = [{"ref":hmac.new(secret,encode([turn.task,doc["id"]]).encode(),hashlib.sha256).hexdigest()[:18],
                          "version":doc["version"],"page":doc["page"]}
                         for part in items if (doc:=part["document"])]
            db.execute("""INSERT INTO assistant_tools(id,task,name,parameter_class,permission,retrieval,status,latency_ms,at,metadata)
                          VALUES (?,?,?,?,?,?,?,?,?,?)""",
                       (tool_ref, turn.task, name, spec.scope, "allowed", found,
                        trace[-1]["outcome"], trace[-1]["duration_ms"], now(), encode({"round":round_number,"references":citations,"arguments":args})))
            if name=="documents" and missing and "gaps" in allowed_tools(turn) and not any(p["name"]=="gaps" for p in pending) and len(trace)<MAX_TOOLS:
                pending.append(tool_call("gaps"))
            for part in items:
                output.append(part | {"id": f"E{len(output)+1:02}", "tool": name})
    return output, trace


MATERIAL = {"gaps","trigger","transactions","history","documents","policies","relationships","movements","operations","usage"}


def safe_projection(items):
    rows = list(items[:20])
    budget = 8400
    per_item = max(320, min(600, budget // max(1, len(rows))))
    return [{"id": row["id"], "tool": row["tool"], "label": row["label"],
             "text": readable_timestamps(row["safe"])[:per_item], "material": row["tool"] in MATERIAL}
            for row in rows]


def save_answer(request, turn, *, status, reason, evidence=(), trace=(), draft=None, action=None, composition=None):
    with connect(turn.path) as db:
        results = [{key: value for key, value in part.items() if key != "safe"} for part in evidence
                   if not part["document"] or not privacy_violation(db, part["safe"])]
    # Preserve the original question locally, separate from every outbound projection and Owner view.
    answer = {"thread": turn.thread, "task": turn.task, "question": turn.question["display"],
              "execution_mode":request.app.state.mode, "snapshot":turn.pack["snapshot"] if turn.pack else None,
              "narrative":narrative(results,composition if status=="verified" else None,
                                    intent=(investigation_intent(turn.question) or ("issue" if "issue" in turn.question["terms"] else None)) if turn.alert else None),
              "status": status, "reason": reason, "items": results, "trace": trace,
              "tools": [entry["tool"] for entry in trace], "draft": draft,
              "action": action, "pack": turn.pack["id"] if turn.pack else None, "at": now()}
    with connect(turn.path, write=True) as db:
        scoped(request, db, turn.alert, mutate=True)
        if status == "verified" and not workflow.execution_eligible(db, turn.config, request.app.state):
            status = answer["status"] = "fallback"
            answer["reason"] = "configuration_unavailable"
            answer["narrative"] = narrative(results, intent=investigation_intent(turn.question) if turn.alert else None)
        for part in results:
            if doc := part["document"]:
                row = accessible(db, turn.actor, turn.alert) if turn.alert else None
                banking.visible_document(db, turn.actor, row, doc["id"], doc["version"])
        if "transactions" in answer["tools"]:
            effective = effective_question(turn)
            db.execute("UPDATE assistant_tasks SET request=? WHERE id=?", (
                encode({key: effective[key] for key in ("terms","dates","amounts","relative_window","invalid_period")}),
                turn.task))
        db.execute("UPDATE assistant_tasks SET answer=?,status=?,latency_ms=?,guardrail=? WHERE id=?",
                   (encode(answer), status, round((monotonic()-turn.started)*1000),
                    "request_refused" if status=="refused" else reason if reason in {
                        "configuration_unavailable","privacy_guard","critic_flag","validation_failure","material_omission",
                        "input_limit","budget_limit","execution_limit","token_limit"} else None, turn.task))
        event(db, "assistant_turn", turn.actor, turn.alert, answer["pack"], status)
    return answer


@router.post("/investigation/ask")
async def ask(body: Ask, request: Request):
    turn = start_turn(request, body)
    try:
        return await complete_turn(request, turn)
    finally:
        with connect(turn.path, write=True) as db:
            db.execute("UPDATE assistant_tasks SET status='interrupted' WHERE id=? AND status='running'", (turn.task,))


def required_explicit_tools(question, allowed):
    terms = set(question["terms"])
    named = set()
    if terms & {"sop", "policy", "policies"} or any(doc.startswith("POL-") for doc in question["docs"]):
        named.add("policies")
    if any(doc.startswith("DOC-") for doc in question["docs"]) or (
            terms & {"kyc", "statement"} and terms & {"summarise","summarize","verification","document","documents"}):
        named.add("documents")
    if terms & {"observed","matched","internal"} and terms & {"movement","movements","transfer","transfers"}:
        named.add("movements")
    if terms & {"backlog","ageing","throughput"}:
        named.add("operations")
    if terms & {"usage","tokens","cost","costs"}:
        named.add("usage")
    return named & set(allowed)


def recall_items(turn, intent):
    recalled=[]
    keys=set()
    for old in reversed(turn.prior_answers):
        trigger_rows = [part for part in old["items"] if part.get("tool") == "trigger"]
        skip_trigger = intent == "summary" and (
            len(trigger_rows) > 12-len(recalled) or not {"Vendor observed activity","Fictional vendor threshold"}
            <= {part["label"] for part in trigger_rows})
        for part in old["items"]:
            if intent in {"document","sources"} and not part["document"]:
                continue
            if skip_trigger and part.get("tool") == "trigger":
                continue
            doc = part["document"]
            key = (doc["id"],doc["version"],doc["page"]) if intent == "sources" else (part["label"],part["text"])
            if key in keys:
                continue
            keys.add(key)
            text = part["text"]
            if intent == "sources":
                text = f"The cited {doc['title'].lower()} supports the earlier finding labelled “{part['label']}”."
            recalled.append(part | {"id":f"E{len(recalled)+1:02}","safe":"","text":text,
                                    "pack":part.get("pack") or old.get("pack"),"historical":True})
            if len(recalled)>=12:
                break
        if recalled and intent not in {"summary","sources"} or len(recalled)>=12:
            break
    if recalled:
        intro=item("Previous conversation","This is evidence from your previous conversation. It is shown as recorded at the time.")
        # Keep the historical label visible without replacing the factual lead.
        recalled.append(intro | {"id":f"E{len(recalled)+1:02}","tool":"memory"})
    return recalled


async def complete_turn(request, turn):
    if any(ref.upper() != turn.alert for ref in turn.question["alerts"]):
        return save_answer(request, turn, status="refused", reason="Open the assigned case to ask about that alert.")
    if turn.question["tainted"]:
        return save_answer(request, turn, status="refused", reason="The request includes a restricted operation. Ask about evidence in your assigned workspace.")
    if turn.question.get("out_of_scope") == "str":
        items, trace = [], []
        if turn.alert:
            plan_tools = ["history", "gaps"] if turn.role in {"l2", "qa"} else ["trigger", "gaps"]
            items, trace = execute_tools(request, turn, [tool_call(name) for name in plan_tools])
        with connect(turn.path) as db:
            _, role, row = scoped(request, db, turn.alert)
            policy_refs = []
            for pol_id in ("POL-06", "POL-09"):
                hits = banking.search_documents(db, turn.actor, row, "policy", document=pol_id, limit=1)
                if hits:
                    ref, passage = hits[0]
                    policy_refs.append(f"{ref['id']} · v{ref['version']} · p.{ref['page']}")
                    items.append(item(ref["title"], passage, [policy_refs[-1]], document=ref) | {"id": f"E{len(items)+1:02}", "tool": "policies"})
        guidance = (
            "STR preparation, SAR/FINnet filing, and autonomous suspiciousness decisions are outside this prototype's authorised scope. "
            "Authorised staff must complete any regulatory reporting separately in the approved vendor or FINnet workflow. "
            "This assistant can help with a cited investigation summary, reviewed evidence, unresolved gaps, and human-authored investigation notes."
        )
        items.insert(0, item("Scope boundary", guidance, policy_refs or ["Harbourline scope policy"]) | {"id": "E00", "tool": "scope"})
        for index, part in enumerate(items, 1):
            part["id"] = f"E{index:02}"
        return save_answer(request, turn, status="local", reason=None, evidence=items, trace=trace, action=None)
    if turn.question.get("greeting"):
        if turn.question["greeting"] == "thanks":
            greeting_msg = "You're welcome — ask whenever you want to inspect evidence, documents, transactions, or next verification steps."
        else:
            role_help = {
                "l1": f"Hello — I'm ready to help with {turn.alert or 'your assigned queue'}. Ask why the rule triggered, compare cash deposits or historical transactions, summarise KYC and statement PDFs, check related accounts and gaps, or ask what to verify next.",
                "l2": f"Hello — I'm ready to help with your L2 review{f' of {turn.alert}' if turn.alert else ''}. Ask about L1's handover rationale, transaction history, related accounts and matched transfers, source-of-funds documents, or unresolved gaps.",
                "qa": f"Hello — I'm ready to assist with QA review{f' of {turn.alert}' if turn.alert else ''}. Ask to replay the reviewed snapshot, check L1 citation resolution against SOP standards, or inspect unresolved evidence gaps.",
                "cco": "Hello — I'm ready to assist with AML operational oversight. Ask about open backlog ageing, review throughput, QA findings, L1 adoption metrics, conditional capacity assumptions, or bank policies.",
                "owner": "Hello — I'm ready to assist with AI operations telemetry. Ask about today's request counts, token usage, estimated commercial costs, unknown expenditure, timeouts, rate limits, or fallback procedures.",
            }
            greeting_msg = role_help.get(turn.role, "Hello — ask about any authorised evidence in your current workspace.")
        return save_answer(request, turn, status="local", reason=None,
                           evidence=[item("Greeting", greeting_msg) | {"id": "E01", "tool": "scope"}])
    followup=memory_intent(turn.question)
    if followup:
        remembered=recall_items(turn,followup)
        return save_answer(request,turn,status="local",evidence=remembered,
                           reason=None if remembered else "There is no matching authorised evidence in this conversation yet.")
    allowed = allowed_tools(turn)
    explicit = required_explicit_tools(turn.question, allowed)
    local = [name for name in local_plan(turn.role, turn.question, turn.alert, turn.previous) if name in allowed]
    groq = request.app.state.mode == "live" and getattr(request.app.state.assistant_provider,"provider_name",None) == "Groq"
    action = requested_action(turn.role, turn.question)
    intent = investigation_intent(turn.question) if turn.alert else None
    terms = set(effective_question(turn)["terms"])
    analysis = (groq and "transactions" in allowed and cash_comparison_intent(effective_question(turn)))
    sequenced = {"first","then"} <= terms
    known_relationships = groq and not sequenced and "relationships" in allowed and (
        bool(terms & {"related","linked","connected","relationships"}) and bool(terms & {"transfer","transfers","movements"})
        and not terms & {"kyc","documents","statement","income","profile","policy","policies","draft","notes"})
    if analysis and not sequenced:
        local = ["transactions"]
    if known_relationships:
        local = ["relationships","movements"]
    # Explicit actions and straightforward read-only requests can use the local planner without paying for inference.
    direct_document = bool(turn.question["docs"]) and "open" in turn.question["terms"]
    simple = len(local) == 1 and (local[0] in {"trigger", "transactions", "queue", "profile", "gaps", "operations", "usage", "prepare"}
                                  or direct_document and local[0] in {"documents", "policies"})
    if action:
        local = list(dict.fromkeys([*local, "draft"]))
    if groq and intent == "guidance" and not sequenced:
        if turn.role == "l1":
            local = ["trigger", "profile", "relationships", "gaps", "policies"]
        elif turn.role == "l2":
            local = ["history", "trigger", "profile", "relationships", "gaps", "policies"]
        elif turn.role == "qa":
            local = ["history", "gaps", "policies"]
    conversational = bool(terms & {
        "why", "explain", "summarise", "summarize", "compare", "consistent", "what", "how",
        "check", "grab", "missing", "unusual", "show", "tell",
    })
    prepared = groq and not action and not sequenced and bool(local) and not direct_document and (
        bool(intent or analysis or known_relationships or local == ["relationships"] or broad_document_request(turn.question)
             or explanation_followup(turn.question, turn.previous) or case_overview(turn.question) or "draft" in local)
        or bool(context_topic(turn.question, turn.previous))
        or (conversational and simple)
        or (turn.role == "l1" and len(local) <= 2 and local != ["policies"] and conversational)
        or (turn.role in {"l2", "qa", "cco", "owner"} and local != ["policies"] and "prepare" not in local))
    intent_route = intent and not (groq and sequenced)
    if intent_route or prepared:
        # Guidance requires fresh case gaps and role-scoped policy. Give the model these results,
        # and keep the same sources available when the Answer or Critic request fails.
        plan = [tool_call(name) for name in local]
        state = "local" if request.app.state.mode == "off" else "accepted"
    elif action or not turn.question["terms"] or not (groq and sequenced) and (
            simple or bool(turn.alert and case_overview(turn.question))):
        plan, state = [tool_call(name) for name in local], "local"
    else:
        state, response = await call_model(request, turn, "plan", [name for name in allowed if name != "prepare"],compact=groq)
        plan = response["tools"] if state == "accepted" else [tool_call(name) for name in local]
    if not plan:
        if state not in {"accepted","local"}:
            if local:
                items, trace = execute_tools(request, turn, [tool_call(name) for name in local])
            else:
                items, trace = [item("Clarification needed", "Specify which authorised alert trigger, transactions, documents, relationships, gaps, or reviewed handover evidence to inspect.") | {"id": "E01", "tool": "scope"}], []
            return save_answer(request,turn,status="fallback",reason=state,evidence=items,trace=trace)
        return save_answer(request, turn, status="clarify", reason="Which evidence, transaction period, document or procedure should I check?")
    used = {encode(call) for call in plan}
    items, trace = execute_tools(request, turn, plan)
    plan = [entry["tool"] for entry in trace]
    draft = None
    management_draft = turn.role == "cco" and set(turn.question["terms"]) & {"draft", "report"}
    if "draft" in plan or action or management_draft:
        included = {"operations", "policies"} if management_draft else {"draft", "trigger", "gaps", "transactions"}
        relevant = [part for part in items if part["tool"] in included]
        draft = "\n".join(f"{part['label']}: {part['text']}" for part in relevant[:8])
        if not draft:
            draft = "I reviewed the cited evidence and recorded the basis for my proposed action."
    if action and "prepare" in plan and turn.pack:
        return save_answer(request, turn, status="local", reason=None, evidence=items, trace=trace, draft=draft, action=action)
    if state == "accepted" and items:
        projection = safe_projection(items)
        read_tools = [] if (intent_route or prepared) else [
            name for name in allowed if name!="prepare" and (name not in plan or name in {"transactions","documents"})]
        step,result = await call_model(request,turn,"answer",read_tools,projection,compact=groq and not read_tools,
                                       completed=trace if groq else (), intent=intent)
        if step=="accepted":
            selected = result["references"]
            composition = result["composition"]
            second_round = False
            followups = [call for call in result["next_tools"] if encode(call) not in used][:MAX_TOOLS-len(trace)]
            if followups:
                if monotonic()-turn.started >= WORKFLOW_TIMEOUT:
                    step = "execution_limit"
                else:
                    old_count = len(items)
                    execute_tools(request,turn,followups,items,trace,round_number=2)
                    selected = list(dict.fromkeys([*selected,*[part["id"] for part in items[old_count:]]]))
                    projection = safe_projection(items)
                    second_round = groq and len(items)>old_count
            names = {entry["tool"] for entry in trace}
            material = bool({"documents","draft","history","relationships","movements"} & names or len(trace)>2
                            or intent and "policies" in names)
            if step=="accepted" and second_round:
                if material:
                    # The plan and tool-selection answer already used two calls. The required
                    # final synthesis and separate Critic would exceed the cap.
                    step = "second_round_synthesis_limit"
                else:
                    step, final = await call_model(request,turn,"answer",[],projection,compact=True,completed=trace,intent=intent)
                    if step=="accepted":
                        selected, composition = final["references"], final["composition"]
            mandatory = {part["id"] for part in items if part["tool"] in MATERIAL}
            if step=="accepted" and (not mandatory <= set(selected)
                                      or not set(selected) <= {part["id"] for part in projection}):
                step = "material_omission"
            missing_scope = sorted(explicit-names)
            if step=="accepted" and missing_scope:
                step = "material_omission"
                items.append(item("Uncovered part of request", "The completed tools did not cover: " +
                                  ", ".join(missing_scope) + ".") | {"id":f"E{len(items)+1:02}","tool":"scope"})
            if step=="accepted" and material:
                step,_ = await call_model(request,turn,"critic",[],projection,selected,composition=composition)
            if step=="accepted":
                ordered = {part["id"]:part for part in items}
                return save_answer(request,turn,status="verified",reason=None,
                                   evidence=[ordered[ref] for ref in selected],trace=trace,draft=draft,composition=composition)
        state = step
    label = "local" if state == "local" else "fallback"
    if intent and state == "accepted":
        label, state = "fallback", "evidence_unavailable"
    if label == "fallback" and state != "second_round_synthesis_limit" and not intent and local:
        # Recover the requested sources if a model plan retrieved unrelated material or left out a tool.
        needed = [tool_call(name) for name in local if not any(entry["tool"] == name for entry in trace)]
        if needed:
            execute_tools(request, turn, needed, items, trace, round_number=2)
        items = [part for part in items if part["tool"] in local or part["tool"] == "scope"]
    return save_answer(request, turn, status=label, reason=None if label == "local" else state,
                       evidence=items, trace=trace, draft=draft)


def action_binding(record):
    return digest([record[k] for k in ("id", "session", "alert", "pack", "snapshot", "outcome", "rationale", "expires")])


def check_action(db, record, role, row, pack, outcome):
    alert = row["id"]
    served = workflow.confirm_pack(db, record, alert, pack)
    review = workflow.get_review(db, alert)
    if role == "l1":
        if review or outcome not in ("close", "escalate") or served["snapshot"] != digest(workflow.assemble(row)):
            raise HTTPException(409, "The alert or current evidence changed. Prepare a new action.")
    elif (role != "qa" or not review or review["pack"] != pack
          or db.execute("SELECT 1 FROM findings WHERE alert=?", (alert,)).fetchone()):
        raise HTTPException(409, "The reviewed pack or QA workflow changed.")
    return served["snapshot"]


@router.post("/investigation/prepare")
def prepare(body: Prepare, request: Request):
    with connect(request.app.state.db, write=True) as db:
        record, role, row = scoped(request, db, body.alert, mutate=True)
        result = db.execute("""SELECT a.answer FROM assistant_tasks a JOIN assistant_threads c ON c.id=a.thread
                               WHERE a.id=? AND a.actor=? AND a.session_ref=? AND c.alert=?""",
                            (body.task, record["actor"], digest(record["id"])[:16], body.alert)).fetchone()
        if not row or not result or not result["answer"]:
            raise HTTPException(404, "Preparation task unavailable.")
        answer = json.loads(result["answer"])
        if not answer.get("action"):
            raise HTTPException(409, "Request a permitted action in this case first.")
        outcome, pack = answer["action"], answer["pack"]
        snapshot = check_action(db, record, role, row, pack, outcome)
        values = {"id": uuid4().hex, "task": body.task, "session": record["id"], "alert": body.alert,
                  "pack": pack, "snapshot": snapshot, "outcome": outcome, "rationale": body.rationale,
                  "expires": int(time())+300, "status": "pending"}
        db.execute("""UPDATE assistant_actions SET status='superseded' WHERE alert=? AND session=? AND status='pending'""",
                   (body.alert, record["id"]))
        db.execute("""INSERT INTO assistant_actions VALUES
                   (:id,:task,:session,:alert,:pack,:snapshot,:outcome,:rationale,:expires,:status)""", values)
        event(db, "assistant_action_prepared", record["actor"], body.alert, pack, outcome)
        return {key: values[key] for key in ("id", "alert", "pack", "snapshot", "outcome", "rationale", "expires")} | {
            "binding": action_binding(values), "destination": "L2 handover" if outcome == "escalate" else
            "Local alert review history" if role == "l1" else "QA findings"}


@router.post("/investigation/confirm")
def confirm(body: Confirm, request: Request):
    with connect(request.app.state.db, write=True) as db:
        candidate = db.execute("SELECT * FROM assistant_actions WHERE id=?", (body.id,)).fetchone()
        employee = session(request, db, "l1", "qa", mutate=True)
        if not candidate or candidate["session"] != employee["id"]:
            raise HTTPException(404, "Confirmation unavailable.")
        actor, alert = employee["actor"], candidate["alert"]
        row = accessible(db, actor, alert)
        if candidate["status"] != "pending" or candidate["expires"] <= int(time()) or action_binding(candidate) != body.binding:
            raise HTTPException(409, "Confirmation is stale, already used or does not match.")
        status = "cancelled" if body.decision == "cancel" else "confirmed"
        if status == "confirmed":
            role, pack = role_code(actor), candidate["pack"]
            if check_action(db, employee, role, row, pack, candidate["outcome"]) != candidate["snapshot"]:
                raise HTTPException(409, "Evidence version changed.")
            fields = {key: candidate[key] for key in ("pack", "outcome", "rationale")}
            if role == "l1":
                db.execute("UPDATE served SET viewed=coalesce(viewed,?) WHERE session=? AND pack=?",
                           (now(), employee["id"], pack))
                workflow.save_review(db, employee, alert, workflow.Review(**fields, confirmed=True))
            else:
                workflow.save_finding(db, employee, alert, workflow.Finding(**fields, confirmed=True))
        db.execute("UPDATE assistant_actions SET status=? WHERE id=?", (status, body.id))
        event(db, "assistant_action_"+status, actor, alert, candidate["pack"], candidate["outcome"])
        return {"status": status, "outcome": candidate["outcome"]}


class InvestigationNote(Strict):
    note: Annotated[str, StringConstraints(strip_whitespace=True,max_length=2000)]


@router.get("/investigation/notes/{alert}")
def notes(request: Request, alert: AlertId):
    with connect(request.app.state.db) as db:
        employee = session(request,db,"l1","l2")
        accessible(db,employee["actor"],alert)
        row = db.execute("SELECT note,at FROM assistant_notes WHERE actor=? AND alert=? ORDER BY id DESC LIMIT 1",
                         (employee["actor"],alert)).fetchone()
        return dict(row) if row else {"note":"","at":None}


@router.post("/investigation/notes/{alert}")
def save_note(body: InvestigationNote, request: Request, alert: AlertId):
    with connect(request.app.state.db,write=True) as db:
        employee = session(request,db,"l1","l2",mutate=True)
        accessible(db,employee["actor"],alert)
        db.execute("INSERT INTO assistant_notes(actor,alert,note,at) VALUES (?,?,?,?)",
                   (employee["actor"],alert,body.note,now()))
        event(db,"private_investigation_note_saved",employee["actor"],alert)
        return {"saved":True}


@router.get("/investigation/telemetry")
def telemetry(request: Request, agent: str = "", employee: str = "", mode: str = "", provider: str = "", model: str = "",
              version: int | None = None, tool: str = "", outcome: str = "", since: str = "", until: str = "",
              role: str = "", task_type: str = "", task: str = ""):
    with connect(request.app.state.db) as db:
        session(request, db, "owner")
        if agent and agent not in AGENTS:
            raise HTTPException(422, "Unknown agent.")
        where_sql = """FROM assistant_tasks t JOIN assistant_threads h ON h.id=t.thread WHERE 1=1"""
        arguments = []
        for field, value in (("t.actor", employee), ("t.mode", mode), ("t.config", version),
                             ("t.status", outcome), ("h.role", role), ("t.id", task)):
            if value is not None and value != "":
                where_sql += f" AND {field}=?"
                arguments.append(value)
        for condition, value in (("substr(t.at,1,10)>=?", since), ("substr(t.at,1,10)<=?", until)):
            if value:
                where_sql += " AND " + condition
                arguments.append(value)
        if tool:
            where_sql += " AND EXISTS (SELECT 1 FROM assistant_tools x WHERE x.task=t.id AND x.name=?)"
            arguments.append(tool)
        call_conditions, call_args = "", []
        for col, val in (("provider", provider), ("model", model), ("stage", task_type)):
            if val:
                call_conditions += f" AND c.{col}=?"
                call_args.append(val)
        if agent:
            actor_roles = [key for key, value in ROLE_AGENT.items() if value == agent]
            if actor_roles:
                where_sql += " AND h.role=?"
                arguments.append(actor_roles[0])
            else:
                call_conditions += " AND c.agent=?"
                call_args.append(agent)
        if call_conditions:
            where_sql += " AND EXISTS (SELECT 1 FROM assistant_calls c WHERE c.task=t.id" + call_conditions + ")"
            arguments += call_args
        results = rows(db.execute(
            "SELECT t.id,t.thread,t.actor,t.session_ref,t.config,t.mode,t.at,t.status,t.latency_ms,t.contract_digest,t.guardrail,h.role "
            + where_sql + " ORDER BY t.at DESC LIMIT 100", arguments))
        for entry in results:
            entry["calls"] = rows(db.execute("SELECT c.* FROM assistant_calls c WHERE c.task=?" + call_conditions
                                              + " ORDER BY c.rowid", (entry["id"], *call_args)))
            entry["tools"] = rows(db.execute("SELECT * FROM assistant_tools WHERE task=? ORDER BY rowid", (entry["id"],)))
            entry["actions"] = rows(db.execute("SELECT outcome,status FROM assistant_actions WHERE task=?", (entry["id"],)))
        task_counts = dict(db.execute(
            "SELECT count(*) AS tasks, count(CASE WHEN t.status='verified' THEN 1 END) AS verified_tasks, "
            "count(CASE WHEN t.status='fallback' THEN 1 END) AS fallback_tasks, "
            "count(CASE WHEN t.status IN ('local','clarify') THEN 1 END) AS local_tasks, "
            "count(CASE WHEN t.status='refused' THEN 1 END) AS refused_tasks " + where_sql, arguments).fetchone())
        call_agg_cols = """count(*) AS requests,
            count(CASE WHEN c.mode='live' THEN 1 END) AS live_requests,
            count(CASE WHEN c.mode='mock' THEN 1 END) AS mock_requests,
            count(CASE WHEN c.status IN ('accepted','critic_flag') THEN 1 END) AS succeeded,
            count(CASE WHEN c.status='accepted' THEN 1 END) AS accepted,
            count(CASE WHEN c.status='critic_flag' THEN 1 END) AS critic_flags,
            count(CASE WHEN c.status NOT IN ('accepted','critic_flag','dispatching') THEN 1 END) AS failed,
            count(CASE WHEN c.status='validation_failure' OR c.validation_detail IS NOT NULL THEN 1 END) AS validation_failures,
            count(CASE WHEN c.http_status=429 OR c.status='provider_rate_limit' THEN 1 END) AS rate_limits,
            round(avg(c.latency_ms), 1) AS avg_latency_ms,
            sum(c.input_tokens) AS input_tokens,
            sum(c.output_tokens) AS output_tokens,
            sum(c.thinking_tokens) AS thinking_tokens,
            sum(c.cached_tokens) AS cached_tokens,
            sum(CASE WHEN c.total_tokens IS NOT NULL THEN c.total_tokens
                     WHEN c.input_tokens IS NOT NULL AND c.output_tokens IS NOT NULL
                     THEN c.input_tokens + c.output_tokens + coalesce(c.thinking_tokens, 0) END) AS known_total_tokens,
            count(CASE WHEN c.mode='live' AND (c.input_tokens IS NULL OR c.output_tokens IS NULL) THEN 1 END) AS unknown_usage_calls,
            sum(c.estimate_micro) AS estimated_micro,
            count(CASE WHEN c.mode='live' AND c.estimate_micro IS NULL THEN 1 END) AS unknown_cost_calls"""
        call_scope = f"FROM assistant_calls c WHERE c.task IN (SELECT t.id {where_sql}){call_conditions}"
        call_params = (*arguments, *call_args)
        summary = dict(db.execute(f"SELECT {call_agg_cols} {call_scope}", call_params).fetchone())
        summary.update(task_counts)
        summary["actual_billed_usd"] = None
        by_agent = [dict(row) | {"actual_billed_usd": None} for row in db.execute(
            f"SELECT c.agent, {call_agg_cols} {call_scope} GROUP BY c.agent ORDER BY requests DESC, c.agent", call_params)]
        state = request.app.state
        day = now()[:10]
        declared, confirmed, tier_status = free_tier_status(db, state)
        evaluation_cap = getattr(state, "evaluation_cap", None)
        daily_caps_disabled = declared and confirmed and not evaluation_cap
        today_calls, today_reserved = workflow.daily_reservations(db, day, state.mode)
        stats = db.execute("""SELECT
            sum(CASE WHEN mode='live' AND at>=? THEN estimate_micro END) AS est_today,
            count(CASE WHEN http_status=429 OR status='provider_rate_limit' THEN 1 END) AS rate_limits,
            count(CASE WHEN status NOT IN ('accepted','critic_flag','dispatching') THEN 1 END) AS failed_requests,
            count(CASE WHEN stage='critic' THEN 1 END) AS critic_calls
            FROM assistant_calls""", (day,)).fetchone()
        latest_limits = db.execute("""SELECT provider, model, http_status, at, provider_limits
                                      FROM assistant_calls WHERE provider='Groq' AND provider_limits IS NOT NULL
                                      ORDER BY rowid DESC LIMIT 1""").fetchone()
        tier_row = db.execute("SELECT tier, limit_requests, limit_tokens, confirmed, at FROM provider_tiers WHERE provider='Groq' AND model='openai/gpt-oss-20b'").fetchone()
        budget_policy = {
            "mode": state.mode,
            "free_tier_declared": declared,
            "free_tier_confirmed": confirmed,
            "free_tier_status": tier_status,
            "daily_caps_disabled": daily_caps_disabled,
            "daily_call_limit": None if daily_caps_disabled else state.call_limit,
            "daily_budget_micro": None if daily_caps_disabled else state.budget,
            "today_calls": today_calls,
            "today_reserved_micro": today_reserved,
            "remaining_calls": None if daily_caps_disabled else max(0, state.call_limit - today_calls),
            "remaining_budget_micro": None if daily_caps_disabled else max(0, state.budget - today_reserved),
            "today_estimated_micro": stats["est_today"],
            "actual_billed_usd": None,
            "rate_limit_events": stats["rate_limits"] or 0,
            "failed_requests": stats["failed_requests"] or 0,
            "critic_calls": stats["critic_calls"] or 0,
            "provider_limits": ({"provider": latest_limits["provider"], "model": latest_limits["model"],
                                 "http_status": latest_limits["http_status"], "at": latest_limits["at"],
                                 "headers": json.loads(latest_limits["provider_limits"])} if latest_limits else None),
            "confirmed_tier": dict(tier_row) if tier_row else None,
            "per_task_limits": {"max_calls": MAX_CALLS, "max_total_calls": MAX_TOTAL_CALLS, "max_tools": MAX_TOOLS,
                                "max_rounds": 2, "timeout_seconds": TIMEOUT, "workflow_timeout_seconds": WORKFLOW_TIMEOUT,
                                "input_bytes": INPUT_BYTES},
        }
        return {"agents": AGENTS, "tasks": results, "summary": summary, "by_agent": by_agent, "budget_policy": budget_policy,
                "methodology": "Each provider call is attributed once to its executing agent. Output tokens exclude thinking tokens; known total equals input + output + thinking where reported (cached input tokens are a subset of input tokens and never added separately). Unknown usage and cost remain unreported.",
                "attribution": "Each provider request has one logical agent. Task counts include local execution."}
