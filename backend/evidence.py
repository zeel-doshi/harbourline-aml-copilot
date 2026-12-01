from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import re

from .seed import RULES, WINDOW_START, WINDOW_END
from .store import POLICY, digest, encode, now

CHANNELS = {"NEFT", "UPI", "IMPS", "Cash", "RTGS", "Card"}
COUNTRIES = {"IN", "SG", "GB", "US", "AE"}
KYC_STATES = {"Verified", "Pending", "Expired"}
GAPS = {
    "missing_kyc": "KYC is missing or could not be linked to this customer.",
    "stale_kyc": "KYC is older than 90 days at the evidence cutoff.",
    "kyc_conflict": "KYC sources disagree. Both records are shown.",
    "invalid_kyc": "A KYC record could not be validated and was excluded.",
    "missing_transactions": "The transaction extract is missing. Totals are unknown.",
    "stale_transactions": "The transaction extract does not cover the full window. Totals are unknown.",
    "invalid_transactions": "A transaction failed value or account validation. Totals are unknown.",
    "invalid_source": "The source extract has missing or malformed fields.",
    "cutoff_transactions": "The transaction extract or its records do not match the declared cutoff.",
    "trigger_incomplete": "Vendor trigger details could not be verified from the available source.",
    "invalid_links": "A linked account failed ownership validation. The count is unknown.",
    "untrusted_note": "A source note was excluded from the evidence facts and AI context.",
}
LABELS = {
    "customer_type": "Customer type", "vendor_trigger": "Vendor trigger",
    "window_start": "Window start (inclusive)", "window_end": "Window end (exclusive)",
    "country": "KYC country", "kyc_state": "KYC verification", "credits": "Credits (INR)",
    "debits": "Debits (INR)", "net": "Net inflow (INR)", "count": "Transaction count",
    "channels": "Channels", "links": "Linked account count", "declared_income": "Declared annual income or turnover (INR)",
    "trigger_observed": "Vendor observed activity", "trigger_threshold": "Fictional vendor threshold",
    "trigger_unit": "Trigger measurement unit",
}

def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is not None:
            return parsed
    except (TypeError, ValueError):
        pass
    return None


def money(value):
    try:
        amount = Decimal(value)
        if amount.is_finite() and 0 < amount <= 10**12 and amount == amount.quantize(Decimal(".01")):
            return amount.quantize(Decimal(".01"))
    except (TypeError, InvalidOperation):
        pass
    return None


def mask(account):
    if isinstance(account, str) and re.fullmatch(r"SYN-[AL]-\d{3}", account):
        return f"•••• {account[-3:]}"
    return "Unknown"


def assemble(row):
    facts, gaps, sources = [], [], []
    try:
        data = json.loads(row["source"])
    except (ValueError, TypeError):
        data = {}
    malformed = not isinstance(data, dict) or not data
    if not isinstance(data, dict):
        data = {}
    version = data.get("version")
    if type(version) is not int or version <= 0:
        version = 1
        malformed = True
    for key in ("profile", "trigger"):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    for key in ("kyc", "transactions", "links"):
        if not isinstance(data.get(key), list):
            malformed |= key != "transactions" or data.get(key) is not None
            data[key] = None if key == "transactions" else []
    for key in ("customer", "account", "name", "type", "rule"):
        if not isinstance(data.get(key), str):
            data[key] = None
            malformed = True

    def record(source_id, title, as_of, detail):
        as_of = timestamp(as_of)
        sources.append({"id": source_id, "title": title, "version": version,
                        "as_of": as_of.astimezone(timezone.utc).isoformat(timespec="seconds") if as_of else None, "detail": detail})

    def fact(kind, value, *refs):
        facts.append({"id": f"F{len(facts)+1:02}", "kind": kind, "label": LABELS[kind], "value": value,
                      "source_ids": list(refs)})

    def gap(code, *refs):
        if code not in {item["code"] for item in gaps}:
            gaps.append({"id": f"G{len(gaps)+1:02}", "code": code, "label": GAPS[code], "source_ids": list(refs)})

    start_raw = data.get("window_start", WINDOW_START if version < 3 else None)
    end_raw = data.get("window_end", WINDOW_END if version < 3 else None)
    start, end = timestamp(start_raw), timestamp(end_raw)
    window_valid = bool(start and end and start < end)
    alert_cutoff = timestamp(data.get("as_of"))
    malformed |= not window_valid or not alert_cutoff
    case = {"id": row["id"], "customer": data["customer"], "name": data["name"],
            "account": mask(data["account"]), "type": data["type"], "trigger": data["rule"],
            "generated_at": data.get("generated_at"), "reference_at": data.get("reference_at"),
            "profile": {k: v for k, v in data["profile"].items() if k in {
                "activity", "annual_income", "opened_at", "baseline", "previous_activity_at"} and isinstance(v, str)}}
    record("SRC-01", "Vendor AML alert", data.get("as_of"), {"trigger": case["trigger"], "account": case["account"]})
    fact("customer_type", data["type"] if data["type"] in {"Individual", "Business"} else None, "SRC-01")
    fact("vendor_trigger", data["rule"] if data["rule"] in RULES else None, "SRC-01")
    income = money(case["profile"].get("annual_income"))
    if case["profile"]:
        record("SRC-P01", "Synthetic financial profile", data.get("as_of"), case["profile"])
        fact("declared_income", str(income) if income is not None else None, "SRC-P01")
    if malformed:
        gap("invalid_source", "SRC-01")

    valid_kyc = []
    invalid_kyc = []
    for index, entry in enumerate(data["kyc"]):
        ref = f"SRC-K{index+1:02}"
        entry = entry if isinstance(entry, dict) else {}
        as_of = timestamp(entry.get("as_of"))
        if (not data["customer"] or entry.get("customer") != data["customer"] or entry.get("country") not in tuple(COUNTRIES)
                or entry.get("state") not in tuple(KYC_STATES) or not as_of or not alert_cutoff or as_of > alert_cutoff):
            record(ref, "KYC record excluded", entry.get("as_of"), {"status": "Invalid source record"})
            invalid_kyc.append(ref)
            continue
        valid_kyc.append((entry["country"], entry["state"], ref))
        record(ref, "KYC extract", entry["as_of"], {"country": entry["country"], "state": entry["state"]})
        if alert_cutoff - as_of > timedelta(days=90):
            gap("stale_kyc", ref)
        fact("country", entry["country"], ref)
        fact("kyc_state", entry["state"], ref)
    if invalid_kyc:
        gap("invalid_kyc", *invalid_kyc)
    if not valid_kyc:
        record("SRC-K00", "KYC adapter", None, {"status": "No verified linkage to a record"})
        gap("missing_kyc", "SRC-K00")
        fact("country", None, "SRC-K00")
        fact("kyc_state", None, "SRC-K00")
    if len({(country, state) for country, state, _ in valid_kyc}) > 1:
        gap("kyc_conflict", *(ref for _, _, ref in valid_kyc))

    tx_ref = "SRC-T01"
    fact("window_start", start.astimezone(timezone.utc).isoformat(timespec="seconds") if window_valid else None, tx_ref)
    fact("window_end", end.astimezone(timezone.utc).isoformat(timespec="seconds") if window_valid else None, tx_ref)
    valid_tx = []
    credits = debits = Decimal("0.00")
    excluded_outside = excluded_invalid = excluded_cutoff = 0
    transactions = data["transactions"]
    as_of = timestamp(data.get("transaction_as_of"))
    if transactions is None:
        gap("missing_transactions", tx_ref)
    elif not as_of or not window_valid or as_of < end:
        gap("stale_transactions", tx_ref)
    for item in transactions or []:
        item = item if isinstance(item, dict) else {}
        date = timestamp(item.get("at"))
        if window_valid and date and not start <= date < end:
            excluded_outside += 1
            continue
        if date and (not as_of or date > as_of or not alert_cutoff or date > alert_cutoff):
            excluded_cutoff += 1
            continue
        amount = money(item.get("amount"))
        if (not window_valid or not date or not amount or not data["account"] or item.get("account") != data["account"]
                or item.get("direction") not in ("credit", "debit") or item.get("channel") not in tuple(CHANNELS)):
            excluded_invalid += 1
            continue
        valid_tx.append({"id": item.get("id") if isinstance(item.get("id"), str) else None,
                         "at": date.astimezone(timezone.utc).isoformat(timespec="seconds"), "amount": str(amount),
                         "direction": item["direction"], "channel": item["channel"]})
        if item["direction"] == "credit":
            credits += amount
        else:
            debits += amount
    if excluded_invalid:
        gap("invalid_transactions", tx_ref)
    if excluded_cutoff or (as_of and alert_cutoff and as_of > alert_cutoff):
        gap("cutoff_transactions", tx_ref)
    totals_known = bool(transactions is not None and window_valid and as_of and as_of >= end
                        and alert_cutoff and as_of <= alert_cutoff and not excluded_invalid and not excluded_cutoff)
    values = {"credits": str(credits), "debits": str(debits), "net": str(credits-debits),
              "count": len(valid_tx), "channels": sorted({item["channel"] for item in valid_tx})}
    for kind, value in values.items():
        fact(kind, value if totals_known else None, tx_ref)
    record(tx_ref, "Nightly transaction extract", data.get("transaction_as_of") if transactions is not None else None,
           {"records": valid_tx, "excluded_outside_window": excluded_outside, "excluded_invalid": excluded_invalid, "excluded_after_cutoff": excluded_cutoff})
    accounts = [mask(item.get("account")) for item in data["links"]
                if isinstance(item, dict) and data["customer"] and item.get("owner") == data["customer"]]
    accounts = [account for account in accounts if account != "Unknown"]
    invalid_links = len(accounts) != len(data["links"])
    record("SRC-L01", "Linked account register", data.get("as_of"), {"masked_accounts": accounts})
    fact("links", None if invalid_links else len(accounts), "SRC-L01")
    if invalid_links:
        gap("invalid_links", "SRC-L01")
    trigger = data["trigger"]
    if trigger:
        unit = trigger.get("unit")
        observed, threshold = trigger.get("observed"), trigger.get("threshold")
        ids = trigger.get("transactions")
        linked = {tx["id"] for tx in valid_tx if tx["id"]}
        actual = bool(isinstance(ids, list) and ids and all(isinstance(ref, str) and ref in linked for ref in ids))
        numeric = lambda v: isinstance(v, str) and re.fullmatch(r"\d{1,12}(?:\.\d{2})?", v)
        detail = {k: trigger[k] for k in ("code", "description", "observed_label") if isinstance(trigger.get(k), str)}
        detail.update(unit=unit if unit in ("INR", "transactions", "days") else None,
                      observed=observed if actual and numeric(observed) else None,
                      threshold=threshold if numeric(threshold) else None,
                      transactions=ids if actual else [])
        case["trigger_details"] = detail
        record("SRC-R01", "Fictional vendor rule extract", data.get("as_of"), detail)
        observed_refs = ["SRC-R01"]
        if actual:
            observed_refs.append(tx_ref)
        if (detail["unit"] == "days" and detail["observed"] is not None
                and timestamp(case["profile"].get("previous_activity_at"))):
            observed_refs.append("SRC-P01")
        fact("trigger_observed", detail["observed"], *observed_refs)
        fact("trigger_threshold", detail["threshold"], "SRC-R01")
        fact("trigger_unit", detail["unit"], "SRC-R01")
        if not detail["observed"] or not detail["threshold"]:
            gap("trigger_incomplete", "SRC-R01", tx_ref)
    if data.get("notes"):
        record("SRC-N01", "Vendor note metadata", data.get("as_of"), {"status": "Content excluded"})
        gap("untrusted_note", "SRC-N01")
    return {"case": case, "facts": facts, "gaps": gaps, "sources": sources, "as_of": data.get("as_of")}


def validate_context(context):
    if type(context) is not dict or set(context) != {"subject", "account", "facts", "gaps", "sources"}:
        raise ValueError("unsafe context structure")
    for key in ("subject", "account"):
        if not isinstance(context[key], str) or not re.fullmatch(key + r"-[0-9a-f]{16}", context[key]):
            raise ValueError("unsafe pseudonym")
    def safe_value(kind, value):
        if value is None:
            return True
        if kind == "customer_type":
            return value in ("Individual", "Business")
        if kind == "vendor_trigger":
            return value in RULES
        if kind in ("window_start", "window_end"):
            return bool(isinstance(value, str) and re.fullmatch(r"20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", value))
        if kind == "country":
            return value in COUNTRIES
        if kind == "kyc_state":
            return value in KYC_STATES
        if kind in ("credits", "debits", "net", "declared_income"):
            return isinstance(value, str) and bool(re.fullmatch(r"-?\d{1,15}\.\d{2}", value))
        if kind in ("trigger_observed", "trigger_threshold"):
            return isinstance(value, str) and bool(re.fullmatch(r"\d{1,12}(?:\.\d{2})?", value))
        if kind == "trigger_unit":
            return value in ("INR", "transactions", "days")
        if kind in ("count", "links"):
            return type(value) is int and 0 <= value <= 10000
        return kind == "channels" and isinstance(value, list) and all(v in CHANNELS for v in value)

    facts, gaps, sources = (context[k] for k in ("facts", "gaps", "sources"))
    if any(type(items) is not list for items in (facts, gaps, sources)):
        raise ValueError("unsafe context collections")
    for f in facts:
        if type(f) is not dict or set(f) != {"id", "kind", "value", "source_ids"} or (
            f["kind"] not in LABELS or not safe_value(f["kind"], f["value"])
        ):
            raise ValueError("unsafe canonical value")
    if any(type(g) is not dict or set(g) != {"id", "code", "source_ids"} for g in gaps):
        raise ValueError("unsafe gap metadata")
    if any(type(s) is not dict or set(s) != {"id", "version", "as_of"} for s in sources):
        raise ValueError("unsafe source metadata")
    allowed = set()
    for s in sources:
        if (not re.fullmatch(r"SRC-(?:[KTNLPR])?\d{2}", s["id"]) or type(s["version"]) is not int
                or not 0 < s["version"] <= 1000000
                or (s["as_of"] is not None and not re.fullmatch(
                    r"20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", s["as_of"]))):
            raise ValueError("unsafe source metadata")
        allowed.add(s["id"])
    for item in facts + gaps:
        if (not re.fullmatch(r"[FG]\d{2}", item["id"]) or type(item["source_ids"]) is not list or not item["source_ids"]
                or not set(item["source_ids"]) <= allowed or ("code" in item and item["code"] not in GAPS)):
            raise ValueError("unsafe canonical reference")


def project(evidence, secret):
    # Copy only these evidence fields, never any source detail or identity object.
    facts = [{key: f[key] for key in ("id", "kind", "value", "source_ids")} for f in evidence["facts"]]
    gaps = [{key: g[key] for key in ("id", "code", "source_ids")} for g in evidence["gaps"]]
    sources = [{key: s[key] for key in ("id", "version", "as_of")} for s in evidence["sources"]]
    case = evidence["case"]
    context = {"subject": "subject-" + hmac.new(secret, encode([case["id"], case["customer"]]).encode(), hashlib.sha256).hexdigest()[:16],
               "account": "account-" + hmac.new(secret, case["id"].encode(), hashlib.sha256).hexdigest()[:16],
               "facts": facts, "gaps": gaps, "sources": sources}
    if case["trigger"] is not None and case["trigger"] not in RULES:
        raise ValueError("unknown vendor rule")
    validate_context(context)
    serialized = encode(context)
    if any(case[k] and case[k] in serialized for k in ("name", "customer", "id")):
        raise ValueError("identity in canonical context")
    return context


def snapshot(db, row):
    evidence = assemble(row)
    key = digest(evidence)
    db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)", (key, row["id"], encode(evidence)))
    return key, evidence


def pack_id(db, snapshot_id, actor, config, status="deterministic", summary=None, reason=None, nonce=None, scope=None, *, at=None):
    key = digest([snapshot_id, actor, config, POLICY, status, summary, reason, nonce, scope])
    db.execute("""INSERT OR IGNORE INTO packs(id,snapshot,actor,config,status,summary,reason,at,cache_scope)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
               (key, snapshot_id, actor, config, status, encode(summary) if summary else None, reason, at or now(), scope))
    return key
