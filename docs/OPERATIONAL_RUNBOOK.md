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

## Hosted assessment operations

[Public assessment login](https://harbourline.34-180-62-207.sslip.io/login) is the examiner entry point. Share the URL directly. Choose a synthetic identity in Quick Demo Login and use Sign out to try another. Direct IAP continues to offer normal employee login. Do not change the ephemeral address or stop the VM during the 2–3 December assessment.

Set the target once in the administrator's shell.

```bash
PROJECT=slabspro-slabsuser20
ZONE=asia-south1-a
VM=harbourline-aml-copilot
IMAGE=asia-south1-docker.pkg.dev/slabspro-slabsuser20/harbourline-registry/harbourline-aml-copilot@sha256:9f694d81c660b440ef30a963fbfb4071bd5ca22860c47f16f6b9aee334f796a5
REVISION=09089e0208b8b82cbf9566c3f17b71c7347d157a
```

Open the IAP tunnel in a separate terminal with the same target variables.

```bash
gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap \
  -- -N -o ExitOnForwardFailure=yes -L '[::1]:8001:127.0.0.1:8000'
```

Keep that process open, then use [the IAP login](http://[::1]:8001/login) or run these checks in another authenticated shell.

```bash
curl -fsS 'http://[::1]:8001/api/health'
gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap \
  --command='sudo docker ps --filter name=harbourline-aml-copilot; findmnt /srv/harbourline'
gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap \
  --command='sudo docker logs --tail=80 harbourline-aml-copilot'
gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap \
  --command='sudo docker restart harbourline-aml-copilot'
```

Verify health, the intended image digest and a protected PDF after any restart. Use the SQLite online backup API and an approved secure destination. Retain the mounted data disk and signing key. Exercise restore on a separate copy. These commands start or stop only the assessment VM. Run stop only after the organiser confirms the assessment is finished.

```bash
gcloud compute instances start "$VM" --project="$PROJECT" --zone="$ZONE"
gcloud compute instances stop "$VM" --project="$PROJECT" --zone="$ZONE"
```

After a VM start, confirm the external IPv4 and hostname still correspond. If the address changed, update the Caddy hostname and the root-owned `/etc/harbourline/public-demo.conf`, obtain a trusted certificate and recheck direct HTTPS login and the anonymous API 401 before sharing the link again. IAP is available while this is verified. Disks, stored images and applicable secret versions still accrue charges when the VM is stopped.

For Groq key rotation, use the appropriate existing secret name, a secure input channel and the existing release helper. Replace the relevant secret version, then redeploy the same verified digest to load it. Never put plaintext in the command line or enable shell tracing.

```bash
read -rs NEW_KEY
printf '%s' "$NEW_KEY" | gcloud secrets versions add harbourline-groq-primary --project="$PROJECT" --data-file=-
unset NEW_KEY

gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap \
  --command="sudo /usr/local/sbin/harbourline-release '$IMAGE' '$REVISION'"
```

For rollback, use the same command with the previously verified digest and matching Git revision recorded in [Deployment](DEPLOYMENT.md). Close public ingress before a rollback. Verify normal login over IAP before sharing any replacement URL.

### Disable public demo access after the assessment

Disable the dedicated web firewall rule for immediate closure while preserving IAP and the retained data disk. Then remove the hostname opt-in and restart using the same verified image. Renaming the file preserves the hostname for an explicitly approved future assessment.

```bash
gcloud compute firewall-rules update harbourline-allow-assessment-https --disabled --project="$PROJECT"
gcloud compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap \
  --command="sudo mv /etc/harbourline/public-demo.conf /etc/harbourline/public-demo.conf.disabled && sudo /usr/local/sbin/harbourline-release '$IMAGE' '$REVISION'"
curl -fsS 'http://[::1]:8001/api/auth/config'
```

Confirm `demo_enabled` is false over IAP and test from an external connection that the public URL is unreachable. Leave the firewall disabled if you later restart the VM for maintenance. Stop the VM separately when the organiser has finished the assessment.
