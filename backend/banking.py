"""Reproducible, versioned banking ledger and private PDF collections."""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from io import BytesIO
import random
import re
from textwrap import wrap

from fastapi import APIRouter, HTTPException, Request, Response
from pypdf import PdfReader

from .access import accessible, session
from .evidence import money, timestamp
from .seed import fixture
from .store import connect, role_code

router = APIRouter()
VERSION = 2
ROLES = ("l1", "l2", "qa", "cco", "owner")
SCHEMA = """
CREATE TABLE IF NOT EXISTS banking_version(version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS banking_customers(
 version INTEGER, id TEXT, alert TEXT REFERENCES alerts(id), name TEXT, kind TEXT, activity TEXT,
 annual_minor INTEGER, opened TEXT, baseline TEXT, branch TEXT, assigned_risk TEXT,
 cutoff TEXT, window_start TEXT, window_end TEXT, review_complete INTEGER,
 PRIMARY KEY(version,id), UNIQUE(version,alert)
);
CREATE TABLE IF NOT EXISTS banking_accounts(
 version INTEGER, id TEXT, customer TEXT, kind TEXT, cutoff TEXT, opening_minor INTEGER, closing_minor INTEGER,
 PRIMARY KEY(version,id), FOREIGN KEY(version,customer) REFERENCES banking_customers(version,id)
);
CREATE TABLE IF NOT EXISTS banking_transactions(
 version INTEGER, id TEXT, account TEXT, posted TEXT, direction TEXT CHECK(direction IN ('credit','debit')),
 minor INTEGER CHECK(minor>0), channel TEXT, narration TEXT, counterparty TEXT, balance_minor INTEGER, source TEXT,
 currency TEXT NOT NULL DEFAULT 'INR' CHECK(currency='INR'),
 PRIMARY KEY(version,id), FOREIGN KEY(version,account) REFERENCES banking_accounts(version,id)
);
CREATE INDEX IF NOT EXISTS banking_tx_scope ON banking_transactions(version,account,posted);
CREATE TABLE IF NOT EXISTS banking_documents(
 version INTEGER, id TEXT, alert TEXT, customer TEXT, account TEXT, collection TEXT NOT NULL,
 kind TEXT, title TEXT, issued TEXT, status TEXT, checksum TEXT, pages INTEGER, pdf BLOB,
 PRIMARY KEY(version,id), FOREIGN KEY(version,customer) REFERENCES banking_customers(version,id),
 FOREIGN KEY(version,account) REFERENCES banking_accounts(version,id), FOREIGN KEY(alert) REFERENCES alerts(id),
 CHECK(collection IN ('policy','customer'))
);
CREATE TABLE IF NOT EXISTS banking_pages(
 version INTEGER, document TEXT, page INTEGER, body TEXT, model_passage TEXT, PRIMARY KEY(version,document,page),
 FOREIGN KEY(version,document) REFERENCES banking_documents(version,id)
);
CREATE TABLE IF NOT EXISTS banking_chunks(
 version INTEGER, document TEXT, page INTEGER, section TEXT, checksum TEXT, passage TEXT,
 PRIMARY KEY(version,document,page), FOREIGN KEY(version,document,page) REFERENCES banking_pages(version,document,page)
);
CREATE TABLE IF NOT EXISTS banking_relationships(
 version INTEGER NOT NULL, id TEXT NOT NULL, alert TEXT NOT NULL REFERENCES alerts(id), account TEXT,
 kind TEXT NOT NULL, verification TEXT NOT NULL, issued TEXT NOT NULL, provenance TEXT NOT NULL,
 PRIMARY KEY(version,id), FOREIGN KEY(version,account) REFERENCES banking_accounts(version,id)
);
CREATE TABLE IF NOT EXISTS banking_account_grants(
 version INTEGER NOT NULL, alert TEXT NOT NULL REFERENCES alerts(id), account TEXT NOT NULL,
 PRIMARY KEY(version,alert,account), FOREIGN KEY(version,account) REFERENCES banking_accounts(version,id)
);
CREATE VIRTUAL TABLE IF NOT EXISTS banking_policy_fts USING fts5(version UNINDEXED, document UNINDEXED, page UNINDEXED, body);
CREATE VIRTUAL TABLE IF NOT EXISTS banking_customer_fts USING fts5(version UNINDEXED, document UNINDEXED, page UNINDEXED, body);
"""

POLICIES = (
    ("AML Investigation SOP", (
        "Verify the alert rule, review window, transaction cutoff and triggering activity. Cross-check KYC, declared activity and linked relationships.",
        "Inspect missing, stale and conflicting evidence. Record which source versions were reviewed and why each limitation matters.",
        "An employee makes and records the disposition in the approved workflow after reviewing the evidence.")),
    ("L1 Investigation Checklist", (
        "Check the assigned alert, review window, transaction channels and figures against the source extract.",
        "Verify KYC, declared income or turnover, linked accounts and any conflicts. Document unresolved gaps before recording a human decision.")),
    ("L2 Handover Procedure", (
        "Retrieve the exact reviewed L1 evidence pack and decision rationale from the authorised handover.",
        "Compare subsequent evidence separately. Record unresolved questions and a traceable investigation chronology.")),
    ("QA Review Checklist", (
        "Replay the evidence available to the original investigator. Verify citations and compare the recorded rationale with material facts.",
        "A reviewer records any finding after review. The QA assistant never reopens an alert by itself.")),
    ("Evidence Verification Procedure", (
        "Check source identity, document version, effective date and page reference. Independently reconcile totals against the ledger.",
        "Keep conflicting records visible together. Label extracts with insufficient coverage as incomplete.")),
    ("AI Usage Guidelines", (
        "Use AI to locate source evidence, calculate verified figures and draft text for inspection.",
        "Treat generated suggestions as unverified until checked. Do not use AI to assign risk categories or make dispositions.")),
    ("Privacy and Data Handling Policy", (
        "Keep customer documents and private employee conversations inside the authorised workspace.",
        "Use minimum necessary masked context for approved inference. Review retention, residency and access with the data protection owner.")),
    ("Access Control Policy", (
        "Require a valid employee session and enforce role, team, case and document entitlement on every request.",
        "Recheck access before downloads, results publication and state-changing actions. Escalate suspected access anomalies through approved channels.")),
    ("Escalation and Closure Procedure", (
        "Use the exact reviewed pack and record a rationale. Verify the action, destination and evidence version before explicit human confirmation.",
        "Escalated cases become available only to entitled investigators. Production dispositions are entered by staff in the approved vendor interface.")),
    ("Operational Incident and Fallback Procedure", (
        "Keep deterministic sources visible during model timeouts or unavailable inference. Mark any missing analysis and avoid repeating paid requests automatically.",
        "Record safe failure metadata and preserve existing reviews. The operational owner assesses repeated faults.")),
    ("Transaction Reconciliation Standard", (
        "Reconcile opening balance plus posted credits less posted debits to closing balance. Apply transaction filters inside the applicable source cutoff.",
        "Compare cash activity against historical cash in the same channel. Treat declarations and account inflows as different measures.")),
    ("Evidence Records and Versioning SOP", (
        "Preserve immutable copies of reviewed evidence and associated review decisions. Record version and effective date at the point of use.",
        "Keep private assistant sessions separate from official handover and QA records.")),
)


def inr(minor):
    return f"INR {Decimal(minor) / 100:,.2f}"


def pdf_literal(value):
    return value.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def render_pdf(ref, title, issued, status, pages, *, statement=False):
    """Small text-only PDF writer using standard fonts, searchable text and deterministic bytes."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    children = []
    for index, lines in enumerate(pages, 1):
        content = [b"0.06 0.15 0.24 rg 0 707 595 135 re f",
                   b"0.00 0.49 0.50 rg 0 702 595 5 re f"]

        def line(text, x, y, size=10, font=1, color=".11 .17 .23"):
            content.append(f"{color} rg BT /F{font} {size} Tf {x} {y} Td (".encode()
                           + pdf_literal(text) + b") Tj ET")

        line("HARBOURLINE BANK", 40, 799, 15, 2, "1 1 1")
        line("FINANCIAL CRIME OPERATIONS  /  RESTRICTED EVIDENCE", 40, 780, 8, 1, ".63 .84 .84")
        line(title, 40, 740, 20, 2, "1 1 1")
        line("SYNTHETIC — DEMO ONLY", 40, 679, 11, 2, ".56 .22 .14")
        line(f"{ref}   |   v{VERSION}   |   {issued}   |   {status}", 40, 653, 9)
        if statement:
            for offset in range(4, len(lines)):
                if offset % 2 == 0:
                    content.append(f".93 .96 .97 rg 38 {616-offset*15} 519 14 re f".encode())
        for offset, value in enumerate(lines):
            line(value, 42, 620-offset*15, 8.75 if statement else 10, 3 if statement else 1)
        line(f"Harbourline internal simulation                       Page {index} of {len(pages)}", 40, 38, 9)
        stream = b"\n".join(content)
        number = len(objects) + 1
        children.append(f"{number} 0 R")
        objects.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {number+1} 0 R "
                        "/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>").encode())
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Count {len(children)} /Kids [{' '.join(children)}] >>".encode()
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    cross_reference = len(output)
    output.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{cross_reference}\n%%EOF\n".encode())
    return bytes(output)


@dataclass(frozen=True)
class Document:
    ref: str
    kind: str
    title: str
    issued: str
    status: str
    pages: list
    model: list
    account: str | None = None


def extracted_pages(pdf):
    """Use the published bytes as the source of page boundaries and searchable text."""
    return [page.extract_text(extraction_mode="plain").splitlines()
            for page in PdfReader(BytesIO(pdf), strict=True).pages]


def statement_postings(extracted):
    return [line.strip() for line in extracted
            if re.fullmatch(r"20\d{2}-\d{2}-\d{2}\s+[A-Za-z ]+\s+(?:credit|debit)\s+INR [0-9,.]+\s+INR [0-9,.]+", line.strip())]


def masked_page(doc, lines, extracted, authored, verified_source):
    # Emit just the trusted fields represented in this document type. The expected text comes from
    # structured financial/KYC fixtures, not from untrusted PDF instructions or LF-delimited labels.
    clean = " ".join(" ".join(extracted).split())
    planned = " ".join(" ".join(lines).split())
    if planned and planned not in clean:
        raise ValueError(f"PDF/source text mismatch for {doc.ref}")
    if not verified_source:
        return ""
    if doc.kind == "statement":
        postings = statement_postings(extracted)
        return " ".join((authored, *postings[-3:]))
    if doc.kind in {"policy", "kyc", "declaration", "employment", "ownership", "business", "funds", "identity", "address", "relationship"}:
        expected = " ".join(authored.split())
        # These facts may appear over multiple wrapped lines; no original header or human identity is forwarded.
        if expected in clean:
            return clean[clean.index(expected):clean.index(expected)+len(expected)]
        candidates = re.split(r"(?<=\.)\s+", expected)
        present = [fact for fact in candidates if fact in clean]
        return " ".join(present)
    return ""


def add_document(db, doc, alert=None, customer=None, *, verified_source=False):
    collection = "customer" if customer else "policy"
    pdf = render_pdf(doc.ref, doc.title, doc.issued, doc.status, doc.pages, statement=doc.kind == "statement")
    checksum = sha256(pdf).hexdigest()
    extracted = extracted_pages(pdf)
    db.execute("INSERT INTO banking_documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        VERSION, doc.ref, alert, customer, doc.account, collection, doc.kind, doc.title, doc.issued,
        doc.status, checksum, len(extracted), pdf))
    for page, (lines, raw, approved) in enumerate(zip(doc.pages, extracted, doc.model, strict=True), 1):
        safe = masked_page(doc, lines, raw, approved, verified_source)
        # The original PDF stays a separate authenticated object. This feed holds the indexable projection.
        db.execute("INSERT INTO banking_pages VALUES (?,?,?,?,?)", (VERSION, doc.ref, page, "\n".join(lines), safe))
        db.execute("INSERT INTO banking_chunks VALUES (?,?,?,?,?,?)", (VERSION, doc.ref, page, doc.kind, checksum, safe))
        searchable = " ".join(statement_postings(raw)) if verified_source and doc.kind=="statement" else ""
        db.execute(f"INSERT INTO banking_{collection}_fts VALUES (?,?,?,?)",
                   (VERSION, doc.ref, page, f"{doc.title} {doc.kind} {doc.status} {safe} {searchable}"))


def archetype(n, business):
    business_profiles = ("Textile manufacturer", "Agricultural wholesaler", "Instrument workshop",
                         "Paper distributor", "Design studio", "Industrial trader", "Logistics operator",
                         "Component manufacturer", "Packaging company", "Garden supply merchant")
    if business:
        return business_profiles[n//3-1]
    if n in (2, 20):
        return "Freelance design and event work"
    return ("Salaried employee", "Pensioner", "Postgraduate student",
            "Self-employed service provider", "Independent contractor")[n % 5]


def supplementary_profile(n):
    data = fixture(n)
    profile = archetype(n, data["type"]=="Business")
    if data["type"]=="Business":
        annual = (7_200_000,15_400_000,9_200_000,15_600_000,4_800_000,
                  17_400_000,21_800_000,19_100_000,8_800_000,12_200_000)[n//3-1]
    elif profile in ("Salaried employee","Independent contractor"):
        annual = 820_000+n*28_000
    elif profile=="Pensioner":
        annual = 440_000+n*8_000
    elif profile=="Postgraduate student":
        annual = 250_000+n*7_200
    elif profile=="Self-employed service provider":
        annual = 670_000+n*34_000
    else:
        return data
    data["profile"]["annual_income"] = f"{annual}.00"
    return data


def ordinary_history(n, account, start, end, monthly, business, rule, *, linked=False):
    rng = random.Random(9291 + n * 23 + linked)
    profile = archetype(n, business)
    frequent = business and rule not in {"VND-03", "VND-05"} and not linked
    merchant = ("Grocer", "Utility provider", "Rent or lease", "Card merchant", "Fuel supplier",
                "Wholesale stock", "Tuition provider", "Mobile carrier")
    stable = "Pension credit" if profile == "Pensioner" else "Stipend credit" if "student" in profile else "Payroll credit"
    for month in range(6):
        monthly_start = start + timedelta(days=30*month)
        count = (20 if linked else 25) + rng.randrange(-4, 6)
        offsets = sorted(rng.sample(range(29), min(count, 29)))
        credit_count = (2+rng.randrange(6)) if frequent else (2 if n%4 == 0 and not linked and rule != "VND-03" else 1)
        credit_days = set(rng.sample(offsets[:11], credit_count))
        cash_day = rng.choice(offsets[12:]) if not linked and rule not in {"VND-03", "VND-05"} and month%3!=n%3 else -1
        for index, offset in enumerate(offsets, 1):
            posted = monthly_start+timedelta(days=offset,hours=rng.randrange(6,22),minutes=rng.randrange(60))
            if posted >= end:
                break
            if offset in credit_days:
                available = ("NEFT","RTGS","UPI","IMPS") if frequent else ("NEFT","NEFT","IMPS")
                channel = rng.choice(available) if rule != "VND-05" else "NEFT"
                recurring = (index+offset)%3 if frequent else 0
                narration = "Trade receipt" if business else (stable if profile in {"Pensioner","Salaried employee","Postgraduate student"}
                                                                else "Client invoice settlement")
                side = "credit"
                minor = monthly*rng.randint(82,110)//((360 if linked else 100)*credit_count)
                counterparty = f"CP-IN-{n:03}-{recurring}"
            elif offset == cash_day:
                channel, side, narration = "Cash", "credit", "Branch cash deposit"
                minor = rng.randint(24_000, 135_000)*100 if business else rng.randint(1100, 8100)*100
                counterparty = f"CP-CASH-{n:03}"
            else:
                recurring = rng.randrange(len(merchant))
                channel = rng.choice(("UPI","Card","ATM","IMPS","NEFT","UPI") if not frequent else ("NEFT","UPI","RTGS","IMPS","Card"))
                side, narration = "debit", merchant[recurring]
                minor = monthly*rng.randint(3,25)//(660 if not linked else 2500)
                counterparty = f"CP-OUT-{n:03}-{recurring}"
            yield (f"HIST-{account[-3:]}-{'L' if linked else 'P'}-{month+1}-{index:02}", posted,
                   side, minor, channel, narration, "Synthetic core posting", counterparty)


def posting_ledger(db, n, source, account, cutoff, *, linked=False, paired=False):
    start = timestamp(source["window_start"])
    monthly = int(Decimal(source["profile"]["annual_income"]) * 100) // 12
    opened = start - timedelta(days=155)
    rule = source["trigger"]["code"]
    records = []
    # No activity in the documented dormant period. A missing extract stays missing.
    if rule != "VND-04" and source["transactions"] is not None:
        records.extend(ordinary_history(n, account, opened, start - timedelta(days=1), monthly,
                                        source["type"] == "Business", rule, linked=linked))
    if paired and rule != "VND-04":
        other = source["account"] if linked else f"SYN-L-{n:03}"
        for k in range(1,4):
            incoming = (k%2==1) == linked
            transfer = f"INT-{n:03}-{k}"
            posted = start-timedelta(days=15+27*k,hours=k)
            amount = monthly*(17+n%6+k)//100
            records.append((transfer+("-C" if incoming else "-D"), posted, "credit" if incoming else "debit",
                            amount, "Internal", "Transfer between authorised accounts", transfer, other))
    if not linked:
        for item in source["transactions"] or ():
            posted, amount = timestamp(item["at"]), money(item["amount"])
            if posted and posted < timestamp(source["window_end"]) and posted <= cutoff and amount and item["account"] == account:
                records.append((item["id"], posted, item["direction"], int(amount * 100), item["channel"],
                                "Recorded alert-source posting", "Operational alert extract v4", f"CP-ALERT-{n:03}-{item['channel']}"))
    records.sort(key=lambda item: (item[1], item[0]))
    opening = monthly * ((160 + (n * 37)%145) if not linked else (48 + (n * 19)%90)) // 100
    running_delta, minimum = 0, 0
    for _, _, side, minor, *_ in records:
        running_delta += minor if side == "credit" else -minor
        minimum = min(minimum,running_delta)
    opening = max(opening,-minimum+monthly//5)
    balance = opening
    transactions = []
    for ref, posted, side, minor, channel, narration, origin, counterparty in records:
        balance += minor if side == "credit" else -minor
        if balance < 0:
            raise ValueError(f"Overdrawn synthetic ledger {account}")
        transactions.append((VERSION, ref, account, posted.isoformat(), side, minor, channel, narration,
                             counterparty, balance, origin))
    db.execute("INSERT INTO banking_accounts VALUES (?,?,?,?,?,?,?)",
               (VERSION, account, source["customer"], "Linked" if linked else "Primary",
                cutoff.isoformat(), opening, balance))
    db.executemany("INSERT INTO banking_transactions(version,id,account,posted,direction,minor,channel,narration,"
                   "counterparty,balance_minor,source) VALUES (?,?,?,?,?,?,?,?,?,?,?)", transactions)
    return opening, balance, transactions


def customer_documents(n, source, accounts, ledgers, cutoff, review_complete):
    end = timestamp(source["window_end"])
    issue = end.date().isoformat()
    customer = source["customer"]
    human_header = [f"Customer: {source['name']}", f"Bank customer reference: {customer}"]
    business = source["type"] == "Business"
    annual = inr(int(Decimal(source["profile"]["annual_income"]) * 100))
    def record(kind, title, text, safe, *, issued=issue, status="Recorded", suffix=""):
        lines = human_header + [""] + [line for paragraph in text for line in wrap(paragraph, 91)]
        return Document(f"DOC-{n:03}-{kind.upper()}{suffix}", kind, title, issued, status, [lines], [safe])
    for i, kyc in enumerate(source["kyc"], 1):
        if kyc["customer"] != customer:
            continue
        issued = kyc["as_of"][:10]
        status = ("Stale" if (end.date()-date.fromisoformat(issued)).days > 90 else
                  "Conflicting" if len(source["kyc"]) > 1 else kyc["state"])
        details = f"Verification state: {kyc['state']}. Declared country: {kyc['country']}. Checked: {issued}."
        yield record("kyc", "KYC verification report", [details, "Bank staff verification extract. Review status and source date alongside other evidence."],
                     details, issued=issued, status=status, suffix=f"-{i}")
        if i == 1 and (n % 2 == 0 or n == 1):
            yield record("identity", "Bank identity verification extract",
                         [f"Fictional bank verification reference: ID-CHECK-{n:03}.", details,
                          "Bank-generated verification summary. This is not an identity credential."],
                         details, issued=issued, status=status)
        if i == 1 and (n % 2 == 1 or n == 2):
            yield record("address", "Address verification report",
                         [f"Fictional service region: {kyc['country']}, Harbourline branch district {n%5+1}.", details],
                         details, issued=issued, status=status)
    status = "Incomplete" if n in (7, 14, 19) else "Customer declared"
    declaration = f"Annual {'turnover' if business else 'income'}: {annual}. Verification: {status}."
    yield record("declaration", "Turnover declaration" if business else "Income declaration",
                 [declaration, f"Declared activity: {archetype(n, business)}."], declaration, status=status)
    if business:
        yield record("ownership", "Beneficial ownership declaration", [f"Fictional bank verification extract BO-CHK-{n:03}.",
                     f"Declared controlling interests: {(60+n%28)}% and {40-n%28}%.",
                     "Independent validation pending."],
                     f"Declared controlling interests: {60+n%28}% and {40-n%28}%. Independent validation pending.", status="Pending")
        yield record("business", "Business verification extract",
                     [f"Fictional bank file REG-CHK-{n:03}.", f"Line of business: {archetype(n, True)}.", f"Bank registration reviewed: {issue}."],
                     f"Line of business: {archetype(n, True)}. Bank registration reviewed: {issue}.")
    else:
        activity = archetype(n, False)
        yield record("employment", "Employment and activity record", [f"Declared occupation: {activity}.", declaration],
                     f"Declared occupation: {activity}. {declaration}", status=status)
    relations = list(relationship_records(n, source, accounts))
    if relations:
        notes = [f"{kind}: {status}." for _,kind,status in relations]
        refs = [f"Primary: {accounts[0]}. Linked: {accounts[1]}."] if len(accounts)>1 else []
        yield record("relationship", "Account relationship verification", refs+notes, " ".join(notes),
                     status="Conflicting" if any(r[2]=="Conflicting" for r in relations) else "Recorded")
    if n in (2, 12, 17, 22, 27):
        context = ("Customer declaration mentions event invoices and cash settlements. Independent corroboration is pending."
                   if not business else "Customer attributes cash to trade invoices. Independent corroboration is pending.")
        yield record("funds", "Source-of-funds declaration", [context], context, status="Pending")
    for account, (opening, closing, transactions) in zip(accounts, ledgers, strict=True):
        if not transactions:
            continue
        pages, model_pages = [], []
        status = "Partial extract" if not review_complete else "Reconciled"
        for first in range(0, len(transactions), 32):
            batch = transactions[first:first+32]
            credits = sum(row[5] for row in batch if row[4] == "credit")
            debits = sum(row[5] for row in batch if row[4] == "debit")
            page_open = transactions[first-1][9] if first else opening
            header = [f"{source['name']}   |   {account}   |   INR",
                      f"Ledger opening {inr(opening)}   /   Closing {inr(closing)}",
                      f"Page opening {inr(page_open)}   /   Closing {inr(batch[-1][9])}",
                      "", "Posted       Channel      Side           Amount          Balance"]
            pages.append(header + [f"{row[3][:10]}   {row[6]:12} {row[4]:6} {inr(row[5]):>14} {inr(row[9]):>16}"
                                   for row in batch])
            total_credit = sum(row[5] for row in transactions if row[4] == "credit")
            total_debit = sum(row[5] for row in transactions if row[4] == "debit")
            if first == 0:
                summary = (f"Full extract {transactions[0][3][:10]} through {transactions[-1][3][:10]}. "
                           f"{len(transactions)} postings. Opening {inr(opening)}, credits {inr(total_credit)}, "
                           f"debits {inr(total_debit)}, closing {inr(closing)}.")
                pages[-1][3] = f"Totals: {inr(total_credit)} credited / {inr(total_debit)} debited"
            else:
                summary = ""
            relationship = "Primary account" if account == accounts[0] else "Linked account"
            model_pages.append(f"{relationship}. {summary} Statement entries {batch[0][3][:10]} to {batch[-1][3][:10]}. "
                               f"Page credits {inr(credits)}. Page debits {inr(debits)}. "
                               f"Page closing balance {inr(batch[-1][9])}. Status: {status}.")
        yield Document(f"DOC-{n:03}-STATEMENT-{'L' if account == accounts[-1] and len(accounts)>1 else 'P'}",
                       "statement", "Account statement", cutoff.date().isoformat(), status, pages, model_pages, account)


def initialize_banking(path):
    with connect(path) as db:
        db.executescript(SCHEMA)
    with connect(path, write=True) as db:
        if db.execute("SELECT 1 FROM banking_version WHERE version=?", (VERSION,)).fetchone():
            return
        for index, (title, paragraphs) in enumerate(POLICIES, 1):
            pages = [[line for paragraph in (
                "Illustrative internal Harbourline Bank policy. Applies to the synthetic workspace only.", "", *paragraphs)
                for line in wrap(paragraph, 91) or [""]]]
            add_document(db, Document(f"POL-{index:02}", "policy", title, "2026-07-01", "Illustrative", pages,
                                      [" ".join(paragraphs)]), verified_source=True)
        pending_relationships = []
        for n in range(1, 31):
            source = supplementary_profile(n)
            alert = f"ALT-{n:03}"
            cutoff = timestamp(source["transaction_as_of"])
            complete = source["trigger"]["observed"] is not None
            profile = source["profile"]
            db.execute("INSERT INTO banking_customers VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                VERSION, source["customer"], alert, source["name"], source["type"], archetype(n, source["type"]=="Business"),
                int(Decimal(profile["annual_income"])*100), profile["opened_at"], profile["baseline"],
                ("North" if n <= 20 else "South") + f" service branch {n%5+1}",
                "Standard" if n % 7 else "Enhanced review", cutoff.isoformat(),
                timestamp(source["window_start"]).isoformat(), timestamp(source["window_end"]).isoformat(), complete))
            accounts = [source["account"]]
            # These additional same-owner relationships belong to the supplementary corpus, not the frozen alert extract.
            if n not in (6, 7, 8, 9, 10, 13, 14, 15, 19, 24):
                accounts.append(f"SYN-L-{n:03}")
            ledgers = [posting_ledger(db, n, source, account, cutoff, linked=i>0, paired=len(accounts)>1)
                       for i, account in enumerate(accounts)]
            db.executemany("INSERT INTO banking_account_grants VALUES (?,?,?)", [(VERSION, alert, a) for a in accounts])
            for index, relation in enumerate(relationship_records(n, source, accounts), 1):
                pending_relationships.append((VERSION, f"REL-{n:03}-{index}", alert, *relation,
                                              source["window_end"][:10], "Supplementary relationship register"))
            for doc in customer_documents(n, source, accounts, ledgers, cutoff, complete):
                add_document(db, doc, alert, source["customer"], verified_source=True)
        db.executemany("INSERT INTO banking_relationships VALUES (?,?,?,?,?,?,?,?)",pending_relationships)
        db.execute("INSERT INTO banking_version VALUES (?)", (VERSION,))
        for table in ("banking_customers", "banking_accounts", "banking_transactions", "banking_documents", "banking_pages", "banking_chunks", "banking_relationships", "banking_account_grants"):
            for action in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action.lower()}
                    BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'versioned banking record is immutable'); END""")


def scope_customer(db, row):
    if row is None:
        return None
    try:
        source = json.loads(row["source"])
    except (ValueError, TypeError):
        return None
    if not isinstance(source, dict):
        return None
    stored = db.execute("SELECT * FROM banking_customers WHERE version=? AND alert=? AND id=?",
                        (VERSION, row["id"], source.get("customer"))).fetchone()
    if stored and source == fixture(int(row["id"][-3:])):
        return stored
    return None


def visible_document(db, actor, row, doc, version=VERSION):
    record = db.execute("SELECT * FROM banking_documents WHERE version=? AND id=?", (version, doc)).fetchone()
    if record and record["collection"] == "policy":
        return record
    customer = scope_customer(db, row)
    if record and role_code(actor) == "qa":
        raise HTTPException(404, "Supplementary documents are outside historical QA replay.")
    if record and customer and record["customer"] == customer["id"] and record["alert"] == row["id"]:
        accessible(db, actor, row["id"])
        if record["account"] and record["version"] >= 2 and not account_granted(db, row["id"], record["account"], record["version"]):
            raise HTTPException(404, "Document unavailable in this workspace.")
        return record
    raise HTTPException(404, "Document unavailable in this workspace.")


def doc_ref(row, page=1):
    return {key: row[key] for key in ("id", "version", "title", "kind", "issued", "status", "checksum", "pages")} | {"page": page}


def case_document_inventory(db, actor, row):
    customer = scope_customer(db,row)
    if not customer or role_code(actor) not in {"l1","l2"}:
        return None, set()
    accessible(db,actor,row["id"])
    permitted, restricted = [], set()
    for doc in db.execute("""SELECT id,kind,account FROM banking_documents
        WHERE version=? AND collection='customer' AND customer=? AND alert=? ORDER BY id""",
        (VERSION,customer["id"],row["id"])):
        if doc["account"] and not account_granted(db,row["id"],doc["account"]):
            restricted.add(doc["kind"])
        else:
            permitted.append(doc_ref(visible_document(db,actor,row,doc["id"])))
    return permitted, restricted


def search_documents(db, actor, row, collection, query="", *, kind=None, limit=8, document=None, account=None):
    customer = scope_customer(db, row) if collection == "customer" else None
    if collection == "customer" and (not customer or role_code(actor) == "qa"):
        return []
    table = "banking_policy_fts" if collection == "policy" else "banking_customer_fts"
    where = ["d.version=?", "d.collection=?"]
    params = [VERSION, collection]
    if customer:
        accessible(db, actor, row["id"])
        where += ["d.customer=?", "d.alert=?", "(d.account IS NULL OR EXISTS(SELECT 1 FROM banking_account_grants g WHERE g.version=d.version AND g.alert=d.alert AND g.account=d.account))"]
        params += [customer["id"], row["id"]]
    if account:
        if not row or not account_granted(db, row["id"], account):
            raise HTTPException(404, "Account evidence unavailable.")
        where.append("d.account=?")
        params.append(account)
    if kind:
        where.append("d.kind=?")
        params.append(kind)
    if document:
        where.append("d.id=?")
        params.append(document)
    terms = re.findall(r"[A-Za-z0-9]{2,}", query.lower())[:16]
    exact_dates = re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", query)
    matching = " OR ".join(f'"{value}"' for value in (exact_dates or terms))
    constraint = " AND ".join(where)
    base = ("JOIN banking_documents d ON d.version=p.version AND d.id=p.document WHERE " + constraint)
    if matching:
        # Entitlement first: rank only the authorised page set using a materialised scope.
        sql = f"""WITH permitted AS MATERIALIZED (SELECT p.version,p.document,p.page
                  FROM banking_pages p {base})
                  SELECT f.document,f.page FROM {table} f JOIN permitted a
                  ON a.version=f.version AND a.document=f.document AND a.page=f.page
                  WHERE {table} MATCH ? ORDER BY bm25({table}), f.document, f.page LIMIT ?"""
        hits = db.execute(sql, (*params, matching, limit)).fetchall()
    else:
        page_filter = ("" if document else
                       " AND (p.page=1 OR p.page=d.pages)" if kind == "statement" else " AND p.page=1")
        hits = db.execute(f"SELECT p.document,p.page FROM banking_pages p {base}{page_filter} "
                          "ORDER BY d.id,p.page LIMIT ?", (*params, limit)).fetchall()
    results = []
    for hit in hits:
        item = visible_document(db, actor, row, hit["document"])
        page = db.execute("SELECT passage,section,checksum FROM banking_chunks WHERE version=? AND document=? AND page=?",
                          (VERSION, item["id"], hit["page"])).fetchone()
        if page and page["checksum"] == item["checksum"]:
            passage = page["passage"]
            if exact_dates and item["kind"]=="statement":
                original = db.execute("SELECT body FROM banking_pages WHERE version=? AND document=? AND page=?",
                                      (VERSION,item["id"],hit["page"])).fetchone()[0]
                matches = [line for line in statement_postings(original.splitlines()) if line[:10] in exact_dates]
                if matches:
                    passage = "Selected statement postings. " + "; ".join(matches[:4]) + ". " + passage
            results.append((doc_ref(item, hit["page"]) | {"section": page["section"]}, passage))
    return results


@router.get("/investigation/documents")
def documents(request: Request, alert: str | None = None, collection: str = "customer", q: str = "", kind: str | None = None):
    if collection not in ("customer", "policy") or len(q)>160 or kind not in (None,"relationship","ownership"):
        raise HTTPException(422, "Invalid document query.")
    with connect(request.app.state.db) as db:
        employee = session(request, db, *ROLES)
        row = accessible(db, employee["actor"], alert) if alert else None
        items = search_documents(db, employee["actor"], row, collection, q, kind=kind, limit=24)
        return [ref | {"excerpt": excerpt} for ref, excerpt in items]


@router.get("/investigation/documents/{doc}/{version}")
def download(doc: str, version: int, request: Request, alert: str | None = None, download: bool = False):
    with connect(request.app.state.db) as db:
        employee = session(request, db, *ROLES)
        row = accessible(db, employee["actor"], alert) if alert else None
        item = visible_document(db, employee["actor"], row, doc, version)
        disposition = "attachment" if download else "inline"
        return Response(item["pdf"], media_type="application/pdf", headers={
            "Content-Disposition": f'{disposition}; filename="{item["id"]}-v{version}.pdf"',
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'self'"})


@router.get("/investigation/documents/{doc}/{version}/pages/{page}")
def document_page(doc: str, version: int, page: int, request: Request, alert: str | None = None):
    with connect(request.app.state.db) as db:
        employee = session(request, db, *ROLES)
        row = accessible(db, employee["actor"], alert) if alert else None
        item = visible_document(db, employee["actor"], row, doc, version)
        result = db.execute("SELECT body FROM banking_pages WHERE version=? AND document=? AND page=?",
                            (version, item["id"], page)).fetchone()
        if not result:
            raise HTTPException(404, "Document page unavailable.")
        return doc_ref(item, page) | {"text": result["body"]}


def relationship_records(n, source, accounts):
    if len(accounts)>1:
        yield accounts[1], "Same legal holder" if n%3 else "Joint account", "Verified"
    if n == 15:
        yield None, "Mislinked account record", "Conflicting"
    if n%2 == 0:
        kind = ("Authorised signatory", "Business ownership", "Beneficial ownership", "Joint account")[n%8//2]
        target = 3*((n//2+2)%10+1) if kind in {"Business ownership","Beneficial ownership"} else (n+8)%30+1
        yield f"SYN-A-{target:03}", kind, "Unverified" if n%4 else "Conflicting"
    if n%3 == 1:
        yield None, "Recurring counterparty", "Observed transfers only"
    if n%3 == 2:
        yield None, "Transaction-derived connection", "Observed transfers only"


def account_granted(db, alert, account, version=VERSION):
    return db.execute("SELECT 1 FROM banking_account_grants WHERE version=? AND alert=? AND account=?",
                      (version, alert, account)).fetchone() is not None


def authorised_account(db, row, ref):
    customer = scope_customer(db, row)
    if not customer or not account_granted(db, row["id"], ref):
        raise HTTPException(404, "Account evidence unavailable.")
    account = db.execute("SELECT * FROM banking_accounts WHERE version=? AND id=? AND customer=?",
                         (VERSION, ref, customer["id"])).fetchone()
    if not account:
        raise HTTPException(404, "Account evidence unavailable.")
    return account


def related_records(db, row):
    customer = scope_customer(db, row)
    if not customer:
        return {"version": VERSION, "relationships": [], "limitation": "No matching supplementary corpus."}
    results = []
    for relation in db.execute("SELECT * FROM banking_relationships WHERE version=? AND alert=? ORDER BY id",
                               (VERSION, row["id"])):
        result = {k: relation[k] for k in ("id","kind","verification","issued","provenance")}
        account = relation["account"]
        permitted = bool(account and account_granted(db, row["id"], account) and db.execute(
            "SELECT 1 FROM banking_accounts WHERE version=? AND id=? AND customer=?",(VERSION,account,customer["id"])).fetchone())
        results.append(result | {"account": account if permitted else None,
                                 "access": "Authorised" if permitted else "Relationship metadata only"})
    return {"version": VERSION, "relationships": results, "limitation": None}


def paired_movements(db, row):
    return db.execute("""SELECT a.source reference,a.account origin,b.account destination,a.posted,a.minor,
                       a.id debit,b.id credit FROM banking_transactions a JOIN banking_transactions b
                       ON b.version=a.version AND b.source=a.source AND b.direction='credit'
                         AND b.posted=a.posted AND b.minor=a.minor AND b.account<>a.account
                       JOIN banking_account_grants x ON x.version=a.version AND x.account=a.account AND x.alert=?
                       JOIN banking_account_grants y ON y.version=b.version AND y.account=b.account AND y.alert=x.alert
                       WHERE a.version=? AND a.direction='debit' AND a.channel='Internal' AND b.channel='Internal'
                       ORDER BY a.posted,a.id""", (row["id"], VERSION)).fetchall()


@router.get("/investigation/accounts/{alert}")
def accounts(request: Request, alert: str):
    with connect(request.app.state.db) as db:
        employee = session(request, db, "l1", "l2")
        row = accessible(db, employee["actor"], alert)
        result = related_records(db, row)
        customer = scope_customer(db, row)
        result["accounts"] = []
        result["movements"] = []
        if customer:
            result["accounts"] = [
                {"id": account["id"], "kind": account["kind"]} for account in db.execute("""
                      SELECT a.id,a.kind FROM banking_accounts a JOIN banking_account_grants g
                       ON g.version=a.version AND g.account=a.id WHERE g.version=? AND g.alert=? AND a.customer=?
                      ORDER BY a.kind DESC""", (VERSION, alert, customer["id"]))]
            result["movements"] = [dict(item) for item in paired_movements(db, row)]
            result["profile"] = {"activity": customer["activity"], "kind": customer["kind"], "annual_minor": customer["annual_minor"]}
            result["external_totals"] = dict(db.execute("""SELECT
               coalesce(sum(CASE WHEN t.direction='credit' THEN t.minor END),0) credits,
               coalesce(sum(CASE WHEN t.direction='debit' THEN t.minor END),0) debits
               FROM banking_transactions t JOIN banking_account_grants g ON g.version=t.version AND g.account=t.account
               WHERE g.version=? AND g.alert=? AND t.channel<>'Internal'""", (VERSION, alert)).fetchone())
        return result


@router.get("/investigation/accounts/{alert}/{account}")
def account_history(request: Request, alert: str, account: str, start: date | None = None, end: date | None = None,
                    channel: str = "", direction: str = "", q: str = ""):
    with connect(request.app.state.db) as db:
        employee = session(request, db, "l1", "l2")
        row = accessible(db, employee["actor"], alert)
        selected = authorised_account(db, row, account)
        if direction not in ("", "credit","debit") or len(q)>100 or len(channel)>20 or start and end and start>end:
            raise HTTPException(422, "Invalid transaction filter.")
        conditions, params = ["version=?","account=?","posted<=?"], [VERSION, account, selected["cutoff"]]
        for column, value, operator in (("posted",start and start.isoformat(),">="),
                                        ("substr(posted,1,10)", end and end.isoformat(),"<="),
                                        ("channel",channel,"="),("direction",direction,"=")):
            if value:
                conditions.append(f"{column}{operator}?")
                params.append(value)
        if q:
            conditions.append("instr(lower(id||' '||counterparty||' '||narration),lower(?))>0")
            params.append(q)
        where = " AND ".join(conditions)
        postings = [dict(item) for item in db.execute(
            "SELECT id,posted,direction,minor,channel,narration,counterparty,balance_minor,source FROM banking_transactions WHERE "
            +where+" ORDER BY posted DESC,id DESC LIMIT 250",params)]
        totals = db.execute("SELECT count(*) count,coalesce(sum(CASE WHEN direction='credit' THEN minor END),0) credits,"
                            "coalesce(sum(CASE WHEN direction='debit' THEN minor END),0) debits FROM banking_transactions WHERE "
                            +where,params).fetchone()
        recurring = [dict(item) for item in db.execute(
            "SELECT counterparty,count(*) count,sum(minor) volume FROM banking_transactions WHERE " + where +
            " GROUP BY counterparty HAVING count(*)>1 ORDER BY count DESC,counterparty LIMIT 10",params)]
        docs = [reference for reference, _ in search_documents(db,employee["actor"],row,"customer",account=account,limit=10)]
        return {"account": dict(selected), "postings": postings, "totals": dict(totals), "recurring": recurring,
                "documents": docs, "version": VERSION}


@router.get("/investigation/banking-version")
def banking_version(request: Request):
    with connect(request.app.state.db) as db:
        session(request, db, *ROLES)
        return {"version": VERSION}
