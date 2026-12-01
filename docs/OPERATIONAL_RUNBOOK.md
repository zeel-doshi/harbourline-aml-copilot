# Harbourline operational runbook

Start with the [README](../README.md). Keep the process bound to 127.0.0.1 and use synthetic data. Manual password entry is the default. Enable Quick Demo Login only with both `HARBOURLINE_ENV=local-synthetic` and `DEMO_MODE=true`. Restart after configuration changes. Sessions created with demo access are checked against the current eligibility. The migration rejects sessions whose authentication method predates provenance tracking.

Run normally with `HARBOURLINE_AI_MODE=off` or rehearse using `mock`. A seed or browser test never needs a key. Enable `live` explicitly to use Gemini, and use a key stored in `.env`. The two-stage flow has 15 seconds per component, a 30-second shared inference deadline, no retries, a 12 KiB payload ceiling and a 768-token configured output ceiling. Configuration controls the reservation budget and pricing. The reservation uses a conservative byte-to-token assumption. Actual billing can differ.

Owner watches component failure, expiry, material omission, Critic flags, fallback and unknown costs. Check the run's provider, mode, price version and trace before diagnosing a charge. A denied or duplicate request does not create extra model calls. Mock usage has no billed cost. Legacy entries have limited provenance. Stop the server to halt live generation and restart in mock or off mode. Keep raw prompts, source records and secrets out of operational logs.

Drafts use vetted task choices. The Owner evaluates, Compliance approves or rejects the exact recorded contract, and the Owner activates or rolls back. A newer rejection supersedes older approvals for that version. Compliance can explicitly revoke an evaluation approval. Existing historical packs remain replayable. The local bootstrap baseline is for demonstration. The fixed execution settings and mandatory Critic apply to the normal L1 path.

The file store uses private modes on macOS, and SQLite protects selected historical rows from application-side updates or deletes. Filesystem administrators remain trusted. Stop the server or use the SQLite backup API for a consistent backup. Keep backups and generated credentials or secrets outside publication. Establish independently protected retention, approved private gateway access, residency, reconciliation and named Compliance, Partner Ops, QA, Model Risk, InfoSec and DPO ownership before a bank pilot.

## Conversational workspace operations

Run the workspace in mock mode for rehearsal. Start the selected database with server startup or
use `.venv/bin/python -m backend.seed --db .local/workspace-demo.sqlite3` to populate the synthetic
records and PDFs. Back up SQLite through its backup API. Keep the database and its WAL/SHM,
conversation history and generated PDFs in private local storage. Running the seed repeatedly
preserves existing reviews, snapshots and document checksums. A change to generated evidence
requires a corpus version increment and review of old citations.

If a model fails, inspect the Owner ledger for safe status, mode, latency, provider and reservation.
Use the deterministic answer or original evidence pack when AI is withheld. A configured secondary
model may run once on an eligible 5xx within the same deadline and shared budget. Quota and rate
limits remain terminal. Human confirmations expire after five minutes and are session-specific.
Recreate a stale card after reviewing the current evidence. On suspected privacy or entitlement
issues, disable external AI and preserve the private ledger for authorised investigation.

## Revised corpus and workbench

Install the pinned pypdf dependency before starting the redesigned workspace. Startup generates and
extracts supplementary corpus v2 inside a single local seed transaction. When upgrading, take an
SQLite backup, apply seeding to the copy and verify the original reviewed packs and document
checksums. Existing corpus v1 pages remain available for authorised historical references. Use the
new version for new supplementary searches. Keep the database and generated evidence private.

Use the **Related Accounts** tab to distinguish original alert links, supplementary relationships,
restricted metadata and matched transfer pairs. Compare combined external totals separately from
internal account movement. Use the PDF drawer to verify page citations. Relative transaction
queries display their evidence cutoff and UTC date bounds. An unsupported period requires clarification.
Human workflow actions remain pending until explicit confirmation. Review draft notes before saving.

Owner traces distinguish mock stages from dispatched live requests. Use task-linked guardrails and
opaque document page references to diagnose local fallback. A required Critic check that exceeds the
remaining budget yields labelled deterministic evidence. A provider timeout never changes your
entitlements or extends the workflow deadline. Keep demo approval, model governance approvals and
authorisation for external model spending separate.

## Loopback live demonstration

Port 8002 serves the approved live demo from its own private database. Port 8001 remains the mock
rehearsal. Pure deterministic shortcuts consume no inference. The demo shares the daily cap across
fixed evidence packs and conversational inference. For the active demo the ceiling is USD 0.10
reserved and 24 call slots per UTC day. Check Owner telemetry for actual usage, provider failures,
validation failures, material omissions and unknown expenditure before assuming model availability.
Use fallback evidence for investigation when the primary path is unavailable. Do not rerun failed
evaluation tasks to obtain a passing result.

Stage configuration keys use `HARBOURLINE_ASSISTANT_ORCHESTRATOR_`,
`HARBOURLINE_ASSISTANT_EMPLOYEE_` and `HARBOURLINE_ASSISTANT_CRITIC_` prefixes.
Provider, model and pricing settings inherit the conversational default when no distinct model
is selected. Keep pricing inputs consistent with provider rates. The underlying fixed evidence
workflow keeps its original Gemini configuration and controls.

### Free-tier Groq demonstration mode

Set `HARBOURLINE_GROQ_FREE_TIER_DEMO=true` alongside `HARBOURLINE_ENV=local-synthetic`,
`HARBOURLINE_AI_MODE=live`, `HARBOURLINE_ASSISTANT_PROVIDER=groq`, and
`HARBOURLINE_ASSISTANT_MODEL=openai/gpt-oss-20b` to display observed quota status. Headers that
match the free-tier rates (`1000` RPD / `8000` TPM) leave daily application reservations in force.
Per-task bounds (`3` normal calls, `4` max calls, `6` tools, `2` rounds, `30s` deadline),
per-minute user throttles, HTTP `429` reset cooldowns, evaluation budget caps, and commercial
cost estimation remain enforced. Agent Owner displays the active budget policy, latest Groq
`x-ratelimit-*` counters, estimated commercial-equivalent cost, and unreported actual billing.
Executive KPI cards (`Total model requests`, `Succeeded / failed`, `Input / output tokens`,
`Known token total`, `Estimated commercial cost`, `Actual billed expenditure`, `Average latency`,
`Validation / fallbacks`) and per-agent breakdowns appear directly at the top of the dashboard with
calendar-date (`From` / `To`) filtering. Note that rate-limit headers confirm tier quotas and are
not definitive proof of zero provider billing.

## Release, backup and rollback

Local startup and Docker startup are documented in the README. Check `/api/health` and use
`docker compose logs harbourline` for container diagnostics. Keep mock and live data paths separate.
Use SQLite's online backup API or stop the service and copy its volume with the signing secret protected.
Verify `PRAGMA integrity_check` and restore into a new isolated path before replacing any active volume.
Rotate provider keys through the authorised secure runtime store and restart. Never print either key.
Only explicit invalid-key rejection permits one Groq credential failover, and provider cooldown and
reservations apply across both aliases. Preserve prior ledgers for review. [Deployment and rollback](DEPLOYMENT.md)
