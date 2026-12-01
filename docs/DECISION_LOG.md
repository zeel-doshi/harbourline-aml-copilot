# Harbourline decision log · corrected rebuild

| Decision | Reason and verification basis |
|---|---|
| Keep FastAPI, SQLite and React in one local application | The evidence and human decision slice passes HTTP and browser workflows without new services. |
| Require manual login unless a local synthetic demo is explicitly enabled | Backend checks peer, host, origin, forwarded headers and current eligibility. Browser tests confirm explicit identity selection and logout. |
| Use vetted task templates and complete outbound schema validation | Arbitrary editable text formerly escaped the evidence projector. Both stages now validate the complete constructed request. |
| Preserve exact historical snapshots while enriching known seed records | Version 3 adds trigger metadata and coherent evidence. Application-level replay and SQLite triggers preserve history. |
| Use canonical reference selection and a required Critic | Materiality, value rendering and citations remain deterministic. Critic is a quality check. |
| Bind approvals to versioned execution and regression digests | The Owner cannot approve and Compliance cannot activate. Revocation or a superseding rejection stops eligibility. The local baseline is labelled. |
| Separate off, mock and explicitly enabled live modes | No default runtime spending. Provenance and cache keys distinguish modes. Hold out 12 cases and run the offline evaluator first. |
| Keep QA findings distinct from disposition | Sampled-closure misses use an explicit numerator and denominator. Findings do not change the L1 decision. |
| Keep the business case conditional | Timing, savings, sustained quality and backlog reduction require a measured pilot. |

The previous application's evaluation and ledger remain [historical records](../evaluation/HISTORICAL_EVALUATION_REPORT.md).

## 30 November 2026 · Conversational workspace

- **D14** Keep the existing alert evidence and reviewed snapshot route. Add an independently
  versioned banking corpus so richer statements and customer files do not change historical evidence.
- **D15** Use a shared runtime with validated tool plans and canonical response references. Use
  deterministic routing and calculation where sufficient, and keep the Critic selective.
- **D16** Require explicit action preparation and session-bound human confirmation. Reuse the
  original review and QA persistence paths for simulated workflow changes.
- **D17** Keep raw documents and conversations local. Use private FTS5 collections, model-safe
  passages and sanitised telemetry. Permit a secondary transport only for eligible service errors.
- **D18** Keep the existing live evaluation as historical evidence. Verify the workspace with mock
  inference, mocked provider HTTP and a browser rehearsal. Separate pilot and live approval remain open.

## 30 November 2026 · Audit correction and redesign

- **D19** Resolve relative UTC periods from the evidence cutoff and show the effective window. Reject
  unsupported periods and ambiguous or negated action language. Report document gaps independently
  for every requested category.
- **D20** Use page text extracted from actual generated PDF bytes and safe FTS5 passage projections.
  Keep original PDF bytes in authorised storage and link text findings to the exact version and page.
- **D21** Use a typed model-selected plan for complex tasks and one bounded continuation round.
  Keep the deterministic Critic coverage gate and required fallback behaviour.
- **D22** Add supplementary corpus v2 and a separate case-to-account grant. Matched transfer evidence
  supports chronological observed movements. It does not establish shared ownership or trace specific funds.
- **D23** Use a dedicated evidence workbench, persistent Copilot and explicit review controls. Separate
  local operating metrics, historical evidence-pack metrics and hypothetical business value.

## 1 December 2026 · Live agentic launch

- **D24** Start with the documented Groq strict-output model, record the initial failures and retain
  the same typed tool validators. Narrow the response schema to express tool-specific argument rules.
- **D25** Use Gemini 3.1 Flash-Lite as the live demo default after the targeted cross-provider
  regression. Retain Groq GPT-OSS 20B for one eligible service-error fallback.
- **D26** Preserve the original evaluation artifacts and require aggregate operations and usage
  evidence to pass material coverage validation. Keep the live demo on a separate database and
  budget and retain the mock environment.

- **D27** The live browser smoke turn encountered two Gemini 503 responses. Use Groq GPT-OSS 20B
  as the demo default and keep Gemini 3.1 Flash-Lite as the eligible fallback. The recorded
  Gemini-first smoke and both evaluation runs remain intact.
- **D28** Detect missing explicitly requested evidence groups before certifying the published
  response. The Groq-first browser smoke exposed an unanswered policy request despite valid
  returned sources. Keep the original smoke and verify the coverage guard locally.

## 1 December 2026 · Broad document discovery and related-account completion

- **D29** Separate broad case-document inventory discovery from FTS5 keyword search so conversational
  filler words never enter `MATCH` queries, missing KYC never suppresses other authorised PDFs, and
  targeted KYC requests emit state-specific (`missing`, `conflicting`, `stale`) verification steps.
- **D30** Retain full authorised relationship metadata (type, description, source, date, verification
  status, entitlement, original vs supplementary scope, supporting declarations/statements, and
  permitted transaction summaries) while keeping restricted account IDs and `SYN-` references out of
  model payloads and routing single-round inventory/relationship queries via the compact Groq schema
  with deterministic fallback on HTTP 400 `json_validate_failed`.
- **D31** Add explicit `HARBOURLINE_GROQ_FREE_TIER_DEMO=true` support for `local-synthetic` live
  Groq `openai/gpt-oss-20b` demonstrations without changing safe defaults or evaluation caps.
  Daily demo request and monetary reservation caps are disabled only after Groq rate-limit headers
  (`x-ratelimit-limit-requests: 1000`, `x-ratelimit-limit-tokens: 8000`) confirm free tier in
  `provider_tiers`; per-task call/tool/round/deadline limits, rate-limit cooldowns, Critic gates,
  and commercial-equivalent cost accounting remain active. Out-of-scope STR/SAR/FINnet requests
  return a clear local scope boundary alongside cited case evidence instead of an empty fallback.
- **D32** Provide server-aggregated executive KPI totals, `by_agent` breakdowns, and consistent
  calendar-date filtering in `/api/investigation/telemetry` and `AgentTelemetry` without
  double-counting `thinking_tokens` or `cached_tokens` (subset of `input_tokens`). Explicitly
  label declared free-tier status and `1000 RPD / 8000 TPM` rate-limit headers as non-billing
  signals while keeping actual billed expenditure separately marked as unreported by the provider.

## 1 December 2026 · Final Conversational AI Refactoring

- **D33** Preserve `main` at the prior verified release (`fe5c27d`) and perform all final
  refactoring on `refactor/conversational-ai` (starting with checkpoint `ee3082d` of the
  interrupted working tree). Keep existing operational databases, evidence packs, conversation
  history, and historical evaluation records untouched.
- **D34** Fix the root causes of ALT-001 financial regressions and conversational failures:
  `trigger_context` now emits an explicit deterministic `Threshold comparison` row, `safe_projection`
  includes item labels and converts ISO UTC timestamps to explicit IST (`readable_timestamps`)
  while retaining ASCII `INR` amounts to prevent `gpt-oss` `₹`-digit tokenization errors, and
  `validate_financial_semantics` enforces threshold comparison direction, per-clause credit/debit
  direction, explicit `IST`/`UTC` timezone labels, IST calendar date accuracy, no false
  completeness from `"no recorded gap"`, no inferred counterparty identity or same-funds claims
  from timing, and multi-part guidance coverage. Any violation fails closed to deterministic
  fallback and can never receive `verified` status.
- **D35** Simplify routing and structured outputs for natural-language understanding without
  introducing LangChain, LangGraph, MCP, or new services: expand the allowlisted `WORDS` concept
  vocabulary, prevent `case_overview` from hijacking multi-part guidance or historical comparison
  questions, add `channel_comparison` in `ledger` for like-for-like historical comparisons across
  all five trigger rules (`VND-01`..`VND-05`), route broad document + missing-gap questions to
  `summarise_inventory` + `gaps`, strip `minItems`/`maxItems` in `Groq.wire_payload` while
  retaining Python bounds enforcement, and disclose locally-withheld human rationales cleanly in
  `history` so Critic does not falsely flag QA/L2 replays.
- **D36** Retain Groq `openai/gpt-oss-20b` as the baseline after a controlled 5-case comparison
  against `openai/gpt-oss-120b` (`3/5` vs `2/5` verified, `966 ms` vs `1816 ms` mean latency,
  `$0.001228` vs `$0.002475` estimated commercial-equivalent cost, identical `1000 RPD / 8000 TPM`
  free-tier headers). Keep `valid_grounded_prose` strict rather than weakening validators; when the
  20B model omits inline `[E##]` citations or miscalculates derived counts, fail safely to
  case-specific deterministic fallback.
- **D37** Package the application with a multi-stage `Dockerfile` (Node 22 frontend build + Python
  3.14 slim non-root runtime with persistent `/app/.local` storage), `.dockerignore`,
  `docker-compose.yml`, and `.github/workflows/ci.yml` running backend tests, frontend tests/build,
  `pip-audit`/`npm audit`, container build, Trivy scan, and private GHCR publication on `main`
  (with no GCP deployment).

## 1 December 2026 · Release controls

Keep daily reservations even when provider headers resemble the free tier. Permit one secondary Groq credential attempt after explicit invalid-key rejection. Stop on rate-limit and structured-output failures. Publish the exact scanned Linux/amd64 image. Make cloud promotion a separate main-only manual workflow, subject to scoped target approval and billing visibility.

## 1 December 2026 · Initial authenticated assessment publication

Reuse the deployed Mumbai VM and retained disk. Add TLS and a shared, backend-verified assessment boundary before serving Quick Demo Login. Retain normal IAP login, separate employee sessions, team entitlements and the live call and cost caps. Keep historical model fallbacks and the incorrect ALT-001 rule attribution in the evaluation evidence. Cloud deployment does not alter the bank's future approval gates.

## 1 December 2026 · Public synthetic assessment

The assessment owner authorised public Quick Demo Login for the synthetic fixture on the existing HTTPS hostname. Keep it explicitly opt-in and keep employee sessions, team entitlements, the retained data disk and global Groq caps. Block governance writes on the public route and retain IAP for administration. Close public ingress after the assessment. [Deployment and opt-out](DEPLOYMENT.md)
