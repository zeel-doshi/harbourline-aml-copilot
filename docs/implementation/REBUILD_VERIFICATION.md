# Corrected Harbourline rebuild verification

Verified on 28 November 2026 on macOS arm64 with Python 3.14.7, Node 24.21.0, npm 11.19.0 and Playwright Chromium.

| Check | Result |
|---|---|
| Backend | `.local/verification-venv/bin/python -m pytest backend/tests -q`. **53 passed**, including mocked credential and budget tests. The runtime's HTTPX-based Starlette TestClient emitted one deprecation warning. |
| Frontend | `npm --prefix frontend test`. Five tests passed with no failures. |
| Production build | `npm --prefix frontend run build`. TypeScript and Vite production build passed. |
| Locked frontend install | `npm --prefix frontend ci` installed 51 packages from the final lock and the install reported zero vulnerabilities. |
| Python dependency check | Fresh environment from a durable workspace Python 3.14.7 installation and pinned requirements. `uv pip check` verified the installed dependency set. |
| Seed and integrity | The seed was run twice on an empty disposable ledger. SQLite integrity was OK and foreign key violations were zero. The fresh counts were 30 alerts, 30 customers, 30 primary accounts, 166 transaction rows, 30 KYC rows, five linked accounts, two teams, 11 identities, nine roles and 37 entitlements. Fresh history rows were zero. |
| Browser | Chromium smoke on a disposable mock database passed at 1440×720 and 390×844. It checked role groups, logout revocation, authorization, trigger/profile data, independent scrolling, narrow tabs, successful mock generation, human decisions, both L2 teams, QA, Owner/Compliance workflow and revoked-configuration fallback. Credential-free screenshots are kept locally. |
| Provider and timing | Approved live run completed on 28 November 2026 before the failover change. 27 primary-only calls, US$0.114048 reserved, 9/12 Analyst and 4/12 gated acceptance. Human timing remains pending. |

## AC01–AC23

Status uses the original [JTBD criteria](../Harbourline_JTBD_Final.md). Verification here is scoped to the local prototype and the fixtures exercised.

| Criterion | Status | Evidence and remaining limitation |
|---|---|---|
| AC01 | IMPLEMENTED AND VERIFIED | Valid session only, assigned queues, no auto-login, expired and revoked denial. |
| AC02 | IMPLEMENTED AND VERIFIED | All identities exercised on direct API routes. North and South L1 and L2 each denied the other team's case. |
| AC03 | IMPLEMENTED AND VERIFIED | Decimal and exact cutoff tests including ALT-010. Versioned sources and coherent fixture thresholds. |
| AC04 | IMPLEMENTED AND VERIFIED | Missing, malformed, stale, conflicting and mislinked records are flagged. Unknown totals remain unknown. |
| AC05 | IMPLEMENTED AND VERIFIED | Vetted-only editable choices, strict outbound schema and exact dispatch. Marker tests covered contact, PAN-like, full-account, nested values and notes. Production privacy validation remains pending. |
| AC06 | IMPLEMENTED AND VERIFIED | Alert-bound request rejects arbitrary action fields. View/replay sends no inference. |
| AC07 | IMPLEMENTED AND VERIFIED | Canonical references, facts and citations. Previously inspected 12-case oracle used for live and post-correction regression. Live grounded selections were 33/33 Analyst and 16/16 gated. ALT-704 remained incomplete. |
| AC08 | IMPLEMENTED AND VERIFIED | Mock/stub gates exact validated candidate. Valid flags need referenced issues. Malformed or empty flags withhold. |
| AC09 | IMPLEMENTED AND VERIFIED | Matched bounded live run and six controls recorded. Three valid targeted defect flags and one false flag on two clean controls. Independent human AML validation is pending. |
| AC10 | IMPLEMENTED AND VERIFIED | Extra keys, duplicate keys, unsupported references and incomplete material facts fail closed. |
| AC11 | IMPLEMENTED AND VERIFIED | Arbitrary template text and injected source notes blocked. Browser confirms the fixture note does not render. No executable tools. Live model extraction study remains pending. |
| AC12 | IMPLEMENTED AND VERIFIED | Local simulated close/escalate requires rationale, acknowledgment and JSON boolean true. There is no vendor write path. |
| AC13 | IMPLEMENTED AND VERIFIED | Exact historical packs replay after source change. Safe timeline and scoped served variants. Storage assumes trusted filesystem administration. |
| AC14 | IMPLEMENTED AND VERIFIED | Owner-only provenance, component and run latency, usage, diagnostics, attribution and unknowns. Legacy records retain unknown provenance. |
| AC15 | IMPLEMENTED AND VERIFIED | Price basis, per-alert and pack rollups, cache/fallback counters and redacted statuses, including available usage on provider error. |
| AC16 | IMPLEMENTED AND VERIFIED | Vetted drafts, contract/dataset/result binding, separate approver and immutable tables. |
| AC17 | IMPLEMENTED AND VERIFIED | Eligible activation/rollback and pinning. Stale or revoked contract rejected. Mandatory Critic and fixed allowlisted model apply to normal runtime. |
| AC18 | PARTIALLY IMPLEMENTED | Rate, size, timeout and cost guardrails exercised. Duplicate returns an in-flight indication. Byte-based estimates, same-deadline credential failover and budget checks were tested with mocks. The evaluation uses no retries or failover. |
| AC19 | IMPLEMENTED AND VERIFIED | Authorization and snapshot rechecks, contract/mode key, source/configuration invalidation and fallback logging. |
| AC20 | IMPLEMENTED AND VERIFIED | Explicit North and South L2 scopes with saved rationale, sources and exact packs. |
| AC21 | IMPLEMENTED AND VERIFIED | QA findings linked to exact review. No automatic reopening. Sampled-closure denominator verified. |
| AC22 | IMPLEMENTED AND VERIFIED | Bank and team scopes enforced. Observed acknowledgement-to-disposition interval, business target and hypothetical capacity are labelled separately. |
| AC23 | IMPLEMENTED AND VERIFIED | Redacted role-specific evidence and direct API denials. Production verification and independent model quality remain pending. |

The [evaluation report](../../evaluation/EVALUATION_REPORT.md) records pricing and latency denominators, raw artifact locations and limitations. The optional secondary credential was verified offline only.

## Additive conversational workspace verification

Fresh SQLite seeding reproduced the banking/document inventory. A migration rehearsal on a local
backup preserved exact rows in snapshots, packs, reviews, findings, calls, configurations,
decisions, evaluations and activations. SQLite integrity and foreign-key checks passed. The
workspace tests are covered separately from the historical evaluation. [Evaluation report](../../evaluation/EVALUATION_REPORT.md)

The final verification recorded 66 passing backend tests, five frontend tests, a production
build and Chromium checks at 1440×720 and 390×844. macOS PDFKit extracted searchable text and
verified page markers across all 213 files and 359 pages. Representative KYC, statement and SOP
pages were also rendered and inspected. The 12-case legacy mock evaluation passed with no
external inference. Live conversational provider quality and human handling time remain open.

## Audit correction and redesigned workspace

The post-audit verification covers 70 backend tests, five frontend tests, production build and
desktop/mobile Chromium workflows. A migration rehearsal on a copy preserved original review,
configuration and evaluation rows, as well as all corpus-v1 PDFs and page metadata. The new v2
ledger and actual PDF extracts reconcile. The two-round execution and provider fallback are
verified with controlled local providers. The original evaluation is retained separately.
[Evaluation report](../../evaluation/EVALUATION_REPORT.md)

## Public synthetic assessment

The public release passed 104 backend tests, five frontend tests, the frontend build and offline oracle checks. The corrected image was deployed to the existing Mumbai VM. A hosted runner verified HTTPS and session denial before sign-in. Chromium verified the nine Quick Demo categories, 11 fixture identities, normal login, sign-out, case and PDF isolation and public governance write denial. The retained database preserved 30 alerts, 222 PDFs and six earlier cloud turns. The rollout made no provider calls. [Cloud verification](../DEPLOYMENT.md)
