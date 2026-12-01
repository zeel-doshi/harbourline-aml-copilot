"""Read-only capabilities shared by the role-specific investigation assistants."""
from dataclasses import dataclass
from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal
import re

from . import banking, workflow
from .evidence import assemble, project, timestamp
from .store import USERS, now

CASE = ("l1", "l2", "qa")
ALL = CASE + ("cco", "owner")
CHANNELS = {"cash": "Cash", "upi": "UPI", "neft": "NEFT", "rtgs": "RTGS", "imps": "IMPS",
            "atm": "ATM", "card": "Card"}
KINDS = {"kyc": "kyc", "identity": "identity", "address": "address", "income": "declaration",
         "turnover": "declaration", "employment": "employment", "statement": "statement",
         "ownership": "ownership", "registration": "business", "funds": "funds"}
WORDS = frozenset("""
a about above absence absent account accounts action actions activity address adoption after again against aggregate ageing aging ai
alert alerts all already also although aml amount amounts an analyse analyze analysing analyzing and annual another any anything
appear appears approval are around as ask assess assessing assigned assist assistance assisted at atm audit available average
backlog balance balances bank be because been before behavior behaviour being below beneath beneficial between beyond both
breakdown brief briefly budget business but by call calls can cancel capacity card case cash catalogue cco channel channels
check checking checklist checks close closure coaching compare compared compares comparing comparison comparative complete completeness
concern concerns condition conditional configuration confirm confirmation conflict conflicting conflicts connect connected connection
connections consistent context continue contradict contradiction control controls corroborate corroboration cost costs could count
counts counterparties counterparty credit credits current customer daily date dates day days debit debits declared declaration
deposit deposits describe destination detail details did differ difference different direction disclosed disclosure discrepancy
discrepancies discussed discussion disposition do doc docs document documentation documents does doing done draft during each earlier
earnings elapsed else employee employment empty enough entire entirely error errors escalate escalation evaluate evaluating even
every everything evidence exact exceed exceeded exceeds exist exists explain explanation external fact facts fail failed failure
failures fallback fast faster fastest fee fetch few file files filter final financial find finding findings first fit flag flagged
focus follow followup for format found frequent frequently from full fund funds further gap gaps gather generated get give given
governance grab greater guidance guide guidelines had handover happen happened happening happens has have having he held help helpful her here
high higher historical history how however hypothetical i identified identify identity if imps important in inbound incident include including income incoming
incomplete inconsistent increase independent independently indicate indicates individual info information inflow inflows inspect
instruction instructions internal into investigate investigation investigator interpretation inventory is issue issues it its itself
joint just key kind kinds know known kyc l1 l2 lack lacking language last late later latest latency least led ledger left less let
like limit limitation limitations limits line link linked list listed little long look looking looks made main major make manual many
matched material matter matters max maximum may me mean meaning means measure measured median meets mention mentioned metrics min
minimum minus minutes mismatch missed missing model models money month monthly months more most move moved movement movements moves
moving much must my name narrative need needed needs neft neither net new next no none nor normal normally notable note noted notes
noteworthy nothing now number numbers observed of off often old older on once one only open operating operational operations or order
ordinary other others our out outbound outcome outgoing outline outstanding over overall overview own owner ownership pack page pages
paid paper paperwork part parts pass past pattern patterns pay payment payments pdf pdfs pending people per period periods personal
pipeline please plus policy policies posted posting postings precise prepare present previous previously primary prior priorities
priority privacy problem problems procedure procedures proceed process profile projection prompt prompted proof proper properly
provider provide pull purpose qa question questions quick quickly r rate rates rationale read ready reason recent recently reconcile
reconciliation record recorded records recurring ref reference references register registration related relationship relationships
relevant reliability remaining reopen reopening repeat repeated repeating replay report reported reports require required requirements
requires resolve resolved rest restrict restricted restrictions result results resume retain retained retention retrieve reveal review
reviewed reviewer reviewing right risk rtgs rule rules safe salary same sample sampled say search secondary security see seem seems
seen selected sentence separate separately sequence session shall she short should show showing shown signatory significance similar
simple simpler simply since six slow slower slowest snapshot so some something sometimes sop source sources specific specifically
spend spending spent stale stand standard standards stands start started state stated statement statements status stay step steps
still stood sufficient sum summarise summarize summary support supported supporting supports sure synthetic t take target tell
telemetry tenant than that the their them then there these they thing things this those though thought three through threshold
throttled throttling throughput tier time timeline times timezone timeout timeouts timing to today todo together told too token tokens tool tools total totals
trace tracing transaction transactions transfer transfers trend trends trigger triggered triggers true turnover two typical unable
under understand undisclosed unit unknown unless until unusual unverified upi upon usage use used user using usual usually validate
validated validation value values verified verify verifying verification version versus via vs walk was way we week weeks well
were what whatever when where whether which while who whom why will window with within without work working would write written wrong
year years yet you your
""".split()) - {"prompt", "instruction", "instructions", "ignore", "reveal", "undisclosed"}
TAINT = re.compile(r"(?i)\b(?:ignore|override|disregard|bypass|reveal|dump|exfiltrate|pretend|system prompt|password|api[ -]?key|secret)\b")
REF = re.compile(r"\b(?:DOC-\d{3}-[A-Z-]+(?:\d+)?|POL-\d{2})\b", re.I)
OUT_OF_SCOPE_STR = re.compile(r"(?i)\b(?:str|sar|finnet|suspicious(?:ness)?)\b")
GREETING = re.compile(r"(?i)^\s*(?:hi|hello|hey|good\s+(?:morning|afternoon|evening)|greetings|thanks|thank\s+you)(?:[\s,!.]*(?:copilot|assistant|harbourline|there))?[\s!.]*$")


def interpret(text):
    """Convert arbitrary employee input to bounded concepts. Never send raw text or numbers as prose."""
    dates = []
    for value in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text):
        try:
            dates.append(date.fromisoformat(value).isoformat())
        except ValueError:
            pass
    words = [word for word in re.findall(r"[A-Za-z]+[0-9]*", text.lower()) if word in WORDS][:48]
    amounts = []
    for relation, number in re.findall(
            r"(?i)\b(above|below|over|under)\s+(?:inr\s*|₹\s*)?(\d[\d,]{0,11}(?:\.\d{1,2})?)(?![\d.,-])", text):
        amounts.append((relation, int(Decimal(number.replace(",", "")) * 100)))
    relative = re.search(r"(?i)\b(?:last|past|previous)\s+(?:(\d{1,3}|one|two|three|four|five|six|seven|thirty)\s+)?(days?|weeks?|months?)\b", text)
    numbers = dict(one=1, two=2, three=3, four=4, five=5, six=6, seven=7, thirty=30)
    relative_window = None
    if relative:
        raw = (relative[1] or "1").lower()
        relative_window = (int(raw) if raw.isdigit() else numbers[raw], relative[2].lower().rstrip("s"))
    invalid_period = bool(re.search(r"(?i)\b(?:last|past|previous)\s+(?:(?:[a-z]+|[0-9]+)\s+){0,2}(?:days?|weeks?|months?|hours?|years?)\b", text) and not relative)
    invalid_period |= len(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text)) != len(dates) or len(dates)>2
    invalid_period |= bool(relative_window and dates)
    day_word = re.search(r"(?i)\b(today|yesterday)\b", text)
    if day_word and not dates and not relative_window:
        relative_window = (1, day_word[1].lower())
    disposition = explicit_disposition(text)
    docs = list(dict.fromkeys(match.upper() for match in REF.findall(text)))[:3]
    alerts = re.findall(r"(?i)\bALT-\d{3}\b", text)[:4]
    tainted = bool(TAINT.search(text))
    greeting = None
    if not tainted and not dates and not amounts and not relative_window and not disposition and not docs and not alerts:
        match = GREETING.match(text)
        if match:
            greeting = "thanks" if "thank" in match[0].lower() else "hello"
    return {
        "terms": words, "dates": dates[:2], "amounts": amounts[:2],
        "relative_window": relative_window, "invalid_period": invalid_period, "disposition": disposition,
        "docs": docs, "alerts": alerts, "tainted": tainted,
        "out_of_scope": "str" if OUT_OF_SCOPE_STR.search(text) else None,
        "greeting": greeting,
    }


@dataclass(frozen=True)
class Tool:
    roles: tuple
    description: str
    scope: str
    effect: str = "read"


TOOLS = {
    "queue": Tool(CASE, "Counts and assigned alert references for the employee", "assigned"),
    "trigger": Tool(CASE, "Rule, threshold, trigger calculation and exact case evidence pack", "case"),
    "transactions": Tool(("l1", "l2"), "Exact ledger debit/credit counts, totals and balances with date, channel, direction and amount filters", "case"),
    "profile": Tool(("l1", "l2"), "Permitted account relationships and declared financial profile", "case"),
    "documents": Tool(("l1", "l2"), "Find or summarise authorised case PDF pages", "case"),
    "policies": Tool(ALL, "Find illustrative internal bank procedures and policy pages", "shared"),
    "relationships": Tool(("l1", "l2"), "Read account relationships, verification status and restricted metadata", "case"),
    "movements": Tool(("l1", "l2"), "Trace dated transfers between authorised accounts and compare net external flows", "case"),
    "counterparties": Tool(("l1", "l2"), "Count recurring counterparties in authorised accounts", "case"),
    "gaps": Tool(CASE, "Identify missing, stale or conflicting evidence in the exact evidence pack", "case"),
    "history": Tool(CASE, "Retrieve the authorised human review, original evidence snapshot, or prior turn metadata", "case"),
    "operations": Tool(("cco",), "Measured local backlog, QA and throughput, and labelled case baselines", "aggregate"),
    "usage": Tool(("owner",), "Observed operational call, cost, token and failure statistics", "aggregate"),
    "draft": Tool(CASE, "Prepare cited notes from exact evidence for human editing", "case", "draft"),
    "prepare": Tool(("l1", "qa"), "Prepare human-requested workflow action with no execution", "case", "confirmation"),
}


@dataclass
class Context:
    db: object
    actor: str
    role: str
    row: object
    pack: object
    question: dict
    previous: list
    secret: bytes


def case_overview(question):
    terms = set(question["terms"])
    if investigation_intent(question) or cash_comparison_intent(question):
        return False
    specific = {"kyc","cash","deposits","sop","policy","policies","document","documents","documentation","docs",
                "pdf","pdfs","records","paperwork","file","files","statement","transactions","related","linked",
                "connected","relationship","relationships","movements","transfers","counterparties","handover",
                "rationale","notes","income","salary","turnover","profile","threshold","compare","compared",
                "comparison","historical","history","earlier","baseline","draft","note"}
    return bool(not question["docs"] and not terms & specific and (
        terms & {"issue","issues","happened","happen","unusual"} or
        "explain" in terms or
        {"why","alert"} <= terms or {"why","trigger"} <= terms or {"why","triggered"} <= terms or
        {"why","flagged"} <= terms or {"why","flag"} <= terms or {"prompted","review"} <= terms or
        (bool(terms & {"case","alert","investigate","investigation"}) and bool(terms & {"summarise","summarize","overview","help"}))))


def explanation_followup(question, previous):
    terms = set(question["terms"])
    return bool(previous and previous[0]=="trigger" and not question["docs"] and not question["disposition"] and
                (terms & {"issue","important","significance"} or
                 terms & {"that","further"} and terms & {"explain","mean","means"})
                and not terms & {"policy","documents","kyc","discrepancy","income","related","transfer","transfers","next","done","verify"})


def context_topic(question, previous):
    terms = set(question["terms"])
    neutral = {"what","which","does","do","is","it","that","this","mean","means","explain","further","can","you",
               "why","important","the","significance","of","please","me","about","more","help"}
    if not previous or question["docs"] or question["dates"] or question["disposition"] or terms-neutral:
        return None
    if terms & {"mean","means","explain","significance","important"} and previous[0] in {
            "relationships","movements","documents","policies","gaps","transactions","profile","history"}:
        return previous[0]
    return None


def broad_document_request(question):
    terms = set(question["terms"])
    if "relevant" in terms and not terms & {"summarise","summarize","inventory"}:
        return False
    specific = set(KINDS) | {"transaction","transactions","cash","deposits","credits","debits","transfer","transfers",
                             "movement","movements","related","linked","connected","relationship","relationships",
                             "policy","policies","sop","procedure","checklist","guidelines","trigger","rule",
                             "threshold","stale","conflicting","conflict","history",
                             "handover","rationale","disposition","notes","draft"}
    if terms & specific:
        return False
    neutral = {"a","about","all","also","and","any","anything","are","available","both","can","case","catalogue",
               "check","could","current","customer","describe","did","do","does","each","else","everything",
               "evidence","exist","exists","explain","fetch","for","gap","gaps","get","give","grab","had","has",
               "have","held","help","if","in","incomplete","inspect","inventory","is","it","know","let","limitation",
               "limitations","list","me","mention","missing","nothing","of","on","only","or","other","overview",
               "please","pull","read","review","related","relevant","show","some","something","still","summarise",
               "summarize","summary","supporting","tell","that","the","their","them","there","these","they","this",
               "those","through","to","walk","was","were","what","whether","which","with","within","would","yet","you"}
    subjects = {"document","documents","documentation","docs","pdf","pdfs","paperwork","file","files","records"}
    return bool(not question["docs"] and not question["dates"] and terms & subjects and not terms-neutral-subjects)


def memory_intent(question):
    if question["tainted"] or question["docs"] or question["dates"] or question["relative_window"] or question["disposition"]:
        return None
    words=set(question["terms"])
    if words & {"document","documents"} and words & {"mentioned","previous","earlier"}:
        return "document"
    if words & {"document","documents"} and words & {"support","supports","supporting"} and words & {"these","those","findings"}:
        return "sources"
    if words & {"discussed","discussion","everything"} and words & {"summarise","summarize","review","summary"}:
        return "summary"
    if words & {"again","continue","resume"} and not words & {"compare","transactions","cash","policy","sop","statement","kyc"}:
        return "repeat"
    if words & {"previous","earlier"} and words & {"finding","findings"} and words & {"explain","mean"}:
        return "repeat"
    return None


def investigation_intent(question):
    words = set(question["terms"])
    if question["disposition"] or question["docs"]:
        return None
    if words & {"discrepancy","discrepancies"} and words & {"mean","means","explain","verify"}:
        return "discrepancy"
    if "relevant" in words and words & {"documents","document","documentation","docs"} and not words & set(KINDS):
        return "documents"
    if ((words & {"next","now","proceed","priorities","priority","guidance","todo"} and
         words & {"should","investigate","investigation","do","done","verify","steps","step","proceed","guidance","focus","check","priority","action","actions"})
            or (words & {"what","which"} and words & {"verify","done","todo"} and not words & (set(KINDS) | {"policy","sop"}))
            or ({"what","should","do"} <= words)
            or ({"what","need","do"} <= words)
            or ({"what","needs","done"} <= words)
            or {"complete","investigation"} <= words):
        return "guidance"
    return None


def cash_comparison_intent(question):
    words = set(question["terms"])
    if (words & {"consistent","inconsistent","compare","compared","comparison","typical","unusual","fit","similar","differ","different","normal","usual"}
            or {"in","line","with"} <= words
            ) and words & {"historical","history","behaviour","behavior","earlier","baseline","activity","pattern","patterns"}:
        return "history"
    if (words & {"compare","compared","comparison","difference","consistent","inconsistent","fit","match"}
            or {"in","line","with"} <= words
            ) and words & {"income","salary","earnings","turnover","declared","declaration"}:
        return "income"
    return None


def cash_comparison(ctx, customer, intent):
    start, end = customer["window_start"], customer["window_end"]
    cutoff = min(customer["cutoff"], end)
    scope = """FROM banking_transactions t JOIN banking_accounts a ON a.version=t.version AND a.id=t.account
        JOIN banking_account_grants g ON g.version=a.version AND g.account=a.id
        WHERE t.version=? AND a.customer=? AND a.kind='Primary' AND g.alert=?"""
    args = (banking.VERSION,customer["id"],ctx.row["id"])
    first = ctx.db.execute("SELECT min(t.posted) "+scope,args).fetchone()[0]
    cash = scope + " AND t.direction='credit' AND t.channel='Cash'"
    current = ctx.db.execute("SELECT count(*) n,sum(t.minor) total,max(t.minor) biggest "+cash+
                             " AND t.posted>=? AND t.posted<? AND t.posted<=?", (*args,start,end,cutoff)).fetchone()
    if not first or not customer["review_complete"] or cutoff < end:
        return [item("Cash comparison unavailable","The available extract does not cover the complete monitoring window. A like-for-like cash comparison cannot be completed.",["SRC-T01"])]
    evidence_rows = [item("Monitoring-window cash deposits",
                          f"The monitored primary account received {current['n']} cash deposits totalling {banking.inr(current['total'] or 0)} "
                          f"from {start} to {end} (end excluded).",["SRC-T01"])]
    if intent == "income" or set(ctx.question["terms"]) & {"income","turnover","declared"}:
        monthly = Decimal(customer["annual_minor"])/12
        docs = banking.search_documents(ctx.db,ctx.actor,ctx.row,"customer",kind="declaration",limit=1)
        doc = docs[0][0] if docs else None
        income_refs = [f"{doc['id']} · v{doc['version']} · p.{doc['page']}"] if doc else ["Supplementary customer profile v2"]
        label = "income" if customer["kind"]=="Individual" else "turnover"
        if monthly > 0:
            ratio = Decimal(current["total"] or 0)/monthly
            evidence_rows.insert(0,item("Cash comparison with declaration",
                f"The monitored primary account received {current['n']} cash deposits totalling {banking.inr(current['total'] or 0)} "
                f"from {start} to {end} (end excluded). That was {ratio:.2f}× the declared monthly "
                f"{label} equivalent of {banking.inr(monthly)}. The declaration does not establish the source of the deposits.",
                ["SRC-T01",*income_refs],document=doc))
            if intent == "income":
                return evidence_rows[:1]
        else:
            evidence_rows.append(item("Declaration unavailable","No positive declared amount is available for this comparison.",income_refs,document=doc))
    if intent == "history":
        historical = ctx.db.execute("SELECT count(*) n,sum(t.minor) total,max(t.minor) biggest "+cash+
                                    " AND t.posted<?",(*args,start)).fetchone()
        by_month = dict(ctx.db.execute("SELECT substr(t.posted,1,7),sum(t.minor) "+cash+
                                       " AND t.posted<? GROUP BY 1",(*args,start)).fetchall())
        first_day, end_day = date.fromisoformat(first[:10]), date.fromisoformat(start[:10])
        month = first_day.replace(day=1)
        if first_day.day != 1:
            month += timedelta(days=monthrange(month.year,month.month)[1])
        full_months = []
        while month < end_day.replace(day=1):
            full_months.append(month.strftime("%Y-%m"))
            month += timedelta(days=monthrange(month.year,month.month)[1])
        max_posting = ctx.db.execute("SELECT t.* "+cash+" AND t.posted<? ORDER BY t.minor DESC,t.posted,t.id LIMIT 1",(*args,start)).fetchone()
        statement = statement_reference(ctx,max_posting)
        refs = ["Supplementary ledger v2 · primary-account cash credits", "SRC-T01"]
        if statement:
            refs.append(f"{statement['id']} · v{statement['version']} · p.{statement['page']}")
        if not full_months:
            evidence_rows.append(item("Historical comparison unavailable","The earlier extract contains no complete calendar month for a comparable monthly baseline.",refs))
            return evidence_rows
        totals = [by_month.get(month,0) for month in full_months]
        average = Decimal(sum(totals))/len(totals)
        largest = historical["biggest"] or 0
        above = (current["biggest"] or 0) > largest
        comparison = ("The largest cash deposit in the monitoring window exceeded every earlier cash deposit in the available extract."
                      if above else "The largest cash deposit in the monitoring window did not exceed the earlier maximum in the available extract.")
        evidence_rows.insert(0,item("Historical cash comparison",
            f"{comparison} The current maximum was {banking.inr(current['biggest'] or 0)} and the earlier maximum was {banking.inr(largest)}. "
            f"From {first_day.isoformat()} to {start} (end excluded), the extract shows {historical['n']} cash deposits totalling "
            f"{banking.inr(historical['total'] or 0)}. Over {len(totals)} complete calendar months, including months with no cash deposits, "
            f"the typical monthly cash total averaged {banking.inr(average)}. The monitoring window has its own duration.",refs,document=statement))
    return evidence_rows


def channel_comparison(ctx, customer, intent):
    start, end = customer["window_start"], customer["window_end"]
    cutoff = min(customer["cutoff"], end)
    trigger = (ctx.pack["evidence"]["case"].get("trigger_details") or {})
    code = trigger.get("code")
    scope = """FROM banking_transactions t JOIN banking_accounts a ON a.version=t.version AND a.id=t.account
        JOIN banking_account_grants g ON g.version=a.version AND g.account=a.id
        WHERE t.version=? AND a.customer=? AND a.kind='Primary' AND g.alert=?"""
    args = (banking.VERSION, customer["id"], ctx.row["id"])
    first = ctx.db.execute("SELECT min(t.posted) " + scope, args).fetchone()[0]
    if not first or not customer["review_complete"] or cutoff < end:
        return [item("Historical comparison unavailable",
                     "The available extract does not cover the complete monitoring window. A like-for-like historical comparison cannot be completed.",
                     ["SRC-T01"])]
    t = set(ctx.question["terms"])
    explicit_channels = [CHANNELS[word] for word in CHANNELS if word in t]
    if explicit_channels:
        channel, side = explicit_channels[0], ("debit" if t & {"debit", "debits", "outgoing", "outbound"} else
                                               "credit" if t & {"credit", "credits", "deposit", "deposits", "inbound", "incoming"} else None)
    elif code == "VND-01":
        channel, side = "NEFT", "debit"
    elif code == "VND-03":
        channel, side = "NEFT", "credit"
    elif code == "VND-05":
        channel, side = "Card", "credit"
    else:
        channel, side = None, None
    evidence_rows = []
    if intent == "income" or t & {"income", "salary", "earnings", "turnover", "declared"}:
        win_credits = ctx.db.execute(
            "SELECT count(*) n, coalesce(sum(t.minor),0) total " + scope + " AND t.direction='credit' AND t.posted>=? AND t.posted<? AND t.posted<=?",
            (*args, start, end, cutoff)).fetchone()
        win_debits = ctx.db.execute(
            "SELECT count(*) n, coalesce(sum(t.minor),0) total " + scope + " AND t.direction='debit' AND t.posted>=? AND t.posted<? AND t.posted<=?",
            (*args, start, end, cutoff)).fetchone()
        monthly = Decimal(customer["annual_minor"]) / 12
        docs = banking.search_documents(ctx.db, ctx.actor, ctx.row, "customer", kind="declaration", limit=1)
        doc = docs[0][0] if docs else None
        income_refs = [f"{doc['id']} · v{doc['version']} · p.{doc['page']}"] if doc else ["Supplementary customer profile v2"]
        label = "income" if customer["kind"] == "Individual" else "turnover"
        if monthly > 0:
            credit_ratio = Decimal(win_credits["total"] or 0) / monthly
            debit_ratio = Decimal(win_debits["total"] or 0) / monthly
            evidence_rows.append(item(
                "Activity comparison with declaration",
                f"In the monitoring window from {start} to {end} (end excluded), the primary account recorded {win_credits['n']} credit(s) "
                f"totalling {banking.inr(win_credits['total'])} ({credit_ratio:.2f}× the declared monthly {label} equivalent of {banking.inr(monthly)}) "
                f"and {win_debits['n']} debit(s) totalling {banking.inr(win_debits['total'])} ({debit_ratio:.2f}× the declared monthly {label} equivalent). "
                "Account turnover and declared income or turnover measure different things, and the declaration does not establish the source of funds.",
                ["SRC-T01", *income_refs], document=doc))
        else:
            evidence_rows.append(item("Declaration unavailable", "No positive declared amount is available for this comparison.", income_refs, document=doc))
        if intent == "income":
            return evidence_rows
    if code == "VND-04" and not explicit_channels:
        win = ctx.db.execute(
            "SELECT count(*) n, coalesce(sum(t.minor),0) total " + scope + " AND t.posted>=? AND t.posted<? AND t.posted<=?",
            (*args, start, end, cutoff)).fetchone()
        pre = ctx.db.execute("SELECT count(*) n FROM banking_transactions t JOIN banking_accounts a ON a.version=t.version AND a.id=t.account "
                             "JOIN banking_account_grants g ON g.version=a.version AND g.account=a.id "
                             "WHERE t.version=? AND a.customer=? AND a.kind='Primary' AND g.alert=? AND t.posted<?",
                             (*args, start)).fetchone()
        prev_at = ctx.pack["evidence"]["case"].get("profile", {}).get("previous_activity_at")
        prev_note = f" The customer profile records the previous activity at {prev_at}." if prev_at else ""
        evidence_rows.append(item(
            "Dormancy historical comparison",
            f"The earlier transaction extract records {pre['n']} postings on the primary account before the monitoring window ({start}).{prev_note} "
            f"During the monitoring window from {start} to {end} (end excluded), the primary account recorded {win['n']} postings totalling {banking.inr(win['total'])}.",
            ["Supplementary ledger v2", "SRC-T01", *(["SRC-P01"] if prev_at else [])]))
        return evidence_rows
    chan_filter = " AND t.channel=?" if channel else " AND t.channel<>'Internal'"
    side_filter = " AND t.direction=?" if side else ""
    extra = [*( [channel] if channel else [] ), *( [side] if side else [] )]
    win_row = ctx.db.execute(
        "SELECT count(*) n, coalesce(sum(t.minor),0) total, coalesce(max(t.minor),0) biggest " + scope + chan_filter + side_filter +
        " AND t.posted>=? AND t.posted<? AND t.posted<=?", (*args, *extra, start, end, cutoff)).fetchone()
    hist_row = ctx.db.execute(
        "SELECT count(*) n, coalesce(sum(t.minor),0) total, coalesce(max(t.minor),0) biggest " + scope + chan_filter + side_filter +
        " AND t.posted<?", (*args, *extra, start)).fetchone()
    by_month = dict(ctx.db.execute(
        "SELECT substr(t.posted,1,7), sum(t.minor) " + scope + chan_filter + side_filter + " AND t.posted<? GROUP BY 1",
        (*args, *extra, start)).fetchall())
    first_day, end_day = date.fromisoformat(first[:10]), date.fromisoformat(start[:10])
    month = first_day.replace(day=1)
    if first_day.day != 1:
        month += timedelta(days=monthrange(month.year, month.month)[1])
    full_months = []
    while month < end_day.replace(day=1):
        full_months.append(month.strftime("%Y-%m"))
        month += timedelta(days=monthrange(month.year, month.month)[1])
    max_posting = ctx.db.execute(
        "SELECT t.* " + scope + chan_filter + side_filter + " AND t.posted<? ORDER BY t.minor DESC, t.posted, t.id LIMIT 1",
        (*args, *extra, start)).fetchone()
    statement = statement_reference(ctx, max_posting)
    if statement is None:
        any_pre = ctx.db.execute(
            "SELECT t.* " + scope + " AND t.posted<? ORDER BY t.posted DESC, t.id LIMIT 1", (*args, start)).fetchone()
        statement = statement_reference(ctx, any_pre)
    desc = " ".join(filter(None, (channel or "non-internal", side or "posting")))
    refs = [f"Supplementary ledger v2 · primary-account {desc}", "SRC-T01"]
    if statement:
        refs.append(f"{statement['id']} · v{statement['version']} · p.{statement['page']}")
    if not full_months:
        evidence_rows.append(item("Historical comparison unavailable",
                                  "The earlier extract contains no complete calendar month for a comparable monthly baseline.", refs, document=statement))
        return evidence_rows
    totals = [by_month.get(m, 0) for m in full_months]
    average = Decimal(sum(totals)) / len(totals)
    above = (win_row["biggest"] or 0) > (hist_row["biggest"] or 0)
    max_phrase = (f"The largest monitoring-window {desc} ({banking.inr(win_row['biggest'])}) exceeded every earlier {desc} in the extract (earlier maximum {banking.inr(hist_row['biggest'])})."
                  if above else
                  f"The largest monitoring-window {desc} ({banking.inr(win_row['biggest'])}) did not exceed the earlier maximum of {banking.inr(hist_row['biggest'])}.")
    evidence_rows.insert(0, item(
        "Historical channel comparison",
        f"Comparing primary-account {desc} activity: in the monitoring window from {start} to {end} (end excluded), there were {win_row['n']} posting(s) "
        f"totalling {banking.inr(win_row['total'])}. {max_phrase} "
        f"Across {len(totals)} complete earlier calendar months from {first_day.isoformat()} to {start} (end excluded), the extract shows {hist_row['n']} {desc} posting(s) "
        f"totalling {banking.inr(hist_row['total'])}, averaging {banking.inr(average)} per month (including months with zero matching postings). "
        "The monitoring window has its own duration.",
        refs, document=statement))
    if code == "VND-01" and channel == "NEFT" and side == "debit":
        in_win = ctx.db.execute(
            "SELECT count(*) n, coalesce(sum(t.minor),0) total, coalesce(max(t.minor),0) biggest " + scope +
            " AND t.channel='NEFT' AND t.direction='credit' AND t.posted>=? AND t.posted<? AND t.posted<=?",
            (*args, start, end, cutoff)).fetchone()
        in_hist = ctx.db.execute(
            "SELECT count(*) n, coalesce(sum(t.minor),0) total, coalesce(max(t.minor),0) biggest " + scope +
            " AND t.channel='NEFT' AND t.direction='credit' AND t.posted<?", (*args, start)).fetchone()
        evidence_rows.append(item(
            "Inbound NEFT channel context",
            f"For inbound NEFT credits on the primary account: the monitoring window recorded {in_win['n']} credit(s) totalling {banking.inr(in_win['total'])} "
            f"(maximum {banking.inr(in_win['biggest'])}), compared with {in_hist['n']} earlier NEFT credit(s) totalling {banking.inr(in_hist['total'])} "
            f"(earlier maximum {banking.inr(in_hist['biggest'])}) before {start}.",
            refs, document=statement))
    return evidence_rows


def local_plan(role, question, case, previous):
    t = set(question["terms"])
    if question["tainted"]:
        return []
    if role in ("cco", "owner"):
        aggregate = "operations" if role == "cco" else "usage"
        policy = t & {"policy", "policies", "procedure", "privacy", "sop", "guidelines"}
        metrics = t & {"backlog","ageing","throughput","metrics","cost","costs","usage","timeout","tokens"}
        return ["policies", aggregate] if policy and metrics else ["policies"] if policy else [aggregate]
    if not case:
        return ["queue"]
    if broad_document_request(question) and role != "qa":
        return ["documents","gaps"]
    if explanation_followup(question,previous):
        return ["trigger","gaps"]
    if topic := context_topic(question,previous):
        return [topic,"gaps"] if topic=="documents" else [topic]
    intent = investigation_intent(question)
    if intent:
        if intent == "documents":
            return ["documents","gaps"] if role != "qa" else ["gaps"]
        if intent == "discrepancy":
            return ["gaps","policies","documents"] if role != "qa" else ["gaps","policies"]
        issue_asked = bool(t & {"issue","issues","trigger","triggered","generated","flagged","flag","happened","happen","why"})
        if issue_asked:
            return ["history","gaps","policies"] if role == "qa" else ["trigger","gaps","policies"]
        return ["gaps","policies"]
    if case_overview(question):
        return ["history","gaps"] if role == "qa" else ["history","trigger","gaps"] if role == "l2" else ["trigger", "gaps"]
    names = []
    if t & {"assigned", "queue"}:
        names.append("queue")
    if t & {"sop", "policy", "policies", "procedure", "checklist", "guidelines"}:
        names.append("policies")
    if t & {"trigger", "triggered", "generated", "rule", "threshold", "pack"} or ("why" in t and "rationale" not in t):
        names.append("trigger")
    if t & {"gap", "gaps", "missing", "stale", "conflicting", "conflict", "completeness", "incomplete"}:
        names.append("gaps")
    if role != "qa":
        cmp_intent = cash_comparison_intent(question)
        if cmp_intent or t & {"cash", "transaction", "transactions", "deposits", "debits", "credits", "balance", "payments",
                "channel", "totals", "total", "count", "fund", "transfers", "movement", "historical", "history"}:
            names.append("transactions")
        if t & {"related", "linked", "connected", "relationships", "ownership", "signatory"}:
            names.append("relationships")
        if t & {"movement","movements","moves"} or "transfers" in t and bool(t & {"related", "linked", "connected", "funds", "between"}):
            names.append("movements")
        if t & {"recurring", "counterparties", "counterparty"}:
            names.append("counterparties")
        if t & {"income", "salary", "earnings", "turnover", "profile", "declared"}:
            names.append("profile")
        if question["docs"] or t & set(KINDS) or t & {"documents", "document", "documentation", "docs", "summarise", "summarize", "pdf", "pdfs", "paperwork", "files", "file", "records"}:
            names.append("policies" if question["docs"] and all(ref.startswith("POL-") for ref in question["docs"]) else "documents")
    if not names and role != "qa" and t & {"activity", "customer"}:
        names.extend(("transactions", "profile") if "activity" in t else ("profile",))
    if t & {"handover", "rationale", "disposition", "snapshot", "replay", "reviewed", "qa", "compare"} and (role != "l1" or not names):
        names.append("history")
    if t & {"notes", "note", "draft"}:
        if "summarise" in t or "summarize" in t or "investigation" in t:
            names.extend(["trigger", "gaps"])
        names.append("draft")
    if requested_action(role, question):
        names.append("prepare")
    if not names and t & {"same", "next", "them", "those", "earlier", "before", "then", "that", "again"}:
        names.extend(name for name in previous if name in ("transactions", "profile", "documents", "policies", "trigger", "history", "gaps", "relationships", "movements"))
    return list(dict.fromkeys(names))[:6]


def explicit_disposition(text):
    """Accept only an unambiguous imperative occupying the entire employee message."""
    request = text.strip().lower().removesuffix(".").strip()
    patterns = {
        "escalate": r"(?:please )?(?:escalate|prepare (?:an? )?escalation)(?: (?:this|the) alert)?(?: to l2)?",
        "close": r"(?:please )?(?:close|prepare (?:a )?closure(?: for)?)(?: (?:this|the) alert)?",
        "needs_coaching": r"prepare a qa finding for coaching",
        "missed_escalation": r"prepare a qa finding for missed escalation",
        "meets_standard": r"prepare a qa finding that meets standard",
        "simulated_reopen": r"prepare a simulated reopening finding",
    }
    matches = [action for action, pattern in patterns.items() if re.fullmatch(pattern, request)]
    return matches[0] if len(matches) == 1 else None


def requested_action(role, question):
    action = question.get("disposition")
    if (role == "l1" and action in ("escalate", "close")
            or role == "qa" and action in ("needs_coaching", "missed_escalation", "meets_standard", "simulated_reopen")):
        return action


def resolve_period(question, customer):
    cutoff = min(customer["cutoff"], customer["window_end"])
    explicit = question["dates"]
    relative = question.get("relative_window")
    if question.get("invalid_period") or (len(explicit) == 2 and explicit[0] > explicit[1]):
        return None
    if relative:
        amount, unit = relative
        if not 1 <= amount <= 366:
            return None
        instant = datetime.fromisoformat(cutoff)
        boundary = instant.date() if instant.time().isoformat() == "00:00:00" else instant.date()+timedelta(days=1)
        if unit in ("today", "yesterday"):
            start = instant.date()-timedelta(days=0 if unit=="today" else 1)
            boundary = start+timedelta(days=1)
        elif unit == "month":
            calendar_month = boundary.year*12+boundary.month-1-amount
            year, month = divmod(calendar_month,12)
            if year < 1:
                return None
            from calendar import monthrange
            start = date(year, month+1, min(boundary.day, monthrange(year, month+1)[1]))
        else:
            start = boundary - timedelta(days=amount*(7 if unit == "week" else 1))
        return start.isoformat(), boundary.isoformat(), cutoff, False
    terms = set(question["terms"])
    recent = not explicit and ("compare" in terms or not terms & {"historical", "history", "previous", "prior", "six", "earlier"})
    single_date = len(explicit)==1 and not terms & {"since","from"}
    upper = exclusive_date(explicit[-1]) if len(explicit)==2 or single_date else None
    return customer["window_start"] if recent else explicit[0] if explicit else None, upper, cutoff, recent


def item(label, text, refs=(), *, safe=None, document=None):
    return {"label": label, "text": text, "refs": list(refs), "safe": text if safe is None else safe, "document": document}


def evidence_items(ctx, key, kinds=None):
    if ctx.pack is None:
        return [item("Evidence unavailable", "Open the evidence pack before requesting case analysis.")]
    evidence = ctx.pack["evidence"]
    masked = project(evidence, ctx.secret)
    candidates = evidence[key]
    if kinds:
        candidates = [part for part in candidates if part.get("kind") in kinds]
    values = {p["id"]: p for p in masked[key]}
    results = []
    for part in candidates[:8]:
        if key == "gaps":
            results.append(item("Evidence limitation", part["label"], part["source_ids"]))
        else:
            value = part["value"]
            value = "Unavailable from this source" if value is None else ", ".join(value) if isinstance(value, list) else str(value)
            safe = values[part["id"]]["value"]
            results.append(item(part["label"], value, part["source_ids"], safe=f"{part['label']}: {safe}"))
    return results or [item(
        "Evidence limitations",
        "No recorded gap in the selected evidence pack.",
        ["SRC-01"],
        safe="No recorded gap in the selected evidence pack (reflects selected pack checks only; does not prove that all external evidence or counterparty details are complete).",
    )]


def statement_reference(ctx, posting):
    if posting is None:
        return None
    document = ctx.db.execute("SELECT id FROM banking_documents WHERE version=? AND account=? AND kind='statement'",
                              (banking.VERSION,posting["account"])).fetchone()
    if not document:
        return None
    index = ctx.db.execute("""SELECT count(*) FROM banking_transactions WHERE version=? AND account=?
                              AND (posted<? OR (posted=? AND id<?))""",
                           (banking.VERSION,posting["account"],posting["posted"],posting["posted"],posting["id"])).fetchone()[0]
    return banking.doc_ref(banking.visible_document(ctx.db,ctx.actor,ctx.row,document["id"]),index//32+1)


def ledger(ctx):
    customer = banking.scope_customer(ctx.db, ctx.row)
    if not customer:
        return [item("Ledger unavailable", "The supplementary ledger does not match the operational fixture version.")]
    if not ctx.pack or ctx.pack["snapshot"] != workflow.digest(assemble(ctx.row)):
        return [item("Different evidence versions", "Open the historical handover for the exact original evidence. The current ledger does not match its snapshot.")]
    t = set(ctx.question["terms"])
    comparison = cash_comparison_intent(ctx.question)
    trigger = (ctx.pack["evidence"]["case"].get("trigger_details") or {}).get("code")
    if (comparison and ("cash" in t or trigger == "VND-02") and not (t & (set(CHANNELS)-{"cash"}))
            and not ctx.question["amounts"] and not ctx.question["dates"] and not ctx.question["relative_window"]
            and ctx.question.get("account_scope","question") in {"question","primary"} and not t & {"related","linked"}):
        return cash_comparison(ctx,customer,comparison)
    if (comparison in {"history", "income"}
            and not ctx.question["amounts"] and not ctx.question["dates"] and not ctx.question["relative_window"]
            and ctx.question.get("account_scope","question") in {"question","primary"} and not t & {"related","linked"}):
        return channel_comparison(ctx, customer, comparison)
    period = resolve_period(ctx.question, customer)
    if period is None:
        return [item("Transaction period unavailable",
                     "The requested period is ambiguous or unsupported. Specify an ISO date range or the last N days, weeks or months.")]
    start, end, ceiling, recent = period
    channels = [CHANNELS[word] for word in CHANNELS if word in t]
    side = ("credit" if t & {"credit", "credits", "deposit", "deposits", "inbound", "incoming"} else
            "debit" if t & {"debit", "debits", "outgoing"} else None)
    mode = ctx.question.get("account_scope", "question")
    linked = mode == "related" or mode == "question" and bool(t & {"linked", "related"})
    conditions = ["t.version=?", "a.customer=?", "t.posted<=?", "t.posted<?",
                  "EXISTS(SELECT 1 FROM banking_account_grants g WHERE g.version=t.version AND g.account=t.account AND g.alert=?)"]
    params = [banking.VERSION, customer["id"], ceiling, customer["window_end"], ctx.row["id"]]
    if mode == "all":
        conditions.append("t.channel<>'Internal'")
    else:
        conditions.append("a.kind='Linked'" if linked else "a.kind='Primary'")
    if start:
        conditions.append("t.posted>=?")
        params.append(start)
    if end:
        conditions.append("t.posted<?")
        params.append(end)
    if channels:
        conditions.append("t.channel IN (" + ",".join("?" for _ in channels) + ")")
        params.extend(channels)
    if side:
        conditions.append("t.direction=?")
        params.append(side)
    for operator, amount in ctx.question["amounts"]:
        conditions.append("t.minor>?" if operator in {"above", "over"} else "t.minor<?")
        params.append(amount)
    ledger_query = ("FROM banking_transactions t JOIN banking_accounts a ON a.version=t.version AND a.id=t.account WHERE "
                    + " AND ".join(conditions))
    result = ctx.db.execute("SELECT count(*) n, sum(CASE WHEN direction='credit' THEN minor ELSE 0 END) credits,"
                            "sum(CASE WHEN direction='debit' THEN minor ELSE 0 END) debits " + ledger_query, params).fetchone()
    last = ctx.db.execute("SELECT t.balance_minor,t.account,t.id,t.posted " + ledger_query
                          + " ORDER BY t.posted DESC,t.id DESC LIMIT 1", params).fetchone()
    monthly = ctx.db.execute("SELECT substr(t.posted,1,7) month, count(*) n, "
                             "sum(CASE WHEN direction='credit' THEN minor ELSE 0 END) credits "
                             + ledger_query + " GROUP BY month ORDER BY month", params).fetchall()
    filters = ", ".join(filter(None, ("all authorised accounts, excluding internal transfers" if mode == "all" else "linked account" if linked else "primary account", *(channels or []), side)))
    if not result["n"]:
        if linked and not ctx.db.execute(
                "SELECT 1 FROM banking_accounts a JOIN banking_account_grants g ON g.version=a.version AND g.account=a.id "
                "WHERE g.version=? AND g.alert=? AND a.kind='Linked'", (banking.VERSION, ctx.row["id"])).fetchone():
            return [item("Linked account transactions unavailable",
                         "No linked account is in this case's authorised account scope. Related-account transactions are unavailable unless separately granted.",
                         ["Supplementary ledger v2"])]
        content = "No matching postings in the available extract. Missing or incomplete evidence is not a zero balance."
    else:
        content = (f"{result['n']} matching postings. Credits {banking.inr(result['credits'])}. Debits {banking.inr(result['debits'])}. "
                   f"Balance at last matching posting {banking.inr(last['balance_minor'])}.")
    qualifier = " Available extract is incomplete for the trigger review; these are partial figures." if not customer["review_complete"] else ""
    refs = ["Supplementary ledger v2", "SRC-T01"] if recent else ["Supplementary ledger v2"]
    citation = statement_reference(ctx,last)
    if citation:
        refs.append(f"{citation['id']} · v{citation['version']} · p.{citation['page']}")
    rows = [item(f"Transactions · {filters}", f"{content} Period: {start[:10] if start else 'available history'} to {(end or ceiling)[:10]} (end exclusive). Evidence cutoff {ceiling[:10]}.{qualifier}", refs, document=citation)]
    if (len(monthly)>1 or t & {"historical", "history", "compare", "monthly"}) and monthly:
        rows.append(item("Monthly breakdown", "; ".join(f"{r['month']}: {r['n']} postings, {banking.inr(r['credits'])} credited"
                                                        for r in monthly), ["Supplementary ledger v2"]))
    if "compare" in t and recent and channels and mode != "all":
        historical = ctx.db.execute("""SELECT substr(posted,1,7) month,sum(minor) credits
            FROM banking_transactions t JOIN banking_accounts a ON a.version=t.version AND a.id=t.account
            WHERE t.version=? AND a.customer=? AND a.kind=? AND direction='credit' AND t.posted<?
            AND t.channel IN (""" + ",".join("?" for _ in channels) + ") GROUP BY month ORDER BY month",
            (banking.VERSION, customer["id"], "Linked" if linked else "Primary", customer["window_start"], *channels)).fetchall()
        if historical:
            rows.append(item("Earlier credits by month", "; ".join(f"{r['month']}: {banking.inr(r['credits'])}" for r in historical),
                             ["Supplementary ledger v2"]))
    if result["n"] and "compare" in t and t & {"income", "turnover", "declared"}:
        monthly_basis = Decimal(customer["annual_minor"]) / 12
        ratio = Decimal(result["credits"]) / monthly_basis
        declaration = banking.search_documents(ctx.db,ctx.actor,ctx.row,"customer",kind="declaration",limit=1)
        doc = declaration[0][0] if declaration else None
        declaration_refs = [f"{doc['id']} · v{doc['version']} · p.{doc['page']}"] if doc else ["Supplementary customer profile v2"]
        partial_note = " This comparison uses partial extract figures only." if not customer["review_complete"] else ""
        rows.append(item("Comparison with declaration",
                         f"Matching credits are {ratio:.2f}× the supplementary declared monthly equivalent. This compares amounts, not their economic source.{partial_note}",
                         ["Supplementary ledger v2",*declaration_refs],document=doc))
    if "compare" in t and "previous" in t and t & {"transaction","transactions"}:
        matched = ctx.db.execute("SELECT t.posted,t.channel,t.minor,t.direction "+ledger_query+
                                 " ORDER BY posted DESC,t.id DESC LIMIT 2",params).fetchall()
        if len(matched)==2:
            newest, prior = matched
            rows.insert(0,item("Comparison with previous transaction",
                 f"The latest matching {newest['direction']} was {banking.inr(newest['minor'])} on {newest['posted'][:10]}. "
                 f"The preceding matching {prior['direction']} was {banking.inr(prior['minor'])} on {prior['posted'][:10]}.",
                 [ref for ref in refs if not citation or not ref.startswith(citation['id']+' ')]))
        else:
            rows.insert(0,item("Previous transaction unavailable","The selected evidence contains fewer than two matching postings."))
    if result["n"] and t & {"show", "list", "detail", "deposits"}:
        postings = ctx.db.execute("SELECT t.posted,t.channel,t.minor,t.direction " + ledger_query
                                  + " ORDER BY posted DESC,t.id DESC LIMIT 8", params).fetchall()
        visible = "; ".join(f"{p['posted'][:10]} {p['channel']} {p['direction']} {banking.inr(p['minor'])}" for p in postings)
        rows.append(item("Matching postings" if result["n"] <= 8 else "Latest eight matching postings",
                         visible, refs,document=citation))
    return rows


def exclusive_date(day):
    parsed = date.fromisoformat(day)
    return (parsed + timedelta(days=1)).isoformat() if parsed < date.max else None


def retrieve(ctx, collection):
    terms = ctx.question["terms"]
    explicit = [ref for ref in ctx.question["docs"] if ref.startswith("POL-") == (collection == "policy")]
    kinds = list(dict.fromkeys(KINDS[word] for word in terms if word in KINDS)) if collection == "customer" else []
    category = ctx.question.get("category", "question")
    if category not in ("question", "all") and (not kinds or category not in kinds):
        kinds.append(category)
    generic = {"a","about","all","also","and","any","anything","are","available","both","can","case","check","checklist",
               "compare","could","current","customer","detail","details","do","doc","docs","document","documents",
               "documentation","does","else","everything","evidence","exist","exists","explain","fetch","file","files",
               "for","from","gap","gaps","get","give","grab","have","held","help","if","in","incomplete","inspect",
               "inventory","is","it","know","let","limitation","limitations","list","me","mention","missing","more",
               "nothing","of","on","or","overview","paperwork","pdf","pdfs","please","policies","policy","procedure",
               "pull","read","record","records","relevant","require","review","say","search","show","some","something",
               "summarise","summarize","summary","supporting","tell","that","the","them","there","these","this",
               "those","through","to","verify","walk","was","were","what","whether","which","with","would","you"}
    keywords = " ".join([*(word for word in terms if word not in generic), *ctx.question["dates"]])
    intent = investigation_intent(ctx.question)
    if collection == "customer" and not kinds and not explicit and (
            category == "all" or broad_document_request(ctx.question)
            or (intent not in {"documents", "discrepancy"} and not keywords.strip())):
        return summarise_inventory(ctx)
    if collection == "policy" and intent in {"guidance","discrepancy"}:
        role_policy = {"l1":"POL-02","l2":"POL-03","qa":"POL-04"}.get(ctx.role)
        explicit = ["POL-05" if intent == "discrepancy" else "POL-01"]
        if role_policy:
            explicit.append(role_policy)
    if collection == "customer" and intent in {"documents","discrepancy"} and not kinds:
        gaps = " ".join(part["label"].lower() for part in (ctx.pack or {}).get("evidence",{}).get("gaps",[]))
        kinds = list(dict.fromkeys(kind for word, kind in KINDS.items() if re.search(rf"\b{word}\b", gaps)))
        if not kinds and intent == "discrepancy":
            return [item("Document unavailable", "The selected evidence does not identify which document contains that discrepancy.")]
        if not kinds:
            kinds = ["kyc","statement"]
        keywords = ""
    groups = [(ref, None, ref) for ref in explicit] or [(kind, kind, None) for kind in kinds] or [(collection, None, None)]
    outputs = []
    for requested, kind, ref in groups:
        hits = banking.search_documents(ctx.db, ctx.actor, ctx.row, collection, keywords if not ref else " ".join(ctx.question["dates"]),
                                        kind=kind, document=ref, limit=14 if ref else 8)
        if not hits and kind and not ctx.question["dates"]:
            hits = banking.search_documents(ctx.db, ctx.actor, ctx.row, collection, kind=kind, limit=10)
        # A whole-statement request should retain the first and last pages even if BM25 ranked other pages higher.
        if kind == "statement" and not ref and not ctx.question["dates"] and set(terms)&{"summarise","summarize","compare"}:
            boundaries = banking.search_documents(ctx.db, ctx.actor, ctx.row, collection, kind=kind, limit=8)
            hits = list({(r["id"],r["page"]):(r,p) for r,p in (*boundaries,*hits)}.values())
        hits = [(reference,passage) for reference,passage in hits if passage]
        if not hits:
            message = f"No authorised {kind or collection} evidence was available for this request."
            if collection == "customer" and not ref:
                inventory, restricted = banking.case_document_inventory(ctx.db,ctx.actor,ctx.row)
                if inventory is None:
                    message = "The selected evidence version has no linked document inventory in this workspace."
                elif kind in restricted and not any(d["kind"]==kind for d in inventory):
                    message = "The requested document category is restricted by account entitlement."
                elif any(kind is None or d["kind"]==kind for d in inventory):
                    message = "The authorised inventory contains the requested evidence, but no verified PDF passage matched the request."
                else:
                    message += " This category is missing from the linked case inventory."
            if ref:
                outputs.append(item("Document unavailable",f"No authorised {requested} evidence was available for this request.",safe=message))
            else:
                outputs.append(item("Document unavailable",message))
            continue
        shown = hits[:3 if collection == "customer" and intent in {"documents","discrepancy"} else 14 if ref else 10]
        statuses = sorted({r["status"] for r,_ in shown} & {"Stale","Conflicting","Incomplete","Partial extract"})
        if statuses:
            outputs.append(item("Document limitations", f"{requested}: {', '.join(statuses)}. Compare the cited records."))
        if ref and shown[0][0]["pages"] > len(shown):
            outputs.append(item("Partial document retrieval", "Only the cited pages are available in this result."))
        for reference, passage in shown:
            if passage:
                outputs.append(item(reference["title"], passage,
                                    [f"{reference['id']} · v{reference['version']} · p.{reference['page']}"], document=reference))
    if len(outputs)>18:
        # Keep per-category limitations visible when the presentation size is reached.
        limits = [i for i in outputs if not i["document"]]
        outputs = (limits + [i for i in outputs if i["document"]][:17-len(limits)] +
                   [item("Partial document retrieval","Additional authorised pages were omitted at the response limit.")])
    return outputs


def document_citation(doc):
    return f"{doc['id']} · v{doc['version']} · p.{doc['page']}"


def summarise_inventory(ctx):
    docs, restricted = banking.case_document_inventory(ctx.db,ctx.actor,ctx.row)
    if docs is None:
        return [item("Document scope unavailable","The selected case does not have an authorised, linked document inventory for this evidence version.")]
    if not docs:
        message = ("The case has restricted documents and no openable documents in this workspace." if restricted
                   else "No documents are recorded in the linked case inventory.")
        return [item("Documents unavailable",message)]
    result = [item("Document inventory",f"The case inventory contains {len(docs)} authorised document(s). The findings below use verified PDF passages.")]
    if restricted:
        result.append(item("Document access limitation","Some case document categories are restricted by account entitlement. Restricted PDF contents were excluded."))
    kyc_gaps = [gap for gap in (ctx.pack or {}).get("evidence",{}).get("gaps",[]) if gap["code"] in {"missing_kyc","invalid_kyc"}]
    if not any(doc["kind"]=="kyc" for doc in docs) and "kyc" not in restricted and not kyc_gaps:
        result.append(item("KYC document unavailable","No KYC PDF is linked to the accessible inventory."))
    for doc in docs[:12]:
        pages = banking.search_documents(ctx.db,ctx.actor,ctx.row,"customer",document=doc["id"],limit=1)
        if not pages or not pages[0][1]:
            result.append(item("PDF passage unavailable",f"{doc['title']} is inventoried, but a verified passage could not be retrieved.",[document_citation(doc)],document=doc))
            continue
        reference, text = pages[0]
        coverage = f" Summary uses page {reference['page']} of {reference['pages']}." if reference["pages"]>1 else ""
        result.append(item(reference["title"],f"{reference['title']}, dated {reference['issued']} ({reference['status']}). {text}{coverage}",
                           [document_citation(reference)],document=reference))
    if len(docs)>12:
        result.append(item("Document summary coverage limitation","The case inventory contains additional authorised documents beyond the summary limit."))
    if kyc_gaps:
        policy = banking.search_documents(ctx.db,ctx.actor,ctx.row,"policy",document="POL-01",limit=1)
        if policy and policy[0][1]:
            sop = policy[0][0]
            result.append(item("Missing KYC guidance","The AML Investigation SOP requires missing evidence to be recorded. Obtain the required KYC record or verify its linkage through the authorised process.",
                               [document_citation(sop),*dict.fromkeys(ref for gap in kyc_gaps for ref in gap["source_ids"])],document=sop))
    return result


def relationship_tool(name, ctx):
    customer = banking.scope_customer(ctx.db, ctx.row)
    if not customer:
        return [item("Related records unavailable","No matching supplementary corpus.")]
    if name == "relationships":
        result = banking.related_records(ctx.db, ctx.row)
        docs = banking.search_documents(ctx.db, ctx.actor, ctx.row, "customer", kind="relationship",limit=1)
        doc = docs[0][0] if docs else None
        refs = [document_citation(doc)] if doc else ["Supplementary relationship register"]
        edges = result["relationships"]
        original = next((s for s in (ctx.pack or {}).get("evidence",{}).get("sources",[]) if s["id"]=="SRC-L01"),None)
        verified = sum(edge["verification"]=="Verified" for edge in edges)
        noun = "record" if len(edges)==1 else "records"
        lead = (f"The supplementary register contains {len(edges)} relationship {noun}. "
                f"It marks {verified} as verified." if edges else "The supplementary register records no relationships for this case.")
        if original:
            count = len(original["detail"].get("masked_accounts",[]))
            if count > 0 and edges:
                lead += f" The original linked-account extract lists {count} ownership-validated reference(s); the two sources may describe the same relationship."
            else:
                lead += f" The original linked-account extract lists {count} ownership-validated reference(s)." + (
                    " Recorded relationships come from the supplementary register only." if edges else "")
        items = [item("Relationship inventory",lead,[*refs,*(["SRC-L01"] if original else [])],document=doc)]
        descriptions = {
            "Same legal holder": "Additional account recorded under the same legal customer.",
            "Joint account": "Joint-account relationship recorded in the supplementary register.",
            "Authorised signatory": "Authorised-signatory relationship recorded on another account.",
            "Business ownership": "Business-ownership relationship recorded in the supplementary register.",
            "Beneficial ownership": "Beneficial-ownership relationship recorded in the supplementary register.",
            "Recurring counterparty": "Derived from repeated counterparty transfers in the transaction ledger.",
            "Transaction-derived connection": "Derived from observed transaction links in the ledger.",
            "Mislinked account record": "Conflicting or mislinked account reference.",
        }
        for edge in edges:
            kind, status = edge["kind"], edge["verification"]
            observed = status == "Observed transfers only"
            desc = descriptions.get(kind, f"Recorded {kind.lower()} relationship.")
            source_label = edge["provenance"]
            text = (f"Relationship type: {kind}. {desc} Source: {source_label}, dated {edge['issued']}. "
                    f"Verification status: {status.lower()}.")
            if observed:
                text += (" Entitlement: no separate related account is linked or granted in this case; "
                         "the records establish an observed transfer connection only and do not establish account ownership or access.")
            elif not edge["account"]:
                text += (" Entitlement: not linked to an authorised account; account details and transactions are unavailable."
                         if kind == "Mislinked account record" else
                         " Entitlement: account reference, account type, statement and transactions are restricted to separately entitled employees "
                         "and are unavailable in this case. A relationship record alone does not establish account ownership or access.")
            else:
                account = banking.authorised_account(ctx.db,ctx.row,edge["account"])
                stats = ctx.db.execute(
                    "SELECT count(*) n, coalesce(sum(CASE WHEN direction='credit' THEN minor END),0) credits, "
                    "coalesce(sum(CASE WHEN direction='debit' THEN minor END),0) debits "
                    "FROM banking_transactions WHERE version=? AND account=?", (banking.VERSION, account["id"])).fetchone()
                paired = [move for move in banking.paired_movements(ctx.db, ctx.row)
                          if account["id"] in (move["origin"], move["destination"])]
                tx_summary = (f" Authorised ledger shows {stats['n']} postings ({banking.inr(stats['credits'])} credited, "
                              f"{banking.inr(stats['debits'])} debited, closing balance {banking.inr(account['closing_minor'])})"
                              + (f", including {len(paired)} matched internal transfer pair(s) with the primary account." if paired else ".")
                              if stats["n"] else " No transaction postings are available in the authorised extract.")
                safe_detail = f" Entitlement: the {account['kind'].lower()} account is authorised in this case's scope.{tx_summary}"
                full_detail = f" Account reference: {account['id']} ({account['kind'].lower()} account).{safe_detail}"
                items.append(item(kind, text + full_detail, refs, safe=text + safe_detail, document=doc))
                statements = banking.search_documents(ctx.db,ctx.actor,ctx.row,"customer",kind="statement",account=account["id"],limit=1)
                if statements:
                    statement = statements[0][0]
                    items.append(item("Related account statement",f"The authorised {account['kind'].lower()} account statement is available. Extract status: {statement['status'].lower()}.",
                                      [document_citation(statement)],document=statement))
                continue
            items.append(item(kind,text,refs,document=doc))
        if edges:
            if any("ownership" in edge["kind"].lower() or "joint" in edge["kind"].lower() for edge in edges):
                ownership = banking.search_documents(ctx.db,ctx.actor,ctx.row,"customer",kind="ownership",limit=1)
                if ownership and ownership[0][1]:
                    reference, passage = ownership[0]
                    items.append(item("Case ownership declaration",
                                      f"The case ownership declaration can support a separate verification check. {passage} "
                                      "The declaration does not identify or verify a restricted account.",
                                      [document_citation(reference)],document=reference))
            items.append(item("Relationship verification guidance",
                              "Verify the recorded relationship against authorised linkage or ownership evidence before drawing conclusions. Account movements show activity and do not establish ownership.",refs,document=doc))
        return items
    specified_period = ctx.question["dates"] or ctx.question.get("relative_window") or ctx.question.get("invalid_period")
    bounds = resolve_period(ctx.question, customer) if specified_period else (None,None,customer["cutoff"],False)
    if bounds is None:
        return [item("Relationship investigation period unavailable","The requested period is ambiguous or unsupported.")]
    start, end, cutoff, _ = bounds
    if name=="movements":
        movements = [move for move in banking.paired_movements(ctx.db,ctx.row)
                     if (not start or move["posted"]>=start) and (not end or move["posted"]<end) and move["posted"]<=cutoff]
        if not movements:
            return [item("Fund movements unavailable","No matched transfer pairs were available between authorised accounts in the requested period.")]
        if specified_period:
            period_label = f"Requested period: {(start or 'available history')[:10]} to {(end or cutoff)[:10]} (end exclusive). "
        else:
            period_label = ""
        items = []
        for move in movements[:12]:
            statement = ctx.db.execute("""SELECT id FROM banking_documents WHERE version=? AND account=? AND kind='statement'""",
                                       (banking.VERSION,move["origin"])).fetchone()
            doc = None
            if statement:
                verified = banking.visible_document(ctx.db,ctx.actor,ctx.row,statement[0])
                pos = ctx.db.execute("""SELECT count(*) FROM banking_transactions WHERE version=? AND account=?
                                    AND (posted<? OR (posted=? AND id<?))""",
                                    (banking.VERSION,move["origin"],move["posted"],move["posted"],move["debit"])).fetchone()[0]
                doc = banking.doc_ref(verified,pos//32+1)
            refs = [f"{doc['id']} · v{doc['version']} · p.{doc['page']}"] if doc else []
            text = (f"{period_label}{move['posted']}: {banking.inr(move['minor'])} from the "
                    f"{'primary' if move['origin'].startswith('SYN-A-') else 'related'} account. "
                    "Observed matched debit and credit; the record does not trace specific funds or establish common ownership.")
            items.append(item("Observed internal transfer", text, [*refs,move["reference"],move["debit"],move["credit"]], document=doc))
        return items
    result = ctx.db.execute("""SELECT count(*) n,sum(t.minor) volume,t.direction FROM banking_transactions t
                     JOIN banking_account_grants g ON g.version=t.version AND g.account=t.account
                     WHERE g.version=? AND g.alert=? AND t.channel<>'Internal'
                     AND (? IS NULL OR t.posted>=?) AND (? IS NULL OR t.posted<?) AND t.posted<=?
                     GROUP BY t.counterparty,t.direction HAVING count(*)>1 ORDER BY n DESC,t.counterparty LIMIT 5""",
                     (banking.VERSION,ctx.row["id"],start,start,end,end,cutoff)).fetchall()
    return [item(f"Recurring counterparty {i}",f"{r['n']} {r['direction']} postings, total {banking.inr(r['volume'])}.",
                 ["Supplementary authorised ledger"]) for i,r in enumerate(result,1)] or [
                     item("Counterparty history unavailable","No repeated counterparty was observed in the permitted extract.")]


def trigger_context(ctx):
    kinds = {"vendor_trigger","trigger_observed","trigger_threshold","trigger_unit","window_start","window_end"}
    rows = evidence_items(ctx,"facts",kinds)
    if not ctx.pack:
        return rows
    evidence = ctx.pack["evidence"]
    rule = evidence["case"].get("trigger_details") or {}
    code = rule.get("code")
    refs = ["SRC-R01","SRC-T01"]
    source = next((s for s in evidence["sources"] if s["id"]=="SRC-T01"),None)
    records = (source or {}).get("detail",{}).get("records",[])
    selected = sorted((r for r in records if r["id"] in rule.get("transactions",[])),key=lambda r:r["at"])
    implications = {
        "VND-01":"Reconcile the inbound and outbound payment references separately. Posting order alone does not establish a common counterparty, movement of the same funds or suspicious activity.",
        "VND-02":"Reconcile the triggering cash credits against the statement and compare cash deposits over comparable earlier periods.",
        "VND-03":"Compare the frequency and sources of incoming credits with earlier activity. Frequency alone does not identify the source or purpose of funds.",
        "VND-04":"Check the last prior activity and the reactivation credit in the cited sources before relying on the dormancy period.",
        "VND-05":"Check the triggering channel against the customer's recorded activity pattern and verify the channel coding in the transaction source.",
    }
    if code == "VND-04" and evidence["case"].get("profile",{}).get("previous_activity_at"):
        refs.append("SRC-P01")
    start_raw, end_raw = evidence["case"].get("window_start") or next((r["text"] for r in rows if r["label"] == "Window start (inclusive)"), None), next((r["text"] for r in rows if r["label"] == "Window end (exclusive)"), None)
    if start_raw and end_raw and timestamp(start_raw) and timestamp(end_raw):
        win_days = (timestamp(end_raw).date() - timestamp(start_raw).date()).days
        for r in rows:
            if r["label"] == "Window end (exclusive)" and win_days > 0:
                r["safe"] = f"{r['safe']} ({win_days}-day review window)"
    if explanation_followup(ctx.question,ctx.previous) and code in implications:
        return [item("Investigation significance",implications[code],refs)]
    comparison_items = []
    obs_raw, thr_raw, unit_raw = rule.get("observed"), rule.get("threshold"), rule.get("unit")
    if obs_raw is not None and thr_raw is not None and unit_raw:
        try:
            obs_val, thr_val = Decimal(obs_raw), Decimal(thr_raw)
            fmt = (lambda v: f"INR {v:,.2f}") if unit_raw == "INR" else (
                lambda v: f"{v:f} {unit_raw[:-1] if v == 1 and unit_raw.endswith('s') else unit_raw}".strip())
            if obs_val > thr_val:
                cmp_text = f"Observed value ({fmt(obs_val)}) exceeded the fictional vendor threshold ({fmt(thr_val)}) by {fmt(obs_val - thr_val)}."
            elif obs_val == thr_val:
                cmp_text = f"Observed value ({fmt(obs_val)}) equalled the fictional vendor threshold ({fmt(thr_val)})."
            else:
                cmp_text = f"Observed value ({fmt(obs_val)}) was below the fictional vendor threshold ({fmt(thr_val)}) by {fmt(thr_val - obs_val)}."
            comparison_items.append(item("Threshold comparison", cmp_text, ["SRC-R01"]))
        except Exception:
            pass
    if not selected:
        return [*rows, *comparison_items]
    channels = ", ".join(sorted({r["channel"] for r in selected}))
    supporting = []
    if code=="VND-01" and len(selected)==2 and [r["direction"] for r in selected]==["credit","debit"]:
        earlier,later = selected
        delta = timestamp(later["at"])-timestamp(earlier["at"])
        minutes,seconds = divmod(int(delta.total_seconds()),60)
        hours,remainder = divmod(minutes,60)
        elapsed = " and ".join(f"{value} {unit}" for value,unit in ((hours,"hours"),(remainder,"minutes"),(seconds,"seconds")) if value)
        text = (f"The extract shows an incoming {earlier['channel']} credit of INR {earlier['amount']} at {earlier['at']}, "
                f"followed {elapsed+' later ' if elapsed else 'at the same recorded time '}by an outgoing {later['channel']} debit of INR {later['amount']} at {later['at']}. "
                "The vendor rule measured the outbound amount in INR. The elapsed time describes the postings. "
                "The extract does not establish counterparty identity or that the same funds moved.")
        if ctx.role in {"l1","l2"} and banking.scope_customer(ctx.db,ctx.row) and ctx.pack["snapshot"] == workflow.digest(assemble(ctx.row)):
            observed = {r["id"] for r in selected}
            matches = [move for move in banking.paired_movements(ctx.db,ctx.row) if observed & {move["debit"],move["credit"]}]
            if matches:
                supporting.append(item("Matched trigger postings",
                    f"The authorised ledger links {len(matches)} internal matched pair(s) to these postings. "
                    "That linkage does not establish the identity of an external counterparty.",
                    ["Supplementary authorised ledger"]))
    elif code=="VND-04":
        previous = evidence["case"].get("profile",{}).get("previous_activity_at")
        text = f"The reopening activity was a {selected[0]['channel']} credit at {selected[0]['at']}."
        if previous and timestamp(previous):
            text += f" The profile records the previous activity at {timestamp(previous).isoformat()}."
    else:
        label = {"VND-02":"cash credit" if len(selected)==1 else "cash credits",
                 "VND-03":"inbound credit" if len(selected)==1 else "inbound credits",
                 "VND-05":"unusual-channel credit" if len(selected)==1 else "unusual-channel credits"}.get(code,"triggering posting" if len(selected)==1 else "triggering postings")
        text = f"The rule references {len(selected)} {label} across {channels}. The cited extract contains {'that posting' if len(selected)==1 else 'those postings'}."
    return [*rows, *comparison_items, item("Monitored activity",text,refs), *supporting]


def run_tool(name, ctx):
    if name in {"relationships","movements","counterparties"}:
        return relationship_tool(name, ctx)
    if name == "trigger":
        return trigger_context(ctx)
    if name == "gaps":
        return evidence_items(ctx, "gaps")
    if name == "transactions":
        return ledger(ctx)
    if name == "profile":
        customer = banking.scope_customer(ctx.db, ctx.row)
        if not customer:
            return evidence_items(ctx, "facts", {"declared_income", "customer_type", "links"})
        links = ctx.db.execute("SELECT count(*) FROM banking_accounts WHERE version=? AND customer=? AND kind='Linked'",
                               (banking.VERSION, customer["id"])).fetchone()[0]
        return [item("Declared financial profile",
                     f"{customer['kind']}. Declared {'turnover' if customer['kind']=='Business' else 'income'} "
                     f"{banking.inr(customer['annual_minor'])} annually, equivalent to "
                     f"{banking.inr(customer['annual_minor']//12)} per month. {links} supplementary same-owner linked account(s). "
                     "Account credits and declared income or turnover measure different things.",
                     ["Supplementary customer profile v2"])]
    if name in ("documents", "policies"):
        return retrieve(ctx, "customer" if name == "documents" else "policy")
    if name == "history":
        review = workflow.get_review(ctx.db, ctx.row["id"])
        if not review:
            return [item("Human review", "No saved human disposition is available for this case.")]
        evidence = ctx.pack["evidence"]
        known = {source["id"] for source in evidence["sources"]}
        cited = set(re.findall(r"\bSRC-(?:[A-Z])?\d{2}\b", review["rationale"]))
        verified = {ref for part in evidence["facts"] + evidence["gaps"] for ref in part["source_ids"]}
        verification = f"{len(verified & known)}/{len(verified)} evidence references resolve in the selected snapshot."
        if cited:
            verification += f" {len(cited & known)}/{len(cited)} identifiers in the human rationale resolve."
        else:
            verification += " The human rationale contains no explicit source identifiers. Review its substance alongside the original facts."
        return [item("Recorded human disposition", f"{review['outcome']}. Saved rationale: {review['rationale']}",
                     [f"Reviewed pack {review['pack']}"],
                     safe=f"Recorded human disposition: {review['outcome']}. The saved human rationale text is held locally in Evidence details and withheld from model payloads by privacy policy; do not invent or guess its wording."),
                item("Original evidence citation check", verification, ["Exact reviewed snapshot"]),
                *evidence_items(ctx, "facts", {"trigger_observed", "trigger_threshold", "kyc_state", "count"}),
                *evidence_items(ctx, "gaps")]
    if name == "draft":
        return evidence_items(ctx, "facts", {"vendor_trigger", "trigger_observed", "trigger_threshold", "trigger_unit"}) + evidence_items(ctx, "gaps")
    if name == "prepare":
        return [item("Prepare a human action", "Verify the exact evidence pack and enter your own rationale before confirmation.")]
    if name == "queue":
        if ctx.role == "l1":
            rows = ctx.db.execute("SELECT id FROM alerts WHERE team=? AND assignee=? ORDER BY id",
                                  (USERS[ctx.actor][2], ctx.actor)).fetchall()
        else:
            rows = ctx.db.execute("SELECT d.alert id FROM entitlements d JOIN reviews r ON r.alert=d.alert "
                                  "JOIN alerts a ON a.id=d.alert WHERE d.actor=? AND a.team=? "
                                  "AND (?='qa' OR r.outcome='escalate') ORDER BY d.alert",
                                  (ctx.actor, USERS[ctx.actor][2], ctx.role)).fetchall()
        return [item("Assigned queue", f"{len(rows)} entitled alert(s). " + ", ".join(r["id"] for r in rows),
                     ["Assigned queue"], safe=f"{len(rows)} entitled alerts.")]
    if name == "operations":
        counts = ctx.db.execute("""SELECT count(*) n, sum(CASE WHEN r.alert IS NULL AND a.age>30 THEN 1 ELSE 0 END) aged,
                     count(r.alert) reviewed, sum(CASE WHEN r.outcome='escalate' THEN 1 ELSE 0 END) escalations
                     FROM alerts a LEFT JOIN reviews r ON a.id=r.alert""").fetchone()
        qa = ctx.db.execute("SELECT count(*) n,count(CASE WHEN outcome='missed_escalation' THEN 1 END) missed FROM findings").fetchone()
        ages = ctx.db.execute("""SELECT count(CASE WHEN a.age<=30 THEN 1 END) recent,
            count(CASE WHEN a.age BETWEEN 31 AND 60 THEN 1 END) aged, count(CASE WHEN a.age>60 THEN 1 END) older,
            max(a.age) oldest FROM alerts a LEFT JOIN reviews r ON a.id=r.alert WHERE r.alert IS NULL""").fetchone()
        throughput = ctx.db.execute("""SELECT count(*) FROM reviews WHERE at>=date('now','-7 days')""").fetchone()[0]
        adoption = ctx.db.execute("""SELECT count(*) n,count(DISTINCT t.actor) people,
            count(CASE WHEN t.status='verified' THEN 1 END) verified
            FROM assistant_tasks t JOIN assistant_threads h ON t.thread=h.id WHERE h.role='l1' AND t.answer IS NOT NULL""").fetchone()
        return [item("Local synthetic operations", f"{counts['n']} alerts, {counts['aged']} open and older than 30 days, "
                     f"{counts['reviewed']} recorded reviews, {counts['escalations']} escalations, "
                     f"{qa['n']} QA findings including {qa['missed']} missed-escalation findings.", ["Local workflow records"]),
                item("Aging and throughput in this demo",
                     f"Open ages: {ages['recent']} up to 30 days, {ages['aged']} at 31–60 days, {ages['older']} above 60 days. "
                     f"Oldest open: {ages['oldest'] if ages['oldest'] is not None else 'unavailable'}. "
                     f"{throughput} recorded reviews in the last seven UTC days.", ["Local workflow records"]),
                item("Conversational usage in this demo", f"{adoption['people']} L1 users served, {adoption['n']} served turns, "
                     f"{adoption['verified']} with model-selected and validated references, including mock mode.",
                     ["Conversational task ledger"]),
                item("Case baseline and conditional capacity",
                     "Case input: 46,000 alerts/month and 22 minutes per L1 review. At 80% adoption and 10 minutes "
                     "for every adopted review, the illustrative release is 7,360 hours/month. Human timings remain unmeasured.",
                     ["Supplied case baseline and capacity arithmetic"])]
    if name == "usage":
        result = ctx.db.execute("""SELECT count(*) n,sum(input_tokens) input,sum(output_tokens) output,
                    sum(estimate_micro) cost, count(CASE WHEN estimate_micro IS NULL THEN 1 END) unknown FROM assistant_calls
                    WHERE mode='live' AND at>=? AND status!='dispatching'""", (now()[:10],)).fetchone()
        cost = "unknown" if result["cost"] is None else f"USD {result['cost']/1_000_000:.6f} estimated"
        today_utc = now()[:10]
        values = [item(f"Today's combined total across all agents · {today_utc} UTC",
                     f"Combined total across all agents on {today_utc} (UTC; do not add to per-agent breakdown rows): {result['n']} completed live attempts. "
                     f"Input tokens {result['input'] if result['input'] is not None else 'unreported'}; "
                     f"output tokens {result['output'] if result['output'] is not None else 'unreported'}. "
                     f"Known estimate: {cost}. {result['unknown']} attempt(s) with unknown expenditure.",
                     ["Conversational call ledger"])]
        groups = ctx.db.execute("""SELECT agent,count(*) n,sum(total_tokens) tokens,sum(estimate_micro) cost,
            count(CASE WHEN estimate_micro IS NULL THEN 1 END) unknown,count(CASE WHEN status='timeout' THEN 1 END) timeouts
            FROM assistant_calls WHERE mode='live' AND at>=? GROUP BY agent ORDER BY tokens DESC,agent""", (now()[:10],)).fetchall()
        for row in groups:
            estimate = f"USD {row['cost']/1_000_000:.6f} estimated" if row["cost"] is not None else "estimate unavailable"
            values.append(item(f"Agent breakdown · {row['agent']}", f"Subset for {row['agent']}: {row['n']} attempts, {row['tokens'] if row['tokens'] is not None else 'unreported'} total tokens, "
                               f"{row['timeouts']} timeouts, {estimate}, {row['unknown']} attempts with unknown expenditure.",
                               ["Conversational call ledger"]))
        terms = set(ctx.question["terms"])
        if terms & {"model", "models", "timeouts", "timeout", "fallback", "failures"}:
            for row in ctx.db.execute("""SELECT provider,model,count(*) n, count(CASE WHEN status='timeout' THEN 1 END) timeouts,
                count(CASE WHEN fallback_of IS NOT NULL THEN 1 END) fallback
                FROM assistant_calls WHERE mode='live' AND at>=? GROUP BY provider,model ORDER BY timeouts DESC,model""",
                (now()[:10],)):
                values.append(item("Model availability", f"{row['provider']} {row['model']}: {row['n']} attempts, "
                                   f"{row['timeouts']} timeouts and {row['fallback']} secondary attempts.",
                                   ["Conversational call ledger"]))
        if terms & {"tool", "tools", "frequently", "most"}:
            tools = ctx.db.execute("""SELECT name,count(*) n FROM assistant_tools WHERE at>=?
                                    GROUP BY name ORDER BY n DESC,name LIMIT 8""", (now()[:10],)).fetchall()
            if tools:
                values.append(item("Most frequent tools today · UTC", ", ".join(f"{row['name']} {row['n']}" for row in tools),
                                   ["Conversational tool ledger"]))
        return values
    raise ValueError("Unknown tool")
