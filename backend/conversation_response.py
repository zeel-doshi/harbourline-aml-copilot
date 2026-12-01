"""Build readable, source-linked answers from verified evidence and bounded model composition."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from zoneinfo import ZoneInfo

LEADS = ("direct", "comparison", "review")
CHECKS = ("kyc", "transaction_window", "documents", "relationships")
CHECK_TEXT = {
    "kyc": "Check which KYC record is current before relying on it.",
    "transaction_window": "Check the source postings and the review window.",
    "documents": "Open the cited document and check its page and version.",
    "relationships": "Check the relationship source and distinguish matched transfers from ownership.",
}
IST = ZoneInfo("Asia/Kolkata")
ANCHOR = re.compile(r"\[\[(E\d{2})\]\]")
PROSE_PATTERN = re.compile(
    r"(?:\[\[E\d{2}\]\](?:(?:\n| (?:Separately|In addition|For context|For verification), )\[\[E\d{2}\]\]){0,7})"
)


def valid_prose(text, selected):
    if not isinstance(text,str) or len(text)>320 or not PROSE_PATTERN.fullmatch(text):
        return False
    refs = ANCHOR.findall(text)
    return len(set(refs))==len(refs) and set(refs)<=set(selected)


def assemble_prose(clauses, prose):
    """Expand model-authored paragraph groupings using exact, independently grounded clauses."""
    if not prose:
        return clauses
    lookup = {ref:index for index,clause in enumerate(clauses) for ref in clause["evidence_ids"]}
    consumed, result = set(), []
    for paragraph in prose.splitlines():
        chunks, refs, kinds, end = [], [], [], 0
        for match in ANCHOR.finditer(paragraph):
            index = lookup.get(match[1])
            connector = paragraph[end:match.start()]
            end = match.end()
            if index is None or index in consumed:
                continue
            consumed.add(index)
            clause = clauses[index]
            text = re.sub(r"^(The|This|An|A)\b",lambda match:match[0].lower(),clause["text"]) if connector and chunks else clause["text"]
            chunks.append((connector if chunks else "") + text)
            refs.extend(clause["evidence_ids"])
            kinds.append(clause["kind"])
        if chunks:
            result.append({"text":"".join(chunks),"evidence_ids":refs,"kind":kinds[0]})
    return result + [clause for index,clause in enumerate(clauses) if index not in consumed]


def currency(value):
    whole, decimal = f"{Decimal(value.replace(',', '')):,.2f}".split(".")
    sign = "−" if whole.startswith("-") else ""
    digits = whole.lstrip("-").replace(",", "")
    head = re.sub(r"\B(?=(\d{2})+(?!\d))", ",", digits[:-3])
    return sign + "₹" + ((head + ",") if head else "") + digits[-3:] + "." + decimal


def readable_text(text):
    def stamp(match):
        iso = match[0]
        try:
            return format_stamp(iso)
        except ValueError:
            return iso

    def format_stamp(iso):
        if "T" in iso:
            dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
            return dt.astimezone(IST).strftime("%d %b %Y, %H:%M IST")
        return date.fromisoformat(iso).strftime("%d %b %Y")
    text = re.sub(r"\bINR (-?\d[\d,]*(?:\.\d{2})?)\b", lambda m: currency(m[1]), text)
    return re.sub(r"\b20\d\d-\d\d-\d\d(?:T\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))?\b", stamp, text)


def composition_schema(ids):
    return {"type":"object","additionalProperties":False,"required":["lead","focus","checks"],"properties":{
        "lead":{"type":"string","enum":list(LEADS)},
        "focus":{"type":"array","maxItems":4,"items":{"type":"string","enum":ids}},
        "checks":{"type":"array","maxItems":3,"items":{"type":"string","enum":list(CHECKS)}}}}


def valid_composition(value, selected):
    if type(value) is not dict or set(value)!={"lead","focus","checks"} or value["lead"] not in LEADS:
        return False
    for key, pool, limit in (("focus",selected,4),("checks",CHECKS,3)):
        entries=value[key]
        if (type(entries) is not list or len(entries)>limit or
                any(type(entry) is not str or entry not in pool for entry in entries) or len(set(entries))!=len(entries)):
            return False
    return True


def trigger_explanation(items):
    prefix=next((row for row in items if row.get("tool")=="trigger" and row["label"]=="Vendor trigger"),None)
    if not prefix:
        return None
    facts = {row["label"]:row for row in items if row.get("tool")=="trigger" and row.get("pack")==prefix.get("pack")}
    text = {
        "Dormant account reactivation":"The account became active after a prolonged period of inactivity.",
        "High cash deposit activity":"The monitoring rule flagged the amount of cash deposited during the review window.",
        "Rapid movement of funds":"The monitoring rule flagged the speed of the observed fund movements.",
        "Repeated inbound transfers":"The monitoring rule flagged repeated inbound transfers during the review window.",
        "Unusual channel activity":"The monitoring rule flagged activity in a transaction channel.",
    }.get(prefix["text"], f"The vendor rule recorded the following trigger: {prefix['text']}.")
    observed, threshold, unit = [facts.get(name,{}).get("text","") for name in
                                ("Vendor observed activity","Fictional vendor threshold","Trigger measurement unit")]
    fmt = (lambda v: currency(str(v))) if unit=="INR" else (lambda v: f"{v:f} {unit[:-1] if v==1 and unit.endswith('s') else unit}".strip())
    try:
        seen, limit = Decimal(observed), Decimal(threshold)
        text += f" The observed {'inactivity' if unit=='days' else 'value'} was {fmt(seen)}."
        if seen>limit:
            text += f" It exceeded the fictional vendor threshold of {fmt(limit)} by {fmt(seen-limit)}."
        else:
            text += f" The recorded fictional vendor threshold was {fmt(limit)}."
    except InvalidOperation:
        try:
            limit = Decimal(threshold)
            text += f" The available records do not establish the observed value. The recorded fictional vendor threshold was {fmt(limit)}."
        except InvalidOperation:
            text += " The available records do not establish both the observed value and the threshold."
    ids=[row["id"] for row in facts.values()]
    start,end=[facts.get(label,{}).get("text") for label in ("Window start (inclusive)","Window end (exclusive)")]
    if start and end and start[:4].isdigit() and end[:4].isdigit():
        text+=f" The review window ran from {readable_text(start)} until {readable_text(end)} (end excluded)."
    activity = facts.get("Monitored activity")
    if activity:
        text = readable_text(activity["text"]) + " " + text
    return {"text":text,"evidence_ids":ids,"kind":"fact"}


def narrative(items, composition=None, *, intent=None):
    composition = composition or {}
    focus = set(composition.get("focus",[]))
    rows = sorted(items,key=lambda row: row["id"] not in focus) if focus else items
    if any(row.get("tool") == "movements" for row in rows):
        rows = sorted(rows,key=lambda row: row.get("tool") != "movements")
    trigger = trigger_explanation(items)
    if trigger and intent == "issue":
        trigger["text"] = "The activity to investigate is the exception highlighted by the monitoring rule. " + trigger["text"]
    scope_row = next((row for row in items if row.get("tool") == "scope" and row.get("label") == "Scope boundary"), None)
    clauses = [{"text": readable_text(scope_row["text"].strip()), "evidence_ids": [scope_row["id"]], "kind": "limitation"}] if scope_row else []
    if trigger:
        clauses.append(trigger)
    seen = {scope_row["text"].strip()} if scope_row else set()
    for row in rows:
        if (trigger and row.get("tool") == "trigger") or row is scope_row:
            continue
        message = row["text"].strip().replace("Period:", "Period (UTC):")
        if not message or message in seen or (not intent and len(items)>1 and message=="No recorded gap in the selected evidence pack."):
            continue
        seen.add(message)
        label=row["label"].lower()
        kind=("limitation" if any(part in label for part in ("unavailable","limitation","uncovered","different evidence")) else
              "comparison" if "comparison" in label or "earlier credits" in label else "fact")
        if composition.get("lead")=="review" and "recorded human disposition" in label:
            message="The reviewed decision records: "+message
        if label.startswith("kyc verification report") and not message.lower().startswith(label):
            message="The KYC report records: "+message
        if intent in {"guidance","discrepancy"}:
            if row.get("tool") == "gaps" and label == "evidence limitation":
                message = "Start by checking this case evidence gap: " + message
            if row.get("tool") == "policies" and row.get("document"):
                message = f"Use the {row['label']} for verification. {message}"
        clauses.append({"text":readable_text(message),"evidence_ids":[row["id"]],"kind":kind})
    if not trigger and composition.get("lead")=="comparison":
        clauses.sort(key=lambda part:part["kind"]!="comparison")
    elif not trigger and not scope_row and not intent and len(clauses)>1:
        clauses.sort(key=lambda part:part["kind"]=="limitation")
    kyc_state = next((state for state,words,statuses in (
        ("missing",("missing or could not be linked","could not be validated","no kyc pdf","missing from the linked case inventory"),set()),
        ("conflicting",("sources disagree","kyc: conflicting"),{"Conflicting"}),
        ("stale",("older than 90 days","kyc: stale"),{"Stale"}),
    ) if any((row.get("document") or {}).get("kind")=="kyc" and (row.get("document") or {}).get("status") in statuses
             or "kyc" in row["text"].lower() and any(word in row["text"].lower() for word in words) for row in items)),None)
    eligible = {
        "kyc": kyc_state is not None,
        "transaction_window": any(row.get("tool") in ("trigger","transactions") for row in items),
        "documents": any(row.get("document") for row in items),
        "relationships": any(row.get("tool")=="relationships" for row in items),
    }
    checks = [CHECK_TEXT[key] for key in composition.get("checks", []) if key!="kyc" and eligible[key]]
    if kyc_state and not any(row["label"]=="Missing KYC guidance" for row in items):
        checks.append({
            "missing":"Obtain the required KYC record or verify its case linkage through the authorised process.",
            "conflicting":"Compare the conflicting fields, verification dates and versions of both KYC records.",
            "stale":"Check whether an updated KYC record is available and verify its effective date.",
        }[kyc_state])
    clauses = assemble_prose(clauses,composition.get("prose"))
    # Preserve related sources and all material details in the disclosure.
    return {"direct":clauses[:1],"supporting":clauses[1:],"verification_steps":checks}
