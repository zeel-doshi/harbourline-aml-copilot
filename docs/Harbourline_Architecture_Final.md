# Harbourline development architecture

The original 26 November 2026 fixed-action design is retained below. See the conversational workspace extension for the implemented 30 November companion workflow.

## 1. Original evidence-pack design
React + TypeScript, FastAPI/Python with Pydantic, SQLite for local demo, provider-neutral model adapter. One modular backend; no MCP, vector database, queue platform or separate agent services. Two bounded LLM stages, not autonomous tool-using agents. Production bank-approved India-resident hosting/relational store/IAM and private gateway; no actual approval assumed.

```mermaid
flowchart TD
  UI[Five shared role-scoped workspaces] --> AUTH[Server authentication and RBAC + case access]
  AUTH --> ORCH[Evidence workflow]
  ORCH --> AD[Read-only adapters: case / KYC / nightly data]
  AD --> E[Deterministic assembly and source snapshot]
  E --> MASK[Field allowlist and masking]
  MASK --> A[Evidence Analyst via gateway]
  A --> PRE[Schema / citation / numeric checks]
  PRE --> C[Evidence Critic if enabled via gateway]
  C --> V[Final validation]
  PRE -->|Critic disabled approved config| V
  E -->|Failure or no AI| PACK[Structured evidence pack]
  V -->|Pass| PACK
  V -->|Fail| PACK
  PACK --> UI
  AUTH --> GOV[Versioned configuration / evaluation / approval]
  ORCH --> DB[(Snapshots / audit / usage)]
  GOV --> DB
  UI -->|Human only, separate system| AML[Existing vendor disposition UI]
```
No model tool credentials, internet browsing, disposition endpoint or arbitrary prompt endpoint. Governance, security and telemetry cross all modules; diagram is logical, not deployment topology.

## 2. Modules and request flow
- `auth`: authenticated demo identities, hashed passwords, server role/record permissions; derive identity from session/token, never client role header. Production SSO/IAM mapping pending.
- `sources`: read-only interfaces for alert, KYC, transactions, links. Resolve customer/account from authorised alert, verify linkage and entitlement for each source; synthetic fixtures emulate nightly snapshots. No direct core access.
- `evidence`: compute numeric aggregates with decimal amounts, fixed time windows and timestamps; record gaps/conflicts; snapshot version. Return structured evidence before AI where feasible.
- `privacy`: deterministic allowlist, stable pseudonyms scoped to authorised pack, omit unnecessary identifiers; sanitise/minimise free-text, never use an LLM for masking. Keep source mapping server-side; do not send to either model. Validate outbound payload; fail closed on violation.
- `ai`: fixed system safety instructions plus versioned task template and structured untrusted evidence. Analyst schema: observations [{text,source_ids}], limitations [{text,source_ids}], missing/conflicting references; no recommendation/score. Critic receives same masked evidence and candidate, returns pass/flag + issues and source IDs; no tool access. One call each in normal path, no recursive correction. Validate Analyst before Critic and final output before publication. Failed/flagged Critic in enabled mode -> withhold summary, structured fallback. Approved Analyst-only mode for comparison; never silently bypass enabled Critic.
- `guardrails`: reject unknown fields/actions, prohibit arbitrary prompts, enforce max tokens, timeout and bounded retry, rate/budget controls, deduplication and cache keyed to alert/snapshot/scope/config; check entitlement each time. Schema and citation existence, exact canonical numeric/date checks, prohibited-content checks and semantic Critic; none proves semantic correctness. Escape UI content; source text untrusted. No customer communications.
- `governance`: immutable configuration versions (Analyst/Critic task templates, model IDs, bounded settings and Critic mode). Fixed safety policy not editable. Draft -> evaluation -> separate approver -> activation; approval tied to exact content hash/test result; editing creates new version. Owner activation/rollback only to eligible approved version; pin configuration per run, audit all transitions. Run approved test fixtures only, not arbitrary chat or raw customer data. Production Compliance/Model Risk classification and independent validation where applicable.
- `telemetry`: trace every attempt, including failures/retries; store tokens, provider-reported cost when available, otherwise estimated with versioned rates/currency; unknown if missing. Record duration, outcome, guardrail category and fallback. No fabricated usage; mock labelled. Owner sees metadata only. Restricted evidence store contains exact pack and output needed for audit.

## 3. Minimal API contract (illustrative paths, implement equivalent if needed)
| Method/path | Access and purpose |
|---|---|
| POST /auth/login; POST /auth/logout; GET /me | Authenticated session lifecycle; login rate-limited |
| GET /alerts; GET /alerts/{id}/evidence | L1 assigned, L2 assigned escalations, QA/Compliance specifically entitled read; structured pack/status |
| POST /alerts/{id}/summary | L1 assigned only; no arbitrary body (strict predefined action); dedupe, generate versioned summary |
| POST /alerts/{id}/demo-review | L1 assigned; human explicit close/escalate + rationale + viewed pack ID; local synthetic only |
| GET /alerts/{id}/history | Authorised L2 assigned handover / QA / Compliance / L1 own review replay |
| GET /handover | L2 assigned simulated escalations; read-only pack and rationale, no model call |
| POST /qa/{id}/finding | QA assigned sample; local demo finding only |
| GET /metrics | CCO bank-wide aggregates; partner own team aggregates; case/demo/projection labels |
| GET /oversight | Model Risk evaluation, InfoSec security, DPO privacy metadata; server selects role-specific projection |
| GET /ops/usage; GET /ops/events; GET /ops/configs | Owner/Approver metadata and governance |
| POST /ops/configs; POST /ops/configs/{id}/evaluate | Owner draft/evaluate; rate and budget controlled |
| POST /ops/configs/{id}/decision | Separate approver, exact evaluated version, approve/reject |
| POST /ops/configs/{id}/activate | Owner, approved version only (also rollback) |

All IDs validated, no model calls via GET, no bank write endpoint. Server-side status/permission checks even when UI hides actions. Consistent 401/403/404 without leaking inaccessible records, 429 for usage limits, explicit fallback status for AI errors. No raw model output rendered as HTML.

## 4. Minimal data model
Users/roles; teams; L1/L2 assignments and QA/Compliance entitlements; demo handovers and QA findings; alerts and synthetic source records; evidence snapshots (source IDs, versions, as-of, gaps, canonical facts); packs (snapshot/config IDs, displayed content, status); review events (actor, viewed pack, demo disposition, rationale); config versions and evaluation/approval records; execution attempts (trace, pack, component, version, usage, cost/status/latency); audit/guardrail events. Use foreign keys, transactions for activation/deduplication and immutable version history through application APIs. Restricted audit replay, metadata-only owner access. Record served pack and client view acknowledgement separately; cannot prove comprehension. Production protected audit store and reconciliation to actual vendor disposition required.

## 5. Client integration and deployment gates
| Estate | Path / constraint |
|---|---|
| AML on-prem / case module | Nightly batch, read-only API; verify fields, entitlements and reconciliation. Human writes in existing UI only. |
| Core banking | Approved nightly extracts through authorised route; no direct access; coverage unknown. |
| KYC/CRM | ESB existing approved interface or new onboarding ~6 weeks. |
| Lakehouse | Two years masked transactions; confirm history/linkage coverage; DPO approval for unmasked access. |
| Partner VDI | Internal browser, no internet/clipboard, change request for new software/access as applicable. |
| AI gateway | Private in-region endpoint with logging/cost attribution; tool registration ~3 weeks/tool; confirm models/rates/limits. |
| FINnet | No integration, manual STR upload. |
MCP absent in estate; no need for dynamic tool selection. Masking independent of protocol. Do not invent MCP approval time or assume other approvals disappear. No real-time feed. Prototype local synthetic only; production secure transport/storage, secret vault, India residency incl backups/logs, ≥5 years retention per case, network controls and bank IAM. Confirm approval dependencies and parallelism; no invented March commitment.

## 6. Economics, reliability and evaluation
One Analyst + one Critic per assisted alert when enabled: 92,000 normal calls/month at 100% coverage of 46,000 new alerts; 73,600 at 80%; exclude retries/backlog. Cost per call = (input tokens × input rate + output tokens × output rate)/1e6 for per-million rates; handle provider billing units/currency, unknowns and actual gateway reports. Total pack cost sums all attempts plus allocated non-model costs separately. Dashboard show model cost per pack and per component; denominator explicit, fallback and cache hits reported. No assumed real rates or cash savings. Critic must earn its place through matched A/B/C/D evaluation described in JTBD. Proposed timeout 30s per call, one transient retry max subject to overall deadline/budget; deterministic fallback. Optional secondary model only if approved, no extra provider required. Keep prototype reproducible, actual live vs mock clearly tagged. Test AC01–AC23, record failures, measure latency/usage. Production owners proposed: Compliance policy/quality, partner L1 adoption/operations, technical Agent Owner AI operations, QA sampling, Model Risk applicable independent validation; named owners and baseline to confirm.

## 7. Scope and RBAC contract
Five shared workspaces: (1) L1 Investigation (full working slice), (2) L2 Handover (reuse evidence read-only), (3) Quality & Audit (QA finding and replay), (4) AI Operations (usage/configuration), (5) Management & Governance (CCO and partner metrics; restricted Model Risk, InfoSec and DPO evidence views). Supporting views remain lightweight. No additional agent or separate dashboard application.

| Role | Allowed scope and actions |
|---|---|
| L1 Analyst | Assigned L1 alerts; generate pack; record own simulated human review. |
| L2 Investigator | Assigned escalated alerts only; read existing pack, source evidence and L1 rationale; no generation or disposition in assistant. |
| QA Reviewer | Assigned QA samples; replay exact served pack; record demo quality finding, no vendor write. |
| Agent Owner | Metadata, usage, guardrail counts; draft/evaluate configurations; activate or roll back eligible approved versions; no customer evidence. |
| CCO / Compliance | Bank-wide aggregate metrics; explicitly entitled case replay; approve/reject evaluated configuration as separate demo approver; no activation. |
| Partner Operations Lead | Own team aggregate workload, review time and adoption only; no customer-level data. |
| Model Risk | Model/configuration versions, synthetic evaluation evidence and validation status; read-only oversight in demo. |
| InfoSec | Restricted security events and tool/control evidence; no raw customer data or prompt editing. |
| DPO | Restricted privacy/masking control evidence and access-approval status; no raw customer data or prompt editing. |

Deny everything not explicitly allowed; enforce role AND record/team entitlement server-side. External RBI, FIU-IND and vendor have no login. Supporting roles reuse shared read-only components; no separate approval engines. Separate authenticated identities, no client-controlled role switching. Production authorities remain unconfirmed.

Use synthetic assigned escalations and QA samples; local human review may create demo handover with explicit synthetic assignment. Production vendor remains authoritative; read-only reconciliation and entitlement mapping required. QA findings do not automatically reopen vendor records. Aggregate metrics derived from authorised records, not hardcoded claimed results; no case-level drilldown for partner or oversight roles. CCO demo approval is not production Model Risk validation. Guardrail telemetry is redacted and scoped. No new service for any workspace.

## Conversational workspace extension

The existing evidence-pack route and its evaluation contract stay intact. The new workspace adds a
bounded, session-scoped orchestration route alongside it. L1, L2 and QA use case scopes. CCO and
Agent Owner use aggregate scopes. Existing replay and configuration permissions still apply.

```mermaid
flowchart TD
  UI[Employee workspace] --> AUTH[Session, CSRF, role and case entitlement]
  AUTH --> ROUTE[Bounded orchestration runtime]
  ROUTE --> PLAN[Validated model plan or local routing]
  PLAN --> TOOLS[Allowlisted read and preparation tools]
  TOOLS --> SQL[(Structured records and private conversation history)]
  TOOLS --> SEARCH[(Policy and case PDF page indexes)]
  TOOLS --> VERIFY[Canonical answer and reference checks]
  VERIFY --> CRITIC[Selective Evidence Critic]
  CRITIC --> VERIFY
  VERIFY --> UI
  UI --> CONFIRM[Explicit authenticated confirmation]
  CONFIRM --> HUMAN[Existing human review and QA service]
  ROUTE --> AUDIT[(Sanitised execution ledger)]
  AUTH --> PDF[Authorised PDF preview or download]
```

**Trust boundaries.** The browser, questions, documents and model output are untrusted. The backend
derives scope from the session, authorises all document and history access, validates tool inputs, and
rechecks access before serving results or committing actions. Only controlled query vocabulary and
explicitly projected, identity-free facts and passages may enter model requests. The PDF bytes, raw
chat text and investigation rationale stay local. A secondary model, if explicitly configured, uses
the same contract and budget. A separate confirmation binds the employee, session, action, rationale
and evidence version. Agent Owner telemetry contains operational metadata and no private chat or PDF text.

### Synthetic records and document access

The operational alert sources stay at v4. The supplementary banking corpus has its own v1 key.
It uses each alert's v4 financial profile and copies only valid linked primary-account transactions
within the source cutoff. Seeded customer-appropriate ordinary activity precedes the alert window.
Supplementary linked accounts belong to the same legal holder and are labelled separately from
the original linked-account extract. Missing items stay missing. Malformed, wrongly linked and
out-of-cutoff rows stay in the frozen alert evidence and are excluded from the supplementary
ledger and statement totals. Dormancy accounts retain their inactivity interval.

Private SQLite tables hold 30 customers, 50 accounts, 5,086 INR postings, 201 customer PDFs and 12
illustrative policy PDFs. Balances are stored and reconciled in integer paise. Generated documents
have version, issuance, verification status, owner, page count and SHA-256 in the manifest.
Each PDF page is rendered from canonical lines using searchable text. The same page lines
populate the local FTS5 index without an OCR dependency. The model sees separate generated
passages. Customer and policy collections use separate indexes. A materialised case/version
scope and a second entitlement check constrain retrieval. The PDF preview, page text and download
endpoints also check current document access.

### Registered tools

| Tool | Roles | Data and effect |
|---|---|---|
| `queue` | L1, L2, QA | Read assigned references and count. L2 sees entitled escalations. |
| `trigger`, `gaps` | L1, L2, QA | Read trigger values, source references and limitations from the exact scoped pack. |
| `transactions` | L1, L2 | Read and reconcile permitted primary or linked account postings with date, amount, direction and channel filters. Compare earlier cash activity and declared monthly equivalents. |
| `profile` | L1, L2 | Read declared annual and monthly measures and supplementary legal account relationships. |
| `documents` | L1, L2 | Read and summarise case PDF passages. Page citations resolve through the secured document endpoints. |
| `policies` | L1, L2, QA, CCO, Owner | Search the shared illustrated policy collection. |
| `history` | L1, L2, QA | Read authorised disposition and rationale with original evidence and citation checks. Private chats stay employee- and case-scoped. |
| `draft` | L1, L2, QA | Draft notes using canonical evidence. No workflow state change. |
| `prepare` | L1, QA | Prepare the employee's explicit request. A second step binds rationale, action, employee session, exact pack and expiry before the existing review/finding service executes. |
| `operations` | CCO | Read local aggregate backlog, throughput and QA. Show supplied case baselines and conditional capacity separately. |
| `usage` | Owner | Read aggregate conversational attempts, usage, estimated cost, failures and tool frequencies. Detailed ledgers are available in the same dashboard. |

The model planner can name tools from the role-scoped registry. No model-supplied SQL, paths,
credentials or action arguments cross the tool boundary. Date, channel, amount and direction
filters are validated from the employee's question locally. Simple lookups and explicit human
action requests can complete without inference. More complex requests can use model planning,
deterministic tool execution and model selection of canonical response references. When missing
document evidence warrants it, the executor checks the case gaps in a bounded additional step.
The system limits each turn to six invocations, up to three normal model requests and one optional
secondary request, 15 seconds per inference and a 30-second inference deadline. A selective
Critic is required for material document, history, draft and multi-tool responses. Canonical
reference and mandatory-coverage checks apply independently. Failure returns labelled local
evidence. The fallback model, when explicitly enabled, may replace one HTTP 5xx attempt under the
same limits, privacy contract and separate reservation. Quota, validation and Critic flags
do not trigger provider switching.

Question vocabulary, scoped prior concepts, and generated evidence passages form the outbound
contract. Raw question text, raw notes, document bytes and human-only identifiers stay local.
The intent vocabulary is lossy by design. Model answers select canonical evidence references,
which the application renders. Free-form model conclusions stay out of the final response.
Model and tool events carry unique request IDs, task and session references, mode, usage when
reported, reservations, estimates and failure categories. Role cards select originating tasks,
and the call ledger assigns each request to one agent.

Existing approval, activation and revocation remain authoritative for the fixed evidence feature.
Conversational tasks record a contract digest and honour the local active-configuration gate.
The new conversational model/provider settings are deployment settings in this prototype and have
not undergone a separate bank approval workflow or live validation. The isolated corpus and
mock results establish local behaviour only.

## 30 November 2026 · Product correction and related accounts

The implementation below supersedes the earlier conversational section where its behaviour differs.
The FastAPI, React, SQLite, original alert source v4 and fixed evidence-pack workflow continue to serve the same entry points.

### Evidence and authorisation

Supplementary corpus v2 is additive. Seeded accounts use recurring counterparties, customer-specific activity
and paired internal postings. Each internal transfer has equal debit and credit amounts, one shared timestamp
and a reference identifying both postings. Combined external activity excludes internal transfers.
Account grants are stored separately from relationship records and checked under the authenticated alert.
An unverified or conflicting relationship can point to an actual account in storage while the response
exposes only its relationship type, verification status, issue date and restricted status. Owner and QA
cannot reach the supplementary account endpoints. QA keeps the exact original reviewed pack and original
relationship evidence. L2 sees original L1 evidence and separately labelled supplementary evidence.

PDF generation stores an authenticated PDF object. `banking.extracted_pages` uses pinned pypdf to extract
actual page text. `masked_page` checks it against the structured generation source. Only typed, approved
document fields and financial rows enter the customer/policy FTS5 collections. Document chunks bind the ID,
version, section, page and PDF checksum. Each query first constrains the entitled scope and then ranks its
masked pages through BM25. The API reauthorises each selected PDF and preserves exact page citations.
Multiple document categories are evaluated independently. Category-specific gaps and limitations remain
visible even when other categories return evidence. Date-qualified statement searches can find postings
on later pages. Whole-document results disclose any page limits.

### Orchestration contract

```mermaid
flowchart TD
    Q[Authenticated question] --> R[Resolve scope and structured local input]
    R --> P[Call 1 typed model tool plan]
    P --> A[Validate and execute round 1]
    A --> B[Call 2 select references and propose optional additional tools]
    B --> C[Validate and execute at most one additional round]
    C --> D{Material response}
    D -->|Yes| E[Call 3 Critic of exact canonical selection]
    D -->|No| V[Serve validated evidence]
    E -->|Accepted| V
    E -->|Blocked or failed| F[Serve labelled deterministic evidence]
    R -->|Simple request| V
```

The typed plan uses `tools: [{name, arguments: {account_scope, category}}]`. The response selector uses
`references` and `next_tools`. Valid account scopes are `question`, `primary`, `related` and `all`.
The document category enum covers KYC, identity, address, declarations, employment, statements,
ownership, business, funds and relationships. Dates, amount bounds and case scope are resolved server-side.
Every stage receives only the bounded projection. Explicit human action requests use an anchored local
grammar and never enter a model tool plan. The backend enforces six tool invocations, two rounds, three
normal provider requests, one eligible separately reserved secondary attempt and a shared deadline.
A required Critic gate that cannot run yields verified deterministic evidence with a fallback label.

The registry adds `relationships`, `movements` and `counterparties` for L1/L2. Financial tools
calculate from authorised SQLite records. The external model receives role-appropriate concepts,
opaque evidence IDs, controlled tool labels and minimised results. It receives no customer PDF bytes,
restricted accounts, raw question text, human rationale or private investigation notes. Backend
validation and an outbound scan additionally reject unsafe values. Operational traces record the
tool round, opaque HMAC document reference, version/page, Critic issue IDs and task guardrail outcome.
Role and mode restrictions remain local to this synthetic prototype.

## 1 December 2026 · Live launch configuration

The local live Copilot uses Groq GPT-OSS 20B for orchestration, employee answers and selective
Critic checks. Gemini 3.1 Flash-Lite is the eligible cross-provider fallback. Separate stage overrides
are available through the existing environment configuration. Both provider transports keep the
same strict typed tool contract and server-side entitlement, privacy, validation and material
coverage checks. The provider schema now constrains conditional arguments by tool group.
Fallback never changes rights, repeats a policy refusal, retries malformed output or bypasses a
Critic gate. It can follow one eligible HTTP 5xx inside the original deadline and budget.
The Owner ledger records the provider, model, stage, exact HTTP status where available, sanitized
validation category, usage, Critic outcomes, and tool rounds with opaque PDF page references.

The notebook-free local evaluation uses a private new database, fixed scenarios and a cumulative
cap over initial and targeted regression attempts. The live demo has a separate database, a
USD 0.10 daily reservation, and a limit of 24 shared call slots per UTC day. Port 8002 remains
under the existing loopback/host/origin rules and uses a separate session cookie from the mock demo.

### Case conversation persistence and composition

Conversations are stored in the existing SQLite thread and task tables. The Copilot restores the
most recently active authorised thread on mount. History is keyed by stable employee, case and
conversation ID. Current role, team and case entitlement are rechecked on read. Logout revokes
authentication while investigation history remains available. A selected case loads only its own
private history. Archived citations retain the pack and document version, and access is rechecked
before opening them. Historical actions cannot be reconfirmed from the restored transcript.

Workspace v2 uses a constrained model composition with a lead style, focus evidence IDs and
eligible verification checks. Canonical formatting combines facts into a cited explanation and
keeps evidence details separate. Amounts and thresholds are computed server-side. Provider,
Critic and validation failures use the same evidence-grounded deterministic renderer. Generic
case explanations run a scoped trigger/gaps shortcut. Broad document inventory requests enumerate
authorised case PDFs separately from FTS5 keyword queries, and STR/SAR/FINnet preparation requests
return a clear scope-boundary response with cited evidence. Selected prior evidence can be recalled
locally without inference. Model inputs remain bounded to allowlisted prior concepts and tool
results. Owner telemetry excludes private text and records only sanitised status categories.

### Free-tier demonstration mode and Agent Owner observability

`HARBOURLINE_GROQ_FREE_TIER_DEMO=true` (opt-in, `false` by default) applies exclusively in
`local-synthetic` live Groq `openai/gpt-oss-20b` mode with no secondary paid provider and no active
`evaluation_cap`. Local daily call and monetary reservation caps are lifted only after Groq
`x-ratelimit-limit-requests: 1000` and `x-ratelimit-limit-tokens: 8000` headers are recorded in
`provider_tiers`; rate-limit headers confirm tier limits rather than definitive zero billing. Per-task
bounds (`3` normal calls, `4` max calls, `6` tools, `2` rounds, `30s` deadline), provider `429`
reset cooldowns, Critic gating, privacy/access checks, and human confirmation remain enforced.
`/api/investigation/telemetry` aggregates executive totals (`requests`, `succeeded`/`failed`,
`input`/`output`/`thinking`/`cached`/`known_total_tokens`, `avg_latency_ms`, `validation_failures`,
`fallback_tasks`, `estimated_micro`, `actual_billed_usd: null`) and per-agent breakdowns across
matching `assistant_calls` without double-counting reasoning tokens, cached subsets, or shared calls.

### Final Conversational Grounding, Semantic Validation, and Multi-Rule Comparison

- **Canonical semantic verification:** `trigger_context` emits a deterministic `Threshold comparison`
  fact alongside `Monitored activity`. `safe_projection` supplies item labels, IST-formatted
  timestamps (`readable_timestamps`), and ASCII `INR` amounts to prevent tokenizer digit corruption
  around `₹`. Before any response receives `verified` status, `validate_financial_semantics` checks
  threshold comparison direction (`exceeded` vs `below`), per-clause credit/debit direction, explicit
  `IST`/`UTC` timezone labels on clock times, IST calendar dates (`24 Nov 2026, 01:30 IST` vs UTC
  `23 Nov`), rejection of false completeness from `"no recorded gap"`, rejection of inferred
  counterparty identity or same-funds movement from timing, and multi-part guidance completeness.
- **Natural-language routing & historical comparison:** `investigation_tools.py` preserves privacy
  redaction while expanding `WORDS`, routing multi-part issue + next-step questions to combined
  `trigger`/`profile`/`relationships`/`gaps`/`policies`, routing broad document + missing-gap
  questions to `summarise_inventory` + `gaps`, and extending like-for-like historical channel and
  declared-income comparisons across all five vendor rules (`VND-01`..`VND-05`) via
  `channel_comparison` and `cash_comparison`.
- **Groq structured-output normalization:** `Groq.wire_payload` strips `minItems`/`maxItems` from
  strict JSON Schemas to avoid provider `json_validate_failed` grammar rejections while enforcing all
  array bounds, citation integrity, and safety rules in Python (`validate`). `history` explicitly
  discloses that private human rationales are held locally and withheld from model payloads.

## Release boundary

The current runtime synthesises grounded prose, checks thresholds, dates and directions, and preserves a separate selective Critic. Fixed financial calculations and document scopes stay in code. Secondary Groq credentials serve one explicit invalid-key rejection and share local limits and provider cooldown. The synthetic cloud target is a single loopback-only container on a dedicated Mumbai Compute Engine VM with Persistent Disk. [Deployment status](DEPLOYMENT.md)

## Hosted assessment verification

GitHub Actions publishes the tested private image in GHCR, then protected manual promotion uses Workload Identity Federation to copy the same digest to Artifact Registry and deploy over IAP. On the single Mumbai VM, Caddy terminates HTTPS and sends requests to loopback. The public synthetic hostname is explicitly enabled on the VM. Caddy serves the login page directly over HTTPS. Employee APIs require a session and enforce the existing role and record scopes. The backend blocks governance writes on the public route and keeps administrative ingress on IAP. The non-root container reads its two Groq credentials from runtime Secret Manager configuration, and the retained disk contains SQLite, FTS5, PDF evidence, conversations and audit state. [Deployment and limits](DEPLOYMENT.md)
