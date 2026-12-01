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
CITATION_GROUP = re.compile(r"\[\[?(E\d{2}(?:\s*,\s*E\d{2})*)\]?\]|\((E\d{2}(?:\s*,\s*E\d{2})*)\)")
E_TOKEN = re.compile(r"\b(E\d{2})\b")
PROSE_PATTERN = re.compile(
    r"(?:\[\[E\d{2}\]\](?:(?:\n| (?:Separately|In addition|For context|For verification), )\[\[E\d{2}\]\]){0,7})"
)
PROHIBITED_PROSE = re.compile(
    r"(?i)\b(?:launder(?:ed|ing|er)?|money laundering|smurfing|structuring|guilty|fraudulent|criminal|illicit|"
    r"proceeds of crime|risk score|recommend(?:s|ed|ing)?\s+(?:closing|closure|escalat(?:e|ing|ion))|"
    r"should\s+(?:close|escalate)|must\s+(?:close|escalate)|file\s+(?:an?\s+)?(?:str|sar|finnet)|"
    r"prepare\s+(?:an?\s+)?(?:str|sar)|submit\s+(?:an?\s+)?(?:str|sar)|"
    r"confirm(?:s|ed)?\s+suspicion|is\s+suspicious|appears\s+suspicious|indicates\s+suspicious|deemed\s+suspicious)\b"
)
SAFE_NEGATION = re.compile(r"(?i)\b(?:does not|do not|cannot|did not)\s+establish\b[^.\n]{0,70}\bsuspicious\b")
PROHIBITED_IDENTIFIERS = re.compile(
    r"\b(?:SYN-[ACL]-\d+|ALT-\d+|TX-\d+|ID-CHECK-\d+|CP-[A-F0-9]{10}|DOC-\d{3}-[A-Z0-9-]+|\d{10,})\b|"
    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
    re.I,
)
NUMERIC_TOKEN = re.compile(r"\b\d[\d,]*(?:\.\d+)?\b")
LIMITATION_MARKERS = (
    "unavailable", "limitation", "uncovered", "restricted", "missing", "stale",
    "conflicting", "sources disagree", "incomplete", "partial extract", "does not establish",
    "do not establish", "cannot be completed", "unverified", "remains unmeasured",
)


def valid_prose(text, selected):
    if not isinstance(text,str) or len(text)>320 or not PROSE_PATTERN.fullmatch(text):
        return False
    refs = ANCHOR.findall(text)
    return len(set(refs))==len(refs) and set(refs)<=set(selected)


def _strip_citations(text):
    cleaned = CITATION_GROUP.sub("", text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned)
    return cleaned.strip()


def _citation_ids(text):
    ids = []
    for match in CITATION_GROUP.finditer(text):
        group = match[1] or match[2] or ""
        for eid in E_TOKEN.findall(group):
            if eid not in ids:
                ids.append(eid)
    return ids


def _normalize_typography(text):
    return text.replace("\u2011", "-").replace("\xa0", " ").replace("\u202f", " ").replace("\u2009", " ")


def _is_limitation_row(row):
    if row.get("tool") == "policies":
        return False
    text = row.get("text", "").lower()
    label = row.get("label", "").lower()
    if text.strip() == "no recorded gap in the selected evidence pack.":
        return False
    if row.get("tool") == "gaps":
        return True
    return any(marker in label for marker in ("unavailable", "limitation", "uncovered", "different evidence")) or any(
        marker in text for marker in (
            "restricted by account entitlement", "missing or could not be linked", "sources disagree",
            "older than 90 days", "incomplete", "partial extract", "cannot be completed",
            "verification status: unverified", "remains unmeasured",
        )
    )


def _grounded_numbers(text):
    tokens = set()
    norm = _normalize_typography(text)
    for candidate in (norm, readable_text(norm)):
        scrubbed = re.sub(r"\b(?:POL-\d+|SRC-[A-Z0-9]+|VND-\d+|DOC-\d+[A-Z0-9-]*|v\d+|p\.\d+)\b", " ", candidate, flags=re.I)
        scrubbed = CITATION_GROUP.sub(" ", scrubbed)
        iso_dates = []
        for iso in re.findall(r"\b(20\d\d)-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?\b", candidate):
            iso_dates.append(date(int(iso[0]), int(iso[1]), int(iso[2])))
            for part in iso:
                if part:
                    try:
                        tokens.add(Decimal(int(part)))
                    except InvalidOperation:
                        pass
        for idx in range(len(iso_dates) - 1):
            span = abs((iso_dates[idx + 1] - iso_dates[idx]).days)
            if span:
                tokens.add(Decimal(span))
        for raw in NUMERIC_TOKEN.findall(scrubbed):
            try:
                tokens.add(Decimal(raw.replace(",", "")).normalize())
            except InvalidOperation:
                pass
    return tokens


def _prose_blocks(text):
    raw_lines = [_normalize_typography(line).strip() for line in text.strip().splitlines() if line.strip()]
    blocks = []
    pending_heading = None
    for line in raw_lines:
        clean_line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        clean_line = re.sub(r"^[-*•]\s+", "", clean_line).strip()
        if not clean_line:
            continue
        if len(clean_line) <= 64 and clean_line.endswith(":") and not _citation_ids(clean_line):
            pending_heading = clean_line
            continue
        if pending_heading:
            clean_line = f"{pending_heading} {clean_line}"
            pending_heading = None
        blocks.append(clean_line)
    if pending_heading:
        blocks.append(pending_heading)
    return blocks


def valid_grounded_prose(text, selected, evidence):
    if not isinstance(text, str):
        return False
    stripped = text.strip()
    if len(stripped) < 20 or len(stripped) > 2000:
        return False
    scrubbed_neg = SAFE_NEGATION.sub("does not establish issue", stripped)
    if PROHIBITED_PROSE.search(scrubbed_neg) or PROHIBITED_IDENTIFIERS.search(stripped):
        return False
    selected_set = set(selected)
    by_id = {row["id"]: row for row in evidence if row["id"] in selected_set}
    blocks = _prose_blocks(stripped)
    if not blocks or len(blocks) > 12:
        return False
    all_cited = set()
    for block in blocks:
        cites = _citation_ids(block)
        if not cites or not set(cites) <= selected_set:
            return False
        all_cited.update(cites)
        allowed_nums = set()
        iso_dates = []
        for eid in cites:
            row = by_id.get(eid)
            if row:
                src_text = row.get("safe") or row.get("text", "")
                allowed_nums |= _grounded_numbers(src_text)
                for y, m, d in re.findall(r"\b(20\d\d)-(\d{2})-(\d{2})\b", _normalize_typography(src_text)):
                    iso_dates.append(date(int(y), int(m), int(d)))
        for idx in range(len(iso_dates)):
            for jdx in range(idx + 1, len(iso_dates)):
                span = abs((iso_dates[jdx] - iso_dates[idx]).days)
                if span:
                    allowed_nums.add(Decimal(span))
        check_text = _normalize_typography(CITATION_GROUP.sub(" ", block))
        check_text = re.sub(r"^\d+\.\s+", "", check_text)
        check_text = re.sub(r"(?<![\d.])(?:\([1-9]\)|[1-9]\))(?=\s+[A-Za-z])", " ", check_text)
        check_text = re.sub(r"\b(?:POL-\d+|VND-\d+|v\d+|p\.\d+)\b", " ", check_text, flags=re.I)
        for raw in NUMERIC_TOKEN.findall(check_text):
            try:
                num = Decimal(raw.replace(",", "")).normalize()
            except InvalidOperation:
                return False
            if num not in allowed_nums:
                return False
    limitation_ids = {eid for eid, row in by_id.items() if _is_limitation_row(row)}
    if len(limitation_ids) <= 6 and not limitation_ids <= all_cited:
        return False
    return True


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


def assemble_grounded_clauses(items, prose):
    """Convert validated conversational prose with inline [E##] markers into rendered UI clauses."""
    by_id = {row["id"]: row for row in items}
    clauses = []
    for block in _prose_blocks(prose):
        cites = [eid for eid in _citation_ids(block) if eid in by_id]
        clean = _strip_citations(block)
        if not clean or not cites:
            continue
        cited_rows = [by_id[eid] for eid in cites]
        if all(_is_limitation_row(row) for row in cited_rows):
            kind = "limitation"
        elif any("comparison" in row.get("label", "").lower() or "earlier credits" in row.get("label", "").lower()
                 for row in cited_rows):
            kind = "comparison"
        else:
            kind = "fact"
        clauses.append({"text": readable_text(clean), "evidence_ids": cites, "kind": kind})
    return clauses


def currency(value):
    whole, decimal = f"{Decimal(value.replace(',', '')):,.2f}".split(".")
    sign = "−" if whole.startswith("-") else ""
    digits = whole.lstrip("-").replace(",", "")
    head = re.sub(r"\B(?=(\d{2})+(?!\d))", ",", digits[:-3])
    return sign + "₹" + ((head + ",") if head else "") + digits[-3:] + "." + decimal


def readable_text(text):
    text = _normalize_typography(text)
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
    prose = composition.get("prose")
    if prose and not PROSE_PATTERN.fullmatch(prose):
        grounded = assemble_grounded_clauses(items, prose)
        if grounded:
            clauses = grounded
        else:
            clauses = assemble_prose(clauses, prose)
    else:
        clauses = assemble_prose(clauses, prose)
    # Preserve related sources and all material details in the disclosure.
    return {"direct":clauses[:1],"supporting":clauses[1:],"verification_steps":checks}
