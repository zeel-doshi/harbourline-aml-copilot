"""Build readable, source-linked answers from verified evidence and bounded model composition."""

from datetime import date, datetime, timezone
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
CITATION_GROUP = re.compile(r"\[\s*\[?(E\d{2}(?:\s*,\s*E\d{2})*)\]?\s*\]|\(\s*(E\d{2}(?:\s*,\s*E\d{2})*)\s*\)")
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
    text = re.sub(r"(?<=\d)[\xa0\u202f\u2009](?=\d{3}(?:\b|[.,]))", ",", text)
    return text.replace("\u2011", "-").replace("\xa0", " ").replace("\u202f", " ").replace("\u2009", " ")


def _is_limitation_row(row):
    if row.get("tool") == "policies":
        return False
    text = row.get("text", "").lower()
    label = row.get("label", "").lower()
    if text.strip().startswith("no recorded gap in the selected evidence pack"):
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
        if re.fullmatch(r"[-|:\s]{3,}", line):
            continue
        is_heading_fmt = bool(re.match(r"^#{1,4}\s+", line) or (line.startswith("**") and line.endswith("**") and "**" not in line[2:-2]))
        clean_line = re.sub(r"^#{1,4}\s+", "", line)
        clean_line = re.sub(r"\*\*([^*]+)\*\*", r"\1", clean_line)
        clean_line = re.sub(r"^[-*•]\s+", "", clean_line).strip()
        clean_line = re.sub(r"^\d+\.\s+", "", clean_line).strip()
        if not clean_line:
            continue
        if blocks and not _strip_citations(clean_line) and _citation_ids(clean_line):
            blocks[-1] = f"{blocks[-1]} {clean_line}"
            continue
        if not _citation_ids(clean_line) and len(clean_line) <= 80 and (clean_line.endswith(":") or is_heading_fmt):
            pending_heading = clean_line if clean_line.endswith(":") else f"{clean_line}:"
            continue
        if pending_heading:
            clean_line = f"{pending_heading} {clean_line}"
            pending_heading = None
        blocks.append(clean_line)
    if pending_heading:
        blocks.append(pending_heading)
    return blocks


MONTH_MAP = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
             "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def _extract_dates_in_text(text):
    found = []
    for y, m, d in re.findall(r"\b(20\d\d)-(\d{2})-(\d{2})\b", text):
        try:
            found.append(date(int(y), int(m), int(d)))
        except ValueError:
            pass
    for d, mon, y in re.findall(r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(20\d\d)\b", text, re.I):
        try:
            found.append(date(int(y), MONTH_MAP[mon[:3].lower()], int(d)))
        except ValueError:
            pass
    for mon, d, y in re.findall(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2}),?\s+(20\d\d)\b", text, re.I):
        try:
            found.append(date(int(y), MONTH_MAP[mon[:3].lower()], int(d)))
        except ValueError:
            pass
    return found


def _extract_decimals(text):
    vals = []
    scrubbed = CITATION_GROUP.sub(" ", _normalize_typography(text))
    for match in NUMERIC_TOKEN.finditer(scrubbed):
        try:
            vals.append((match.start(), Decimal(match[0].replace(",", "")).normalize()))
        except InvalidOperation:
            pass
    return vals


def extract_canonical_facts(evidence):
    observed = threshold = unit = None
    postings = []
    no_recorded_gap = False
    for row in evidence:
        label = (row.get("label") or "").lower()
        text = row.get("text") or ""
        safe = row.get("safe") or text
        body = safe if safe else text
        if label == "vendor observed activity" or body.lower().startswith("vendor observed activity:"):
            raw = body.split(":", 1)[-1] if ":" in body else text
            try:
                observed = Decimal(raw.replace(",", "").strip()).normalize()
            except InvalidOperation:
                pass
        elif label == "fictional vendor threshold" or body.lower().startswith("fictional vendor threshold:"):
            raw = body.split(":", 1)[-1] if ":" in body else text
            try:
                threshold = Decimal(raw.replace(",", "").strip()).normalize()
            except InvalidOperation:
                pass
        elif label == "trigger measurement unit" or body.lower().startswith("trigger measurement unit:"):
            raw = body.split(":", 1)[-1] if ":" in body else text
            unit = raw.strip()
        elif "no recorded gap in the selected evidence pack" in body.lower():
            no_recorded_gap = True
        for source_str in (text, safe):
            for direction, raw_amt, raw_ts in re.findall(
                    r"(?i)\b(credit|debit)\s+of\s+(?:INR\s+|₹\s*)?(\d[\d,]*\.\d{2})\s+at\s+(20\d\d-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[+-]\d{2}:\d{2}|Z))",
                    source_str):
                try:
                    dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                    dt_ist = dt.astimezone(IST)
                    amt = Decimal(raw_amt.replace(",", "")).normalize()
                    postings.append({
                        "direction": direction.lower(), "amount": amt,
                        "dt_utc": dt, "dt_ist": dt_ist,
                        "utc_date": dt.date(), "ist_date": dt_ist.date(),
                    })
                except (ValueError, InvalidOperation):
                    pass
            for direction, raw_amt, day, mon, yr, hh, mm in re.findall(
                    r"(?i)\b(credit|debit)\s+of\s+(?:INR\s+|₹\s*)?(\d[\d,]*\.\d{2})\s+at\s+(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(20\d\d),\s*(\d{2}):(\d{2})\s+IST\b",
                    source_str):
                try:
                    dt_ist = datetime(int(yr), MONTH_MAP[mon[:3].lower()], int(day), int(hh), int(mm), tzinfo=IST)
                    dt_utc = dt_ist.astimezone(timezone.utc) if hasattr(IST, "utcoffset") else dt_ist
                    amt = Decimal(raw_amt.replace(",", "")).normalize()
                    postings.append({
                        "direction": direction.lower(), "amount": amt,
                        "dt_utc": dt_utc, "dt_ist": dt_ist,
                        "utc_date": dt_utc.date(), "ist_date": dt_ist.date(),
                    })
                except (ValueError, InvalidOperation):
                    pass
    return {"observed": observed, "threshold": threshold, "unit": unit, "postings": postings, "no_recorded_gap": no_recorded_gap}


BELOW_REL = re.compile(r"(?i)\b(?:fell\s+below|below|under|less\s+than|lower\s+than|within|did\s+not\s+exceed|does\s+not\s+exceed|not\s+exceed|short\s+of|beneath)\b")
ABOVE_REL = re.compile(r"(?i)\b(?:exceeded|exceeds|exceeding|above|over|surpassed|surpasses|higher\s+than|greater\s+than|more\s+than)\b")
CLOCK_TIME = re.compile(r"(?i)(?:\b(?:[01]?\d|2[0-3]):[0-5]\d\b|\b(?:[01]?\d|2[0-3])\s*(?:hrs|am|pm)\b|\bat\s+\d{1,2}\s+hours?\b)")
TIMEZONE_TAG = re.compile(r"\b(?:IST|UTC)\b")
NEGATION_PREFIX = re.compile(r"(?i)\b(?:does\s+not|do\s+not|cannot|can\s+not|did\s+not|not|no|without|neither|nor|never)\b")
FALSE_COMPLETE = re.compile(
    r"(?i)(?:\b(?:evidence|records?|documentation|pack)\s+(?:is|are)\s+(?:fully\s+)?complete\b|"
    r"\b(?:proves?|confirms?|establishes?)\s+(?:that\s+)?(?:the\s+)?(?:evidence|records?)\s+(?:is|are)\s+complete\b|"
    r"\bnothing\s+is\s+missing\b|"
    r"\bno\s+missing\s+evidence\b)"
)
FALSE_CAUSATION = re.compile(
    r"(?i)(?:\bsame\s+(?:funds|money)\s+(?:moved|were\s+transferred|was\s+transferred)\b|"
    r"\b(?:establishes?|confirms?|proves?)\s+(?:the\s+)?(?:counterparty\s+identity|common\s+ownership|same\s+counterparty)\b|"
    r"\b(?:same\s+counterparty)\b)"
)
UNSUPPORTED_INCOME_INFERENCE = re.compile(
    r"(?i)\b(?:recorded|account)\s+turnover\b.{0,70}\b(?:inconsistent|not aligned|misaligned|not consistent)\b"
    r".{0,50}\b(?:income|earnings)\b"
)
UNSUPPORTED_RULE_ATTRIBUTION = re.compile(
    r"(?i)\b(?:trigger(?:ed|s|ing)|met|breached)\s+(?:the\s+|a\s+)?(?:vendor\s+)?rule\b"
    r".{0,65}\b(?:compares?|comparing|against)\b.{0,55}\b(?:declared\s+)?(?:income|earnings)\b"
)


def validate_financial_semantics(prose, evidence, *, intent=None, all_cited=None):
    facts = extract_canonical_facts(evidence)
    obs, thr = facts["observed"], facts["threshold"]
    postings = facts["postings"]
    credit_amts = {p["amount"] for p in postings if p["direction"] == "credit"}
    debit_amts = {p["amount"] for p in postings if p["direction"] == "debit"}
    credit_only = credit_amts - debit_amts
    debit_only = debit_amts - credit_amts
    unique_postings = {p["amount"]: p for p in postings if sum(1 for x in postings if x["amount"] == p["amount"]) == 1}

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", _normalize_typography(prose)) if s.strip()]
    for sent in sentences:
        clean_sent = CITATION_GROUP.sub(" ", sent)
        low = clean_sent.lower()
        if UNSUPPORTED_INCOME_INFERENCE.search(clean_sent) or UNSUPPORTED_RULE_ATTRIBUTION.search(clean_sent):
            return False
        # 1. Explicit timezone required on any clock time
        if CLOCK_TIME.search(clean_sent) and not TIMEZONE_TAG.search(clean_sent):
            return False
        # 2. No false completeness from "no recorded gap"
        for m in FALSE_COMPLETE.finditer(clean_sent):
            prefix = clean_sent[max(0, m.start() - 50):m.start()]
            local_prefix = re.split(r"[,;]|\b(?:so|therefore|meaning|thus|hence)\b", prefix, flags=re.I)[-1]
            suffix = clean_sent[m.end():min(len(clean_sent), m.end() + 45)]
            if not NEGATION_PREFIX.search(local_prefix) and "in the selected evidence pack" not in suffix.lower():
                return False
        # 3. No inferred counterparty identity, same-funds movement, or common ownership from timing
        for m in FALSE_CAUSATION.finditer(clean_sent):
            prefix = clean_sent[max(0, m.start() - 60):m.start()]
            local_prefix = re.split(r"[,;]|\b(?:so|therefore|meaning|thus|hence)\b", prefix, flags=re.I)[-1]
            if not NEGATION_PREFIX.search(local_prefix):
                return False
        # 4. Threshold comparison direction check
        if obs is not None and thr is not None and obs != thr and "baseline" not in low and "routine" not in low:
            decs = _extract_decimals(clean_sent)
            obs_pos = [pos for pos, val in decs if val == obs]
            thr_pos = [pos for pos, val in decs if val == thr]
            thr_word = re.search(r"(?i)\b(?:threshold|limit)\b", clean_sent)
            if obs_pos and (thr_pos or thr_word):
                op = obs_pos[0]
                tp = thr_pos[0] if thr_pos else thr_word.start()
                lo, hi = min(op, tp), max(op, tp)
                between = clean_sent[lo:hi]
                between_cmp = re.sub(
                    r"(?i)\b(?:fell\s+)?within\s+(?:the\s+|this\s+|that\s+)?[^,.]{0,55}\b(?:window|period|timeframe|review|range|extract|days?)\b",
                    " ",
                    between,
                )
                if obs > thr:
                    if op < tp and BELOW_REL.search(between_cmp):
                        return False
                    if tp < op and ABOVE_REL.search(between_cmp) and not BELOW_REL.search(between_cmp):
                        return False
                else:
                    if op < tp and ABOVE_REL.search(between_cmp):
                        return False
                    if tp < op and BELOW_REL.search(between_cmp) and not ABOVE_REL.search(between_cmp):
                        return False
        # 5. Per-clause direction and IST calendar date checks
        clauses = [c.strip() for c in re.split(r",|;|\bfollowed\b", clean_sent) if c.strip()]
        for clause in clauses:
            c_decs = {val for _, val in _extract_decimals(clause)}
            c_credit_only = c_decs & credit_only
            c_debit_only = c_decs & debit_only
            has_credit_w = bool(re.search(r"(?i)\b(?:credit|credits|incoming|inbound|deposit|deposits|received)\b", clause))
            has_debit_w = bool(re.search(r"(?i)\b(?:debit|debits|outgoing|outbound|withdrawal|withdrawals|sent)\b", clause))
            if c_credit_only and not c_debit_only and has_debit_w and not has_credit_w:
                return False
            if c_debit_only and not c_credit_only and has_credit_w and not has_debit_w:
                return False
            dates_in_clause = _extract_dates_in_text(clause)
            if dates_in_clause and "utc" not in clause.lower():
                for amt in c_decs:
                    posting = unique_postings.get(amt)
                    if posting and posting["ist_date"] != posting["utc_date"]:
                        if posting["utc_date"] in dates_in_clause and posting["ist_date"] not in dates_in_clause:
                            return False
    # 6. Multi-part guidance completeness check
    if intent == "guidance" and all_cited is not None:
        guidance_ids = {row["id"] for row in evidence if row.get("tool") in {"policies", "gaps", "relationships"} and _is_limitation_row(row) or row.get("tool") == "policies"}
        if guidance_ids and not (all_cited & guidance_ids):
            return False
    return True


def valid_grounded_prose(text, selected, evidence, *, intent=None):
    if not isinstance(text, str):
        return False
    stripped = text.strip()
    if len(stripped) < 20 or len(stripped) > 4500:
        return False
    scrubbed_neg = SAFE_NEGATION.sub("does not establish issue", stripped)
    if PROHIBITED_PROSE.search(scrubbed_neg) or PROHIBITED_IDENTIFIERS.search(stripped):
        return False
    selected_set = set(selected)
    by_id = {row["id"]: row for row in evidence if row["id"] in selected_set}
    blocks = _prose_blocks(stripped)
    if not blocks or len(blocks) > 16:
        return False
    all_cited = set()
    for block in blocks:
        cites = _citation_ids(block)
        if not cites or not set(cites) <= selected_set:
            return False
        all_cited.update(cites)
        allowed_nums = set()
        iso_dates = []
        cited_tools = {by_id[eid].get("tool") for eid in cites if eid in by_id and by_id[eid].get("tool")}
        block_scope_ids = list(dict.fromkeys([*cites, *(eid for eid, row in by_id.items() if row.get("tool") in cited_tools)]))
        for eid in block_scope_ids:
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
    if not validate_financial_semantics(stripped, list(by_id.values()), intent=intent, all_cited=all_cited):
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


def readable_timestamps(text):
    """Convert ISO timestamps to explicit IST while keeping ASCII INR for model tokenization."""
    text = _normalize_typography(text)
    def stamp(match):
        iso = match[0]
        try:
            if "T" in iso:
                dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
                return dt.astimezone(IST).strftime("%d %b %Y, %H:%M IST")
            return date.fromisoformat(iso).strftime("%d %b %Y")
        except ValueError:
            return iso
    return re.sub(r"\b20\d\d-\d\d-\d\d(?:T\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))?\b", stamp, text)


def readable_text(text):
    text = readable_timestamps(text)
    return re.sub(r"\bINR (-?\d[\d,]*(?:\.\d{2})?)\b", lambda m: currency(m[1]), text)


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
    if intent == "guidance" and not composition.get("prose"):
        def guidance_priority(part):
            text_low = part["text"].lower()
            if part["kind"] == "limitation" and "no recorded gap" not in text_low:
                return 0
            if "monitoring rule" in text_low or "vendor rule" in text_low or "incoming" in text_low:
                return 1
            if text_low.startswith("use the ") or "verification" in text_low or "reconcile" in text_low:
                return 2
            return 3
        clauses.sort(key=guidance_priority)
    elif not trigger and composition.get("lead")=="comparison":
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
