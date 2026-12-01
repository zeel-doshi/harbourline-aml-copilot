import json
from collections import defaultdict
from decimal import Decimal
from statistics import median
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import StringConstraints

from .access import Strict, session
from .ai import execution_contract, mock_candidate, request_body, validate_analyst, validate_critic
from .evidence import assemble, project
from .seed import fixture
from .store import MODEL, POLICY, USERS, connect, digest, encode, event, now, rows
from .workflow import Reason, active
from .templates import ANALYST_TASKS, CRITIC_TASKS, vetted

router = APIRouter()
Template = Annotated[str, StringConstraints(strip_whitespace=True, min_length=12, max_length=640)]


class Draft(Strict):
    analyst: Template
    critic: Template


class Decision(Strict):
    evaluation: int
    decision: Literal["approve", "reject", "revoke"]
    reason: Reason


class Activation(Strict):
    evaluation: int
    reason: Reason


def version(db, config):
    result = db.execute("SELECT * FROM configs WHERE id=?", (config,)).fetchone()
    if not result:
        raise HTTPException(404, "Configuration unavailable.")
    return result


def runtime_summary(db, state):
    from .investigation import AGENTS, CONTRACT, free_tier_status

    declared, confirmed, tier_status = free_tier_status(db, state)
    provider = getattr(state, "assistant_provider", None)
    mode = getattr(state, "mode", "mock")
    return {
        "mode": mode,
        "provider": "Mock inference" if mode == "mock" else (getattr(provider, "provider_name", None) if provider else "Local deterministic"),
        "model": getattr(provider, "model", None) if mode == "live" and provider else None,
        "contract": CONTRACT,
        "agents": [name for name in AGENTS if name != "Fallback Agent"],
        "free_tier_declared": declared,
        "free_tier_confirmed": confirmed,
        "free_tier_status": tier_status,
        "legacy_pack_model": MODEL,
        "prompt_management": "Development-time source code; versions below govern legacy fixed evidence-pack templates.",
    }


def configurations(db, templates=False, state=None):
    selection = "*" if templates else "id,model,digest,actor,at"
    versions = rows(db.execute(f"SELECT {selection} FROM configs ORDER BY id DESC"))
    evaluations = rows(db.execute("""SELECT e.*, d.decision,d.actor AS decided_by,d.reason,d.at AS decided_at,v.at AS revoked_at
                                    FROM evaluations e LEFT JOIN decisions d ON d.evaluation=e.id
                                    LEFT JOIN revocations v ON v.evaluation=e.id ORDER BY e.id DESC"""))
    activations = rows(db.execute("SELECT * FROM activations ORDER BY id DESC"))
    for item in evaluations:
        item["results"] = json.loads(item["results"])
    if not templates:
        for item in evaluations + activations:
            item.pop("reason", None)
    result = {"active": active(db)["id"], "policy": POLICY, "versions": versions,
              "evaluations": evaluations, "activations": activations}
    if state is not None:
        result["active_runtime"] = runtime_summary(db, state)
    if templates:
        result["choices"] = {"analyst": ANALYST_TASKS, "critic": CRITIC_TASKS}
    return result


@router.get("/ops/configs")
def config_list(request: Request):
    with connect(request.app.state.db) as db:
        record = session(request, db, "owner", "cco", "risk")
        return configurations(db, templates=record["actor"] != "risk", state=request.app.state)


@router.post("/ops/configs", status_code=201)
def draft(body: Draft, request: Request):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "owner", mutate=True)
        if not vetted(body.model_dump()):
            event(db, "privacy_block", record["actor"], detail="unvetted_template")
            db.commit()
            raise HTTPException(422, "Choose vetted task templates.")
        key = digest([MODEL, body.analyst, body.critic])
        result = db.execute("INSERT INTO configs(model,analyst,critic,digest,actor,at) VALUES (?,?,?,?,?,?)",
                            (MODEL, body.analyst, body.critic, key, record["actor"], now()))
        event(db, "config_drafted", record["actor"], detail=str(result.lastrowid))
        return {"version": result.lastrowid, "digest": key}


def regression(config, secret):
    checks = {}
    checks["vetted_task_contract"] = vetted(config)
    for n in (4, 6, 8, 12):
        case = fixture(n)
        context = project(assemble({"id": f"ALT-{n:03}", "source": encode(case)}), secret)
        candidate = mock_candidate(context)
        validate_analyst(candidate, context)
        analyst = request_body("analyst", config, context)
        critic = request_body("critic", config, context, candidate)
        validate_critic({"verdict": "pass", "issues": []}, context)
        checks[f"ALT-{n:03}_minimised_pair"] = all(
            value not in encode(payload) for value in (case["name"], case["customer"], case["account"])
            for payload in (analyst, critic))
        candidate["observations"][0]["source_ids"] = ["SRC-99"]
        try:
            validate_analyst(candidate, context)
        except ValueError:
            checks[f"ALT-{n:03}_invalid_citation_withheld"] = True
        else:
            checks[f"ALT-{n:03}_invalid_citation_withheld"] = False
    return {"basis": "Local synthetic regression with fixed candidate outputs. Model quality and latency are unmeasured.",
            "checks": checks, "model_calls": 0}


@router.post("/ops/configs/{config}/evaluate", status_code=201)
def evaluate(request: Request, config: int):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "owner", mutate=True)
        item = version(db, config)
        if not vetted(item):
            raise HTTPException(422, "Only vetted task templates can be evaluated.")
        results = regression(item, request.app.state.secret)
        passed = all(results["checks"].values())
        dataset = digest([fixture(n) for n in (4, 6, 8, 12)])
        contract = execution_contract(item, request.app.state.pricing)
        evaluation = db.execute("""INSERT INTO evaluations(config,results,passed,at,contract_digest,dataset_digest,result_digest)
                                VALUES (?,?,?,?,?,?,?)""",
                                (config, encode(results), passed, now(), contract, dataset, digest(results))).lastrowid
        event(db, "config_evaluated", record["actor"], detail=f"{config}/{evaluation}")
        return {"evaluation": evaluation, "passed": passed, "results": results}


def evaluation_for(db, config, evaluation):
    found = db.execute("SELECT * FROM evaluations WHERE id=? AND config=?", (evaluation, config)).fetchone()
    if not found:
        raise HTTPException(409, "Select an evaluation for this exact configuration.")
    return found


def verified_evaluation(request, item, evaluation):
    expected_dataset = digest([fixture(n) for n in (4, 6, 8, 12)])
    if (not vetted(item) or evaluation["contract_digest"] != execution_contract(item, request.app.state.pricing)
            or evaluation["dataset_digest"] != expected_dataset
            or evaluation["result_digest"] != digest(json.loads(evaluation["results"]))):
        raise HTTPException(409, "Evaluation no longer matches the exact execution contract.")


def approval_digest(evaluation):
    return digest([evaluation[k] for k in ("id", "config", "contract_digest", "dataset_digest", "result_digest")])


@router.post("/ops/configs/{config}/decision")
def decide(body: Decision, request: Request, config: int):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "cco", mutate=True)
        item = version(db, config)
        evaluation = evaluation_for(db, config, body.evaluation)
        existing = db.execute("SELECT decision FROM decisions WHERE evaluation=?", (body.evaluation,)).fetchone()
        if body.decision == "revoke":
            if not existing or existing["decision"] != "approve" or db.execute(
                "SELECT 1 FROM revocations WHERE evaluation=?", (body.evaluation,)
            ).fetchone():
                raise HTTPException(409, "Only a current approval can be revoked.")
            db.execute("INSERT INTO revocations VALUES (?,?,?,?)",
                       (body.evaluation, record["actor"], body.reason, now()))
            event(db, "config_revoked", record["actor"], detail=f"{config}/{body.evaluation}")
            return {"decision": "revoke"}
        verified_evaluation(request, item, evaluation)
        if item["actor"] == record["actor"] or existing or (body.decision == "approve" and not evaluation["passed"]):
            raise HTTPException(409, "A separate, eligible and undecided evaluation is required.")
        db.execute("INSERT INTO decisions(evaluation,decision,actor,reason,at,approval_digest) VALUES (?,?,?,?,?,?)",
                   (body.evaluation, body.decision, record["actor"], body.reason, now(), approval_digest(evaluation)))
        event(db, "config_" + body.decision, record["actor"], detail=f"{config}/{body.evaluation}")
        return {"decision": body.decision}


@router.post("/ops/configs/{config}/activate")
def activate(body: Activation, request: Request, config: int):
    with connect(request.app.state.db, write=True) as db:
        record = session(request, db, "owner", mutate=True)
        item = version(db, config)
        evaluation = evaluation_for(db, config, body.evaluation)
        verified_evaluation(request, item, evaluation)
        approval = db.execute("SELECT * FROM decisions WHERE evaluation=?", (body.evaluation,)).fetchone()
        revoked = db.execute("SELECT 1 FROM revocations WHERE evaluation=?", (body.evaluation,)).fetchone()
        superseded = db.execute("""SELECT 1 FROM decisions d JOIN evaluations e ON e.id=d.evaluation
                                WHERE e.config=? AND d.decision='reject' AND e.id>?""", (config, body.evaluation)).fetchone()
        if (not evaluation["passed"] or not approval or approval["decision"] != "approve" or revoked or superseded
                or approval["approval_digest"] != approval_digest(evaluation)):
            raise HTTPException(409, "Activation requires a passing evaluation and Compliance approval.")
        current = db.execute("SELECT config,evaluation FROM activations ORDER BY id DESC LIMIT 1").fetchone()
        if current["config"] == config and current["evaluation"] == body.evaluation:
            raise HTTPException(409, "This exact approval is already active.")
        prior = db.execute("SELECT 1 FROM activations WHERE config=?", (config,)).fetchone()
        db.execute("INSERT INTO activations(config,evaluation,actor,reason,at) VALUES (?,?,?,?,?)",
                   (config, body.evaluation, record["actor"], body.reason, now()))
        event(db, "config_rollback" if prior else "config_activated", record["actor"], detail=str(config))
        return {"active": config}


@router.get("/ops/usage")
def usage(request: Request, component: Literal["analyst", "critic"] | None = None,
          status: Annotated[str | None, Query(max_length=32)] = None,
          min_latency: Annotated[int, Query(ge=0)] = 0,
          cost: Literal["estimate", "reported", "unknown"] | None = None,
          tokens: Literal["known", "unknown"] | None = None,
          alert: Annotated[str | None, Query(pattern=r"^ALT-\d{3}$")] = None,
          fallback_only: bool = False,
          mode: Literal["live", "mock", "test", "legacy"] | None = None):
    with connect(request.app.state.db) as db:
        session(request, db, "owner")
        calls = rows(db.execute("""SELECT c.*,r.alert,r.actor,r.config,r.pack,k.model,r.provider,
                                 COALESCE(r.mode,'legacy') AS mode,r.price_version,r.price_basis,r.contract_digest,
                                 r.total_latency_ms,r.status AS run_status
                                 FROM calls c JOIN runs r ON c.run=r.id JOIN configs k ON r.config=k.id
                                 WHERE (? IS NULL OR component=?) AND (? IS NULL OR c.status=?)
                                 AND latency_ms>=? AND (? IS NULL OR r.alert=?)
                                 AND (? IS NULL OR COALESCE(r.mode,'legacy')=?)
                                 AND (? IS NULL OR
                                      CASE WHEN reported_usd IS NOT NULL THEN 'reported'
                                           WHEN estimate_micro IS NOT NULL THEN 'estimate' ELSE 'unknown' END=?)
                                 AND (? IS NULL OR
                                      CASE WHEN input_tokens IS NOT NULL AND output_tokens IS NOT NULL
                                           THEN 'known' ELSE 'unknown' END=?)
                                 AND (NOT ? OR r.status='fallback')
                                 ORDER BY c.id DESC""", (component, component, status, status, min_latency, alert, alert,
                                                         mode, mode, cost, cost, tokens, tokens, fallback_only)))
        by_alert, by_pack = defaultdict(list), defaultdict(list)
        for call in calls:
            by_alert[call["alert"]].append(call)
            by_pack[call["pack"] or "no-pack/" + call["run"]].append(call)
            call["issues"] = json.loads(call["issues"]) if call["issues"] else []
        events = rows(db.execute("""SELECT kind,detail,alert,pack,at FROM events
                                 WHERE kind IN ('fallback','generation_interrupted','cache_hit','request_denied','privacy_block')
                                 AND (? IS NULL OR alert=?) AND (NOT ? OR kind='fallback') ORDER BY id DESC""",
                                 (alert, alert, fallback_only)))
        matching_packs = {c["pack"] for c in calls if c["pack"]}
        matching_runs = {c["run"] for c in calls}
        if any((component, status, min_latency, cost, tokens, mode)):
            events = [e for e in events if e["pack"] in matching_packs or e["detail"] in matching_runs]
        finished = {call["run"]: call["run_status"] for call in calls if call["run_status"] != "running"}
        rates = request.app.state.pricing
        return {"calls": calls, "events": events, "price_basis": rates.basis, "price_version": rates.version,
                "totals": usage_totals(calls),
                "alerts": [{"key": key, **usage_totals(value)} for key, value in by_alert.items()],
                "packs": [{"key": key, **usage_totals(value)} for key, value in by_pack.items()],
                "completed_runs": len(finished), "fallback_runs": sum(s == "fallback" for s in finished.values()),
                "cache_hits": sum(e["kind"] == "cache_hit" for e in events)}


def usage_totals(calls):
    def known_sum(key):
        known = [item[key] for item in calls if item[key] is not None]
        return sum(known) if known else None

    charges = [Decimal(item["reported_usd"]) for item in calls if item["reported_usd"] is not None]
    return {"calls": len(calls), "input_tokens": known_sum("input_tokens"), "output_tokens": known_sum("output_tokens"),
            "thinking_tokens": known_sum("thinking_tokens"), "estimate_micro": known_sum("estimate_micro"),
            "reported_usd": str(sum(charges)) if charges else None,
            "unknown_cost": sum(item["estimate_micro"] is None and item["reported_usd"] is None and item["mode"] != "mock"
                                for item in calls)}


@router.get("/metrics")
def metrics(request: Request):
    with connect(request.app.state.db) as db:
        record = session(request, db, "cco", "partner")
        team = None if record["actor"] == "cco" else USERS[record["actor"]][2]
        counts = db.execute("""SELECT COUNT(*) AS alerts,COUNT(r.alert) AS reviewed,
                             SUM(CASE WHEN r.outcome='escalate' THEN 1 ELSE 0 END) AS escalated,
                             SUM(CASE WHEN r.alert IS NULL AND a.age>30 THEN 1 ELSE 0 END) AS aged,
                             MAX(CASE WHEN r.alert IS NULL THEN a.age END) AS oldest,
                             SUM(CASE WHEN p.status='accepted' THEN 1 ELSE 0 END) AS assisted,
                             COUNT(f.alert) AS qa_sampled,
                             SUM(CASE WHEN f.alert IS NOT NULL AND r.outcome='close' THEN 1 ELSE 0 END) AS qa_closed,
                             SUM(CASE WHEN f.outcome='missed_escalation' AND r.outcome='close' THEN 1 ELSE 0 END) AS qa_missed,
                             SUM(CASE WHEN f.outcome='simulated_reopen' THEN 1 ELSE 0 END) AS qa_reopen
                             FROM alerts a LEFT JOIN reviews r ON r.alert=a.id
                             LEFT JOIN packs p ON r.pack=p.id LEFT JOIN findings f ON f.alert=a.id
                             WHERE (? IS NULL OR a.team=?)""", (team, team)).fetchone()
        intervals = [r[0] for r in db.execute("""SELECT (julianday(r.at)-julianday(r.viewed))*86400
                                              FROM reviews r JOIN alerts a ON a.id=r.alert
                                              WHERE (? IS NULL OR a.team=?)""", (team, team))]
        week = db.execute("""SELECT count(*) FROM reviews r JOIN alerts a ON a.id=r.alert
                             WHERE r.at>=date('now','-7 days') AND (? IS NULL OR a.team=?)""",(team,team)).fetchone()[0]
        conversation = db.execute("""SELECT count(*) turns,
                     count(CASE WHEN t.status='verified' AND t.mode='live' THEN 1 END) live_verified,
                     count(CASE WHEN t.status='verified' AND t.mode='mock' THEN 1 END) mock_verified,
                     count(DISTINCT t.actor) employees
                     FROM assistant_tasks t JOIN assistant_threads h ON h.id=t.thread
                     WHERE t.answer IS NOT NULL AND h.role='l1' AND (? IS NULL OR h.team=?)""",
                     (team,team)).fetchone()
        qa_rate = counts["qa_missed"] / counts["qa_closed"] if counts["qa_closed"] else None
        return {**dict(counts), "reviews_last_7_days":week, "conversation":dict(conversation), "qa_missed_rate": qa_rate, "scope": "Bank-wide" if team is None else "North team",
                "median_seconds": round(median(intervals), 1) if intervals else None,
                "interval_samples": len(intervals), "target_minutes": 10}


@router.get("/oversight")
def oversight(request: Request):
    with connect(request.app.state.db) as db:
        record = session(request, db, "risk", "security", "privacy")
        if record["actor"] == "risk":
            return configurations(db, state=request.app.state)
        if record["actor"] == "security":
            events = rows(db.execute("""SELECT kind,at,detail FROM events WHERE kind IN
                                     ('request_denied','fallback','generation_interrupted','signed_out','login_failed','privacy_block')
                                     ORDER BY id DESC LIMIT 100"""))
            for item in events:
                if item["kind"] == "generation_interrupted":
                    item["detail"] = None
            return {"controls": ["Loopback peer and host checks", "Opaque revocable sessions and CSRF",
                                 "Server-side role, team and record checks", "No Gemini tools configured"],
                    "events": events, "basis": "Design controls and redacted local event evidence. Production verification pending."}
        return {"controls": ["Alert-bound subject and account pseudonyms",
                             "Canonical facts and minimal source metadata only",
                             "Identity, account references, notes and rationale excluded from Gemini",
                             "Both requests share the same allowlisted context",
                             "Projector rejects unsafe values before inference"],
                "policy": POLICY, "data_scope": "Fictional fixtures only",
                "privacy_blocks": db.execute("SELECT COUNT(*) FROM events WHERE kind='privacy_block'").fetchone()[0],
                "privacy_categories": rows(db.execute("SELECT detail,COUNT(*) AS count FROM events WHERE kind='privacy_block' GROUP BY detail")),
                "basis": "Allowlisted schema and task choices verified by local regression. Production privacy review pending."}
