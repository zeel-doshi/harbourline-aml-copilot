import asyncio
from dataclasses import dataclass
import json
from time import monotonic, time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import StringConstraints, field_validator

from .access import Strict, accessible, session
from .ai import (INPUT_BYTES, TIMEOUT, USER_RUN_LIMIT, WORKFLOW_TIMEOUT,
                 Gemini, execution_contract, invoke, request_body)
from .evidence import assemble, pack_id, project, snapshot
from .store import USERS, connect, digest, encode, event, now, role_code, rows

router = APIRouter()
PackId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=1500)]


class PackSelection(Strict):
    pack: PackId


class ConfirmedDecision(PackSelection):
    rationale: Reason
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def boolean_confirmation(cls, value):
        if value is not True:
            raise ValueError("explicit confirmation is required")
        return value


class Review(ConfirmedDecision):
    outcome: Literal["close", "escalate"]


class Finding(ConfirmedDecision):
    outcome: Literal["meets_standard", "needs_coaching", "simulated_reopen", "missed_escalation"]


def active(db):
    return db.execute("""SELECT c.*,a.evaluation AS activation_evaluation,a.actor AS activation_actor
                      FROM configs c JOIN activations a ON a.config=c.id ORDER BY a.id DESC LIMIT 1""").fetchone()


def execution_eligible(db, config, state):
    evaluation = config["activation_evaluation"]
    if evaluation is None:
        return config["activation_actor"] == "bootstrap"
    row = db.execute("""SELECT e.*,d.approval_digest,d.decision,v.evaluation AS revoked,
          EXISTS(SELECT 1 FROM evaluations later JOIN decisions rd ON rd.evaluation=later.id
                 WHERE later.config=e.config AND later.id>e.id AND rd.decision='reject') AS superseded
          FROM evaluations e JOIN decisions d ON d.evaluation=e.id
          LEFT JOIN revocations v ON v.evaluation=e.id WHERE e.id=? AND e.config=?""",
          (evaluation, config["id"])).fetchone()
    return bool(row and row["passed"] and not row["revoked"] and not row["superseded"]
                and row["decision"] == "approve"
                and row["contract_digest"] == execution_contract(config, state.pricing)
                and row["result_digest"] == digest(json.loads(row["results"]))
                and row["approval_digest"] == digest([row[k] for k in (
                    "id", "config", "contract_digest", "dataset_digest", "result_digest")]))


def get_review(db, alert):
    return db.execute("SELECT * FROM reviews WHERE alert=?", (alert,)).fetchone()


def format_pack(db, key):
    row = db.execute("""SELECT p.*,s.evidence FROM packs p JOIN snapshots s ON s.id=p.snapshot WHERE p.id=?""",
                     (key,)).fetchone()
    result = dict(row)
    result.pop("cache_scope", None)
    result["evidence"] = json.loads(result["evidence"])
    result["summary"] = json.loads(result["summary"]) if result["summary"] else None
    run = db.execute("SELECT mode FROM runs WHERE pack=? ORDER BY at_epoch DESC LIMIT 1", (key,)).fetchone()
    result["ai_mode"] = (run["mode"] or "legacy") if run else None
    return result


def serve(db, record, alert, key):
    when = now()
    db.execute("INSERT OR IGNORE INTO served(session,pack,at) VALUES (?,?,?)", (record["id"], key, when))
    event(db, "pack_served", record["actor"], alert, key)
    return format_pack(db, key)


def cache_key(actor, row, snapshot_key, config, state):
    return digest([actor, USERS[actor][0], row["team"], row["id"], snapshot_key,
                   config["id"], execution_contract(config, state.pricing), state.mode])


def saved_pack(db, key):
    found = db.execute("SELECT pack FROM runs WHERE cache_key=? AND status='accepted' ORDER BY at_epoch DESC LIMIT 1",
                       (key,)).fetchone()
    return found["pack"] if found else None


def latest_fallback(db, scope):
    row = db.execute("""SELECT id FROM packs WHERE cache_scope=? AND status='fallback'
                      ORDER BY at DESC LIMIT 1""", (scope,)).fetchone()
    return row["id"] if row else None


@router.get("/alerts")
def alerts(request: Request):
    with connect(request.app.state.db) as db:
        record = session(request, db, "l1", "l2", "qa", "cco")
        actor = record["actor"]
        if role_code(actor) == "l1":
            records = db.execute("SELECT * FROM alerts WHERE assignee=? AND team=? ORDER BY id", (actor, USERS[actor][2]))
        else:
            records = db.execute("""SELECT a.* FROM entitlements e JOIN alerts a ON a.id=e.alert
                                    JOIN reviews r ON a.id=r.alert WHERE e.actor=?
                                    AND (?='cco' OR a.team=?) AND (?!='l2' OR r.outcome='escalate') ORDER BY a.id""",
                                 (actor, actor, USERS[actor][2], role_code(actor)))
        result = []
        config = active(db)
        eligible = execution_eligible(db, config, request.app.state)
        for row in records:
            review = get_review(db, row["id"])
            if review:
                pack = format_pack(db, review["pack"])
                evidence = pack["evidence"]
                key = pack["id"]
            else:
                evidence = assemble(row)
                snap = digest(evidence)
                scope = cache_key(actor, row, snap, config, request.app.state)
                key = saved_pack(db, scope) if eligible else None
                fallback_key = latest_fallback(db, scope) if not key else None
            result.append({
                "id": row["id"], "customer": evidence["case"]["customer"],
                "name": assemble(row)["case"]["name"] if review else evidence["case"]["name"],
                "trigger": evidence["case"]["trigger"],
                "age": row["age"], "status": review["outcome"] if review else "assigned", "gaps": len(evidence["gaps"]),
                "pack_status": pack["status"] if review else ("accepted" if key else "fallback" if fallback_key else "deterministic"),
               "synthetic_fixture": bool(review and pack["reason"] == "synthetic_demo_fixture"),
            })
            if role_code(actor) == "qa":
                completed = db.execute("SELECT 1 FROM findings WHERE alert=?", (row["id"],)).fetchone()
                result[-1]["qa_status"] = "qa_completed" if completed else "qa_pending"
        return result


@router.get("/alerts/{alert}/evidence")
def evidence(request: Request, alert: str):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "l1", "l2", "qa", "cco")
        actor = record["actor"]
        row = accessible(db, actor, alert)
        review = get_review(db, alert)
        if review:
            key = review["pack"]
        else:
            config = active(db)
            snap, _ = snapshot(db, row)
            scope = cache_key(actor, row, snap, config, request.app.state)
            accepted = saved_pack(db, scope) if execution_eligible(db, config, request.app.state) else None
            key = accepted or latest_fallback(db, scope) or pack_id(db, snap, actor, config["id"], scope=scope)
        return serve(db, record, alert, key)


@router.get("/alerts/{alert}/history")
def history(request: Request, alert: str):
    with connect(request.app.state.db) as db:
        record = session(request, db, "l1", "l2", "qa", "cco")
        accessible(db, record["actor"], alert)
        review = get_review(db, alert)
        finding = db.execute("SELECT * FROM findings WHERE alert=?", (alert,)).fetchone()
        events = rows(db.execute("SELECT actor,pack,kind,detail,at FROM events WHERE alert=? ORDER BY id", (alert,)))
        variants = rows(db.execute("""SELECT DISTINCT p.id,p.status,p.at,p.config FROM packs p
            JOIN snapshots e ON e.id=p.snapshot JOIN served sv ON sv.pack=p.id
            JOIN sessions se ON se.id=sv.session WHERE e.alert=? AND
            ((? AND se.actor=? AND p.actor=?) OR p.id=?) ORDER BY p.at DESC""",
            (alert, role_code(record["actor"]) == "l1", record["actor"], record["actor"],
             review["pack"] if review else None)))
        return {"review": dict(review) if review else None, "finding": dict(finding) if finding else None,
                "events": events, "variants": variants}


@router.get("/alerts/{alert}/packs/{key}")
def replay(request: Request, alert: str, key: PackId):
    with connect(request.app.state.db) as db:
        record = session(request, db, "l1", "l2", "qa", "cco")
        actor = record["actor"]
        accessible(db, actor, alert)
        review = get_review(db, alert)
        own = role_code(actor) == "l1" and db.execute("""
            SELECT 1 FROM packs p JOIN snapshots e ON e.id=p.snapshot JOIN served sv ON sv.pack=p.id
            JOIN sessions se ON se.id=sv.session WHERE e.alert=? AND p.id=? AND p.actor=? AND se.actor=?""",
            (alert, key, actor, actor)).fetchone()
        if not own and (not review or review["pack"] != key):
            raise HTTPException(404, "Pack unavailable for this identity.")
        return format_pack(db, key)


@router.get("/evidence-packs")
def evidence_packs(request: Request):
    with connect(request.app.state.db) as db:
        actor = session(request, db, "l1")["actor"]
        team = USERS[actor][2]
        return rows(db.execute("""SELECT DISTINCT p.id,p.status,p.at,p.config,e.alert,
            json_extract(e.evidence,'$.case.name') AS customer FROM packs p
            JOIN snapshots e ON e.id=p.snapshot JOIN alerts a ON a.id=e.alert
            JOIN served sv ON sv.pack=p.id JOIN sessions se ON se.id=sv.session
            WHERE p.actor=? AND a.assignee=? AND a.team=? AND se.actor=? ORDER BY p.at DESC""",
            (actor, actor, team, actor)))


def confirm_pack(db, record, alert, key):
    row = db.execute("""SELECT s.viewed,p.snapshot FROM served s JOIN packs p ON p.id=s.pack
                        JOIN snapshots e ON e.id=p.snapshot
                        WHERE s.session=? AND s.pack=? AND e.alert=?""",
                     (record["id"], key, alert)).fetchone()
    if not row:
        raise HTTPException(409, "Open this pack in the current session first.")
    return row


@router.post("/alerts/{alert}/viewed")
def viewed(body: PackSelection, request: Request, alert: str):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "l1", mutate=True)
        accessible(db, record["actor"], alert)
        served = confirm_pack(db, record, alert, body.pack)
        if not served["viewed"]:
            db.execute("UPDATE served SET viewed=? WHERE session=? AND pack=?", (now(), record["id"], body.pack))
            event(db, "pack_viewed", record["actor"], alert, body.pack)
        return {"viewed": True}


@router.post("/alerts/{alert}/review")
def review_alert(body: Review, request: Request, alert: str):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "l1", mutate=True)
        return save_review(db, record, alert, body)


def save_review(db, record, alert, body):
    row = accessible(db, record["actor"], alert)
    served = confirm_pack(db, record, alert, body.pack)
    if get_review(db, alert) or not served["viewed"]:
        raise HTTPException(409, "A viewed pack and an open alert are required.")
    if served["snapshot"] != digest(assemble(row)):
        raise HTTPException(409, "Evidence changed. Reload and review the new pack.")
    db.execute("INSERT INTO reviews VALUES (?,?,?,?,?,?,?)",
               (alert, body.pack, record["actor"], body.outcome, body.rationale, served["viewed"], now()))
    if body.outcome == "close" and row["team"] == USERS["qa"][2] and int(alert.rsplit("-",1)[1]) % 3 == 0:
        assigned = db.execute("INSERT OR IGNORE INTO entitlements VALUES ('qa',?)", (alert,))
        if assigned.rowcount:
            event(db, "qa_sample_assigned", "qa", alert, body.pack, "Synthetic closure sample")
    event(db, "human_review", record["actor"], alert, body.pack, body.outcome)
    return {"outcome": body.outcome}


@router.post("/alerts/{alert}/finding")
def finding(body: Finding, request: Request, alert: str):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "qa", mutate=True)
        return save_finding(db, record, alert, body)


def save_finding(db, record, alert, body):
    accessible(db, record["actor"], alert)
    confirm_pack(db, record, alert, body.pack)
    review = get_review(db, alert)
    if body.outcome == "missed_escalation" and review["outcome"] != "close":
        raise HTTPException(409, "A missed escalation applies only to a sampled closure.")
    if review["pack"] != body.pack or db.execute("SELECT 1 FROM findings WHERE alert=?", (alert,)).fetchone():
        raise HTTPException(409, "A single finding can be saved against the reviewed pack.")
    db.execute("INSERT INTO findings VALUES (?,?,?,?,?,?)",
               (alert, body.pack, record["actor"], body.outcome, body.rationale, now()))
    event(db, "qa_finding", record["actor"], alert, body.pack, body.outcome)
    return {"outcome": body.outcome}


def fallback(db, record, alert, snap, config, reason, scope, run=None):
    key = pack_id(db, snap, record["actor"], config, "fallback", reason=reason, nonce=run, scope=scope)
    event(db, "fallback", record["actor"], alert, key, reason)
    if run:
        db.execute("UPDATE runs SET status='fallback',pack=? WHERE id=?", (key, run))
    return serve(db, record, alert, key)


@dataclass
class Generation:
    run: str
    scope: str
    config: dict
    snap: str
    context: dict
    analyst: dict
    started: float
    credential_alias: str | None = None


def daily_reservations(db, day, mode):
    primary = db.execute("""SELECT COALESCE(SUM(call_slots),0),COALESCE(SUM(reserved),0) FROM runs WHERE day=?
                           AND (mode=? OR (mode IS NULL AND ?='live'))""", (day, mode, mode)).fetchone()
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='assistant_calls'").fetchone():
        return tuple(primary)
    secondary = db.execute("""SELECT count(*),coalesce(sum(reserved),0) FROM assistant_calls WHERE mode=? AND at>=?""",
                           (mode, day)).fetchone()
    carried = None
    if mode == "live" and db.execute("SELECT 1 FROM sqlite_master WHERE name='demo_budget_carryover'").fetchone():
        carried = db.execute("SELECT calls,reserved FROM demo_budget_carryover WHERE day=?", (day,)).fetchone()
    return tuple(a+b+c for a,b,c in zip(primary,secondary,carried or (0,0),strict=True))


def reserve(db, record, row, snap, evidence, config, state):
    alert, actor = row["id"], record["actor"]
    key = cache_key(actor, row, snap, config, state)
    stale = db.execute("""SELECT id,actor,alert FROM runs WHERE status='running' AND at_epoch<=?""",
                       (int(time()) - 2*TIMEOUT - 30,)).fetchall()
    for item in stale:
        db.execute("UPDATE runs SET status='interrupted' WHERE id=?", (item["id"],))
        event(db, "generation_interrupted", item["actor"], item["alert"], detail=item["id"])
    eligible = execution_eligible(db, config, state)
    cached = saved_pack(db, key) if eligible else None
    if cached:
        event(db, "cache_hit", actor, alert, cached)
        return serve(db, record, alert, cached)

    reason = None
    if not eligible:
        reason = "configuration_unavailable"
    elif state.provider is None:
        reason = "gemini_unconfigured"
    elif db.execute("SELECT 1 FROM runs WHERE cache_key=? AND status='running'", (key,)).fetchone():
        pending = serve(db, record, alert, pack_id(db, snap, actor, config["id"], scope=key))
        pending["reason"] = "already_running"
        return pending
    elif db.execute("SELECT COUNT(*) FROM runs WHERE actor=? AND at_epoch>?",
                    (actor, int(time()) - 60)).fetchone()[0] >= USER_RUN_LIMIT:
        reason = "request_limit"
    day = now()[:10]
    calls, reserved = daily_reservations(db, day, state.mode)
    reservation = 0 if state.mode == "mock" else 2 * state.pricing.reservation
    if reason is None and (calls + 2 > state.call_limit or reserved + reservation > state.budget):
        reason = "budget_limit"
    if reason is None:
        try:
            context = project(evidence, state.secret)
            analyst = request_body("analyst", config, context)
            if len(encode(analyst).encode()) > INPUT_BYTES:
                reason = "input_limit"
        except (ValueError, TypeError, KeyError):
            reason = "privacy_guard"
            event(db, "privacy_block", actor, alert, detail="outbound_contract")
    if reason:
        return fallback(db, record, alert, snap, config["id"], reason, key)
    run = uuid4().hex
    db.execute("""INSERT INTO runs(id,cache_key,alert,actor,config,day,at_epoch,reserved,status,
                   provider,mode,contract_digest,price_version,price_basis) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (run, key, alert, actor, config["id"], day, int(time()), reservation, "running",
                "Google Gemini" if state.mode == "live" else "Fixture stub",
                state.mode, execution_contract(config, state.pricing), state.pricing.version, state.pricing.basis))
    event(db, "generation_started", actor, alert, detail=run)
    alias = state.provider.initial_alias if isinstance(state.provider, Gemini) else None
    return Generation(run, key, dict(config), snap, context, analyst, monotonic(), alias)


def reserve_failover(request, generation):
    state = request.app.state
    with connect(state.db, write=True) as db:
        _, row = recheck(db, request, request.path_params["alert"])
        if digest(assemble(row)) != generation.snap:
            raise HTTPException(409, "Evidence changed during generation. Reload the alert.")
        current = db.execute("SELECT day,mode,call_slots,status FROM runs WHERE id=?", (generation.run,)).fetchone()
        if (current["status"] != "running" or current["call_slots"] != 2
                or not execution_eligible(db, generation.config, state)):
            return False
        slots, reserved = daily_reservations(db, current["day"], current["mode"])
        extra = state.pricing.reservation
        if slots >= state.call_limit or reserved + extra > state.budget:
            return False
        db.execute("UPDATE runs SET call_slots=call_slots+1,reserved=reserved+? WHERE id=?",
                   (extra, generation.run))
    return True


async def component(request, generation, stage, body, candidate=None):
    state = request.app.state
    deadline_at = min(monotonic() + TIMEOUT, generation.started + WORKFLOW_TIMEOUT)
    if deadline_at <= monotonic():
        return "timeout", None
    try:
        if encode(body) != encode(request_body(stage, generation.config, generation.context, candidate)):
            raise ValueError("payload mismatch")
    except (ValueError, TypeError, KeyError):
        with connect(state.db, write=True) as db:
            event(db, "privacy_block", detail="dispatch_contract")
        return "privacy_guard", None
    status, output, rejected = await component_attempt(state, generation, stage, body, deadline_at, 1)
    if (status == "provider_error" and rejected and generation.credential_alias == "primary"
            and state.provider.can_failover and monotonic() < deadline_at
            and reserve_failover(request, generation) and monotonic() < deadline_at):
        generation.credential_alias = "secondary"
        status, output, _ = await component_attempt(state, generation, stage, body, deadline_at, 2)
    return status, output


async def component_attempt(state, generation, stage, body, deadline_at, attempt):
    deadline = deadline_at - monotonic()
    if deadline <= 0:
        return "timeout", None, False
    alias = generation.credential_alias
    rejected = False

    async def dispatch(payload):
        nonlocal rejected
        response = await (state.provider.request(payload, alias) if alias else state.provider(payload))
        rejected = bool(alias and response.credential_rejected)
        return response

    started = monotonic()
    interrupted = None
    try:
        status, output, latency, tokens, estimate, http_class, finish = await invoke(
            dispatch, stage, body, generation.context, state.pricing, deadline, chargeable=state.mode != "mock")
    except asyncio.CancelledError as exc:
        interrupted = exc
        status, output, latency, tokens = "interrupted", None, round((monotonic()-started)*1000), [None]*4
        estimate = http_class = finish = None
    issues = None
    if stage == "critic" and status == "critic_flag":
        gaps = {gap["id"]: gap["code"] for gap in generation.context["gaps"]}
        issues = encode([{**issue, "category": gaps.get(issue["id"], "canonical_observation")}
                         for issue in output["issues"]])
    with connect(state.db, write=True) as db:
        db.execute("""INSERT INTO calls(run,component,status,latency_ms,input_tokens,output_tokens,thinking_tokens,
                       total_tokens,estimate_micro,at,http_class,finish_reason,issues,attempt,credential_alias)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (generation.run, stage, status, latency, *tokens, estimate, now(), http_class, finish, issues,
                    attempt, alias))
    if interrupted is not None:
        raise interrupted
    return status, output, rejected


def recheck(db, request, alert):
    record = session(request, db, "l1", mutate=True)
    row = accessible(db, record["actor"], alert)
    if get_review(db, alert):
        raise HTTPException(409, "This alert has already been reviewed.")
    return record, row


@router.post("/alerts/{alert}/summary")
async def summary(body: PackSelection, request: Request, alert: str):
    path = request.app.state.db
    with connect(path, write=True) as db:
        record, row = recheck(db, request, alert)
        opened = confirm_pack(db, record, alert, body.pack)
        snap, evidence = snapshot(db, row)
        if opened["snapshot"] != snap:
            raise HTTPException(409, "Evidence changed. Reload the alert.")
        generation = reserve(db, record, row, snap, evidence, active(db), request.app.state)

    if isinstance(generation, dict):
        return generation
    try:
        status, candidate = await component(request, generation, "analyst", generation.analyst)
        if status == "accepted":
            with connect(path) as db:
                _, row = recheck(db, request, alert)
                if digest(assemble(row)) != generation.snap:
                    raise HTTPException(409, "Evidence changed during generation. Reload the alert.")
            critic = request_body("critic", generation.config, generation.context, candidate)
            if len(encode(critic).encode()) > INPUT_BYTES:
                status = "input_limit"
            else:
                status, _ = await component(request, generation, "critic", critic, candidate)
        with connect(path, write=True) as db:
            record, row = recheck(db, request, alert)
            if digest(assemble(row)) != generation.snap:
                raise HTTPException(409, "Evidence changed during generation. Reload the alert.")
            version = generation.config["id"]
            if not execution_eligible(db, generation.config, request.app.state):
                status = "configuration_unavailable"
            if status != "accepted":
                db.execute("UPDATE runs SET total_latency_ms=? WHERE id=?",
                           (round((monotonic()-generation.started)*1000), generation.run))
                return fallback(db, record, alert, snap, version, status, generation.scope, generation.run)
            facts = {item["id"]: item for item in evidence["facts"]}
            gaps = {item["id"]: item for item in evidence["gaps"]}
            rendered = {"observations": [facts[f["id"]] for f in candidate["observations"]],
                        "limitations": [gaps[g["id"]] for g in candidate["limitations"]]}
            key = pack_id(db, snap, record["actor"], version, "accepted", rendered, nonce=generation.run, scope=generation.scope)
            db.execute("UPDATE runs SET status='accepted',pack=?,total_latency_ms=? WHERE id=?",
                       (key, round((monotonic()-generation.started)*1000), generation.run))
            event(db, "pack_generated", record["actor"], alert, key, generation.run)
            return serve(db, record, alert, key)
    finally:
        with connect(path, write=True) as db:
            stopped = db.execute("UPDATE runs SET status='interrupted',total_latency_ms=? WHERE id=? AND status='running'",
                                 (round((monotonic()-generation.started)*1000), generation.run))
            if stopped.rowcount:
                event(db, "generation_interrupted", record["actor"], alert, detail=generation.run)
