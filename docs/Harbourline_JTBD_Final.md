# Harbourline — JTBD and development requirements
Original 26 November 2026 fixed-action specification. The conversational acceptance criteria appended below apply to the new workspace.

## 1. Outcome and scope
Case 02: 46,000 incoming alerts/month, 38,000 aged >30 days, oldest 140 days; L1 review 22 min including 18 min gathering across seven screens. QA sampled missed-escalation finding 4%; ₹410 fully loaded cost per alert. Twelve of 140 rules generate 61% of alerts. Sponsor wants auto-closure by March; assistive-only policy prohibits autonomous disposition. Selected slice: L1 AML Evidence Pack Assistant. Prototype synthetic only; no bank access or approval assumed. Proposed target ≤10 min assisted review in comparable timed tests, no deterioration in review quality. March clearance, savings and production readiness are not established.

## 2. Jobs to be done
| ID | User | Job |
|---|---|---|
| J1 | L1 analyst | When assigned an alert, gather relevant evidence in one place so I spend less time navigating sources. |
| J2 | L1 analyst | When reviewing evidence, see grounded observations, missing/conflicting data and original sources so I can decide independently. |
| J3 | QA reviewer | When reviewing an authorised case, reconstruct what the analyst saw and their recorded demo decision so I can assess quality. |
| J4 | Agent Owner | When operating AI components, trace usage, costs and failures per action and safely change prompts so I can maintain reliability and accountability. |
| J5 | CCO / Compliance Approver | When a configuration change is proposed, inspect evaluation evidence and approve or reject the exact version so unsafe changes cannot go live. |
| J6 | L2 investigator | When an alert is escalated to me, reuse its L1 evidence and rationale so I can continue investigation without repeating collection. |
| J7 | Partner lead / CCO | When monitoring operations, view scoped metrics so I can assess backlog, quality and adoption. |
| J8 | Model Risk / InfoSec / DPO | When reviewing controls, see only relevant evaluation, security or privacy evidence so I can assess readiness. |

## 3. Functional requirements and acceptance criteria
All ACs are prototype requirements, not test results. Use server-enforced permissions; UI is not a security boundary.

| ID / job | Requirement | Acceptance criteria |
|---|---|---|
| FR01 / J1 | Authenticated assigned-alert list and search | AC01: unauthenticated requests denied; L1 sees only assigned alerts. AC02: changing alert/customer ID or calling direct endpoints cannot disclose another case; L2/QA/Compliance access only explicitly entitled records. |
| FR02 / J1 | Read-only retrieval and deterministic assembly of alert, KYC, transactions and linked accounts | AC03: correct source linkage, amounts, time windows and as-of timestamps on known fixtures. AC04: missing, stale or conflicting evidence flagged; never silently substitute or invent; structured partial evidence and manual route remain available. |
| FR03 / J2 | Alert-bound AI panel with masked context and predefined actions | AC05: backend resolves alert from entitlement and sends only allowlisted fields with stable pseudonyms; full names, account numbers, PAN, phone and other unnecessary identifiers absent from model requests; free-text source fields excluded unless explicitly sanitised/needed. AC06: no general chat, editable context or custom prompt; request schema rejects extra fields and unsupported actions before inference. Only Generate Summary triggers the workflow; view observations, gaps and sources reuses pack without calls. |
| FR04 / J2 | Evidence Analyst generates structured factual observations and limitations | AC07: source-linked output matches canonical facts; no risk scores, close/escalate advice, invented facts or unsupported conclusions displayed. Every factual claim has correct source support in test set; timestamps and missing evidence preserved. |
| FR05 / J2 | Bounded Evidence Critic reviews Analyst output against the same masked evidence | AC08: one Critic call per valid Analyst candidate when enabled; Critic returns pass/flag and reason/source IDs; it cannot amend permissions or make disposition. Flag, error, timeout or invalid result withholds AI summary in Critic-enabled mode; deterministic pack remains. AC09: compare single-model and Critic-enabled modes on held-out cases; log errors caught/missed, additional cost and latency. |
| FR06 / J2 | Deterministic validation and safe failure | AC10: strict schema, citation allowlist, supported canonical numeric/date facts and prohibited content checks; invalid results withheld, no endless repair loops. AC11: malicious instructions in records cannot trigger tools, arbitrary requests or unauthorised data access; test direct and indirect injection, prompt extraction, unsafe recommendations and escaped HTML. Semantic checks are imperfect; human verifies all displayed evidence. |
| FR07 / J2,J3 | Human review and audit replay | AC12: no bank write, customer contact, filing, scoring or prioritisation operation; human enters decision in existing vendor UI in production. Demo-only manual close/escalate and rationale may be recorded locally, visibly simulated. AC13: authorised reviewer can replay exact served pack/version, sources, displayed AI text, warnings, actor, timestamps and demo decision; distinguish generated, served and viewed events. |
| FR08 / J4 | Agent Owner operations dashboard | AC14: show real recorded execution counts, latency, status, token usage and actual-reported or estimated cost by component, alert/trace and pack; missing usage/cost shown unknown, mock clearly labelled. Metadata only by default, no raw customer evidence or prompts containing evidence in general logs. AC15: show guardrail events, fallback counts, current model/prompt versions and evaluation results; cost totals reconcile to recorded calls including failed attempts when known. |
| FR09 / J4,J5 | Controlled prompt/model configuration | AC16: owner creates immutable versioned draft (editable task template only; fixed safety instructions external), runs recorded regression evaluation; separate Compliance Approver approves exact version and evaluation, or rejects. Owner cannot self-approve or activate unapproved/failed version. AC17: activate approved version atomically, audit actor/reason/time; rollback only to eligible previously approved configuration; in-flight executions retain pinned version. Model choices allowlisted, Critic toggle and settings governed; no changes to security controls via prompt. Demo approval is not independent Model Risk validation. |
| FR10 / J4 | Usage and cost guardrails | AC18: rate limits, bounded input/output tokens, timeout, limited transient retries and configurable budget; concurrent duplicate generations coalesce or reuse authorised versioned pack; no LLM call for viewing existing pack. AC19: access rechecked on cache read; key covers alert, evidence snapshot, access scope, model/prompt/config version; no cross-alert leakage. Budget/outage falls back and is logged. |
| FR11 / J6 | Read-only L2 handover | AC20: assigned L2 user can view a locally simulated human-escalated alert, exact L1 pack/rationale and sources; other alerts denied; viewing makes zero model calls; no L2 investigation or filing engine. Production handover depends on approved read-only reconciliation. |
| FR12 / J3,J7,J8 | Shared quality, management and oversight views | AC21: assigned QA reviewer records a demo finding linked to the reviewed pack; no vendor write or automatic reopening. AC22: CCO sees bank-wide aggregates; partner lead sees own team only; show measured demo metrics separately from case baselines and hypothetical projections, unknown when absent. AC23: Model Risk sees synthetic evaluation evidence; InfoSec sees security metadata; DPO sees privacy-control evidence; none can edit prompts, retrieve unrestricted records or approve configurations in demo. Test denied direct API access for every role. |

## 4. NFRs and fixed boundaries
- NFR01 Security: deny by default; role and record-level checks on all relevant endpoints; password hashing and secure session/token validation; secrets server-side; no raw customer data in operational logs. Test negative access and privilege escalation.
- NFR02 Privacy: synthetic data only in demo, field allowlist and pseudonyms for both AI components; protect mapping and source data. Production data stays in India including logs/backups; unmasked access requires DPO approval. Masked is not necessarily anonymous.
- NFR03 Reliability: deterministic pack usable if either enabled AI step fails; no automatic disposition. Proposed demo timeout 30s per call, at most one retry for transient failure within budget; configurable validated limits. Measure end-to-end latency, do not claim SLA.
- NFR04 Audit: append-only application events and versioned snapshots; protect audit access; production retention ≥5 years per case with approved storage/retention controls. Demo SQLite is not tamper-proof enterprise storage.
- NFR05 Cost/scale: record each attempt, input/output tokens and rate/version/currency; show unknowns and mock/live distinctly. Model 46,000/month plus backlog/rework separately; load and concurrency targets require production validation.
- NFR06 UX: desktop VDI-friendly internal UI, keyboard navigation, clear statuses and timestamps, no external dependencies required by production browser, no clipboard/export dependency; no customer-contact function.
- NFR07 Maintainability: modular monolith, isolated adapters, typed schemas, reproducible seed/tests and setup; no MCP, vector DB, microservices or autonomous tool planning.

## 5. Roles (proposed demo entitlements)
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

## 6. Evaluation and definition of done
Start with 30 synthetic alerts, independently reviewed if feasible, expected source facts and human disposition labels; hold out cases from prompt tuning. Cover ordinary/suspicious, missing/stale/conflicting, linked accounts, injected text and failures. Compare A manual synthetic screens, B deterministic pack, C Analyst, D Analyst+Critic using matched or counterbalanced cases. Time retrieval through verification and simulated decision, include fallback. Report mean/median, sample sizes, missed escalations numerator/denominator (zero on designated critical synthetic cases), citation/claim accuracy, missing-data detection, security failures, latency, token/cost and Critic incremental benefit. Target ≤10 min is hypothesis; compare to measured manual synthetic baseline, not falsely to bank 22 min; bank 4% sampled QA not directly comparable. Zero tested unauthorised disclosures/AI dispositions, 100% tested required fields/citations and replay; failures documented, no production guarantee. Track adoption (eligible alerts using pack), backlog age, downstream L2 and QA rework in pilot. At 80% coverage and 10 min, illustrative 7,360 hours/month released, not cash savings.

Deliver working UI/backend, seed data, tests mapped to AC01–AC23, reproducible README, live model on synthetic data if available (otherwise clearly labelled mock), test results and failures. No real bank integrations or approval claimed. Architecture companion is authoritative for implementation; Stitch is visual guidance only.

## 7. Build priority and release boundary
Implement L1, deterministic evidence, two bounded AI stages, privacy, access control, audit and fallback first; then owner configuration/cost controls, QA/L2 reuse and lightweight oversight. Do not sacrifice tested core functionality for dashboard polish. Report unimplemented features honestly. No escalation recommendation, AI ranking, rule tuning, autonomous actions or real bank integration. Production approval, actual L2 throughput, QA sample design, cash savings and March clearance remain open.

## Conversational workspace acceptance

| Job | Local acceptance checks |
|---|---|
| L1 investigates an assigned alert | Answer trigger and follow-up questions from current case evidence. Reconcile filtered postings and compare with earlier activity and declared income. Show gaps and open cited PDF pages. |
| L1 records a disposition | Prepare an explicit employee request. Show exact pack and rationale, wait for authenticated confirmation and reject stale, duplicated or cross-session requests. |
| L2 continues an escalation | Retrieve the exact recorded L1 rationale and pack, and inspect separately labelled supplementary transactions and documents where available. Deny other cases and private conversations. |
| QA reviews a historical sample | Replay the exact disposition and snapshot. Resolve original citations and record a finding only after human confirmation. |
| CCO and Owner inspect operations | Query aggregate local metrics and stated case assumptions. Inspect task and request telemetry with sanitised tool traces and nulls for unknown usage/cost. |
| Every role stays inside its scope | Check role, team, case and PDF version on each relevant operation. Keep raw identities and private rationale out of outbound requests. Withhold invalid or flagged AI outputs. |

Historical AC01–AC23 results apply to the fixed evidence workflow. The workspace-focused tests
cover these new jobs separately.
