# Rebuild the Harbourline AML capstone

Build a runnable local prototype for reviewing synthetic anti-money-laundering (AML) alerts. An analyst opens an assigned alert, checks evidence and citations, optionally generates a Gemini summary, and makes their own simulated decision. Other roles handle handover, quality review, operations, and oversight. Build the app in the current workspace and verify the main workflows.

## References and priority

If I provide the Harbourline rebuild reference ZIP, start with `START_HERE.md`. Use `Harbourline_Capstone_v08.html` for the presentation context, the JTBD for functional requirements, the architecture document for implementation constraints, and the four Stitch screens for visual guidance. The Stitch HTML is a design reference. Adapt it into a working app. If an older reference conflicts with this brief, use this brief. In particular, the runtime now has one-click role login and live Gemini in one mode.

This brief is enough to start if the reference ZIP is unavailable. Use a compact dark operations console with a persistent sidebar, dense tables, legible status badges, and a split evidence workspace. Put source evidence and human review on the left and the AI assistant on the right. Reuse the shell and components across roles.

## Stack and local setup

- Python 3.14, FastAPI, SQLite, React, TypeScript, and Vite. Serve the built frontend and API from one local origin.
- Provide pinned Python requirements, a lockfile for npm, a repeatable seed command, a configuration template, and PowerShell setup, test, build, and startup instructions.
- Bind to loopback. Use port 8000 by default and support 8001 as an alternative. Disable proxy-header handling for the local demo. Keep the Gemini key, generated signing secret, and database in ignored local files. Use `GEMINI_API_KEY` from local configuration.
- Seed 30 fictional alerts across two teams. Include 20 assigned to the main L1 demo identity and 10 in the other team to exercise access denials. Use clearly synthetic identity and account references. Make the seed idempotent and preserve existing review history.

## Sign-in and permissions

The sign-in page is a grouped **Quick Demo Login** role picker. A fresh session shows the picker. Clicking a role signs in as its fixed synthetic identity. A valid session can restore its own dashboard. **Sign out** revokes the current session and returns to the picker. The app has no password form, automatic selection of L1, or user-facing mock runtime.

Use a dedicated demo endpoint with a fixed list of active identities and local peer and host checks. Reject forwarded client headers, arbitrary identities, and client-supplied roles or teams. Issue opaque server-side sessions with HttpOnly, SameSite cookies. Enforce CSRF for authenticated mutations and enforce role, record, and team checks in the API. Reject revoked sessions and verify authorisation again after inference.

| Role | Workspace and permissions |
|---|---|
| L1 Analyst | Assigned alerts, evidence packs, review history, and AI usage guidance. Generate evidence summaries and record a confirmed simulated review. |
| L2 Investigator | Assigned escalated alerts. Read the exact L1 pack, citations, audit history, and handover rationale. |
| QA Reviewer | Entitled reviewed cases. Replay the exact pack and record a human QA finding. A simulated reopening finding leaves the alert and source system unchanged. |
| Agent Owner | Metadata, execution costs, and guardrail events. Draft and evaluate configurations. Activate or roll back eligible approved versions. |
| CCO / Compliance | Bank-wide aggregates, explicitly entitled replay, and separate configuration approval or rejection. |
| Partner Operations Lead | Own-team aggregate workload and adoption. |
| Model Risk | Read-only model versions, synthetic evaluation evidence, and approval status. |
| InfoSec | Read-only redacted security events and control evidence. |
| DPO | Read-only privacy and minimisation control evidence. |

The Owner and oversight views expose only their authorised metadata. Any case-level replay requires an explicit server-side entitlement. Reuse five shared workspaces for the nine roles.

## L1 evidence and human review

1. Show a queue with alert ID, synthetic customer reference, vendor rule, age, status, evidence gaps, and pack status. Opening an alert builds deterministic evidence without model calls.
2. Show the human-facing identity, customer type, masked account reference, and vendor trigger. Show KYC, in-window credits and debits, net inflow, transaction count and channels, and linked accounts. Calculate money with decimals and a fixed inclusive-start, exclusive-end window.
3. Show source IDs, version, as-of time, and clickable citations. Provide representative fixtures for missing or stale KYC and transactions, conflicting sources, linked accounts, out-of-window transactions, invalid values and linkage, and untrusted notes. Preserve both sides of a structured conflict with their source references. Mark unknown values as unknown and avoid guessing missing totals.
4. Acknowledging a viewed pack permits an authorised L1 reviewer to record a simulated close or escalation with explicit human confirmation and rationale. Escalation exposes the saved handover to the assigned L2. Save the snapshot, pack, review, and audit history so L2 and QA can replay the exact historical evidence even after source updates.

## Live Gemini and fallback

Use **Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite`) with the key stored server-side. The only generation action is **Generate evidence summary** for the alert already open. Login, navigation, opening an alert, reading citations, and replay make no model calls.

- Send the **Evidence Analyst** a projected, alert-bound payload with pseudonyms, typed canonical facts, and minimal source metadata. Omit customer names, raw account and customer identifiers, raw notes, review rationale, and nested identity data. Apply the same minimisation to the **Evidence Critic** request and fail closed if identity leaks into canonical context.
- The Analyst returns structured observations and limitations referencing canonical fact IDs and source IDs. Validate schema, exact factual support, citations, numbers, and required gaps before calling the Critic. Pass that same validated candidate to the Critic, which checks for omissions and unsupported or misleading claims. Neither component can retrieve records, use tools, accept free-text chat, assign risk scores, recommend disposition, or mutate any state.
- Permit at most one Analyst call and one Critic call per new generation, with no automatic retries. Apply request limits, call and token ceilings, cost reservations, and component timeouts. On timeout, validation failure, Critic rejection, or exceeded budget, withhold the model output and keep the deterministic evidence and human review available.
- Reuse a pack only when user, role, team, alert, evidence snapshot, model/configuration, prompt, and policy match. Save immutable snapshots and pack variants. Retain per-component status, latency, known token usage including reported thinking tokens, estimated cost, and audit metadata. Record missing usage as unknown.

## Governance and reporting

Provide an AI Operations view with filters for model calls, statuses, latency, token usage, cost attribution, and fallback events. Keep reported charges, estimates, and unknown costs distinct. Give Compliance bank-wide aggregates and Partner Operations own-team aggregates. Label wall-clock review intervals accurately and distinguish measured results from the 10-minute business target.

Persist immutable configuration drafts and recorded test results. Bind a separate Compliance decision to the exact version and evaluation, then allow Owner activation or rollback of eligible versions. Keep the fixed safety policy outside editable templates. Pin configuration per generation and retain history. Tests and configuration checks may use local test doubles. The application runtime uses live Gemini.

## Build order and acceptance

1. Create the application shell, seed data, role picker, session flow, and API authorisation. Verify fresh sign-in, all nine roles, sign-out revocation, and cross-team denial.
2. Implement the assigned queue, deterministic evidence, citations, human disposition, and immutable replay. Verify decimal and time window boundaries, gaps and conflicts, and L2 and QA handover.
3. Integrate live Gemini and test the gateway with stubs, covering both outbound payloads, schema rejection, timeout, budget, cache invalidation, and fallback. Keep paid calls separate from routine tests. Ask before a paid evaluation and report the call and cost limits.
4. Add metadata reporting, prompt governance, and oversight views. Verify separate approval and activation, version pinning, and metadata-only role scopes.
5. Run the actual backend and frontend tests plus the production build. Start the local server and check the running app. Report exact executed checks and limitations. Keep human timings and manual browser acceptance pending unless actually measured. Preserve the historical evaluation in the reference pack as context for the original app.

Use the JTBD acceptance criteria AC01–AC23 if available. Deliver a working repository, fresh setup instructions, representative synthetic cases, and test results. Keep the scope to the capstone workflow and local synthetic data.
