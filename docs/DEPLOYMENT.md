# Harbourline cloud assessment

## Access for 2–3 December 2026

Open [Harbourline HTTPS](https://harbourline.34-180-62-207.sslip.io/login). Choose one of 11 Quick Demo identities across nine role categories, or use normal application login. Sign out before selecting another identity. This opt-in demonstration shares synthetic employee identities across visitors. Assessment sessions use Secure, HttpOnly, SameSite cookies. Existing team and record entitlements still apply. Public governance writes are denied by the backend.

The public assessment hostname uses Caddy and a public ACME certificate on the existing VM. Port 80 redirects to HTTPS. The application itself binds to loopback. SSH is restricted to the IAP source range by the Harbourline VM tag and a higher-priority deny for public SSH. This VM uses an ephemeral external address, so keep it running during the assessment. The hostname must be reconfigured and revalidated if the address changes. IAP remains available for administration and normal login. Quick Demo Login stays disabled on the direct IAP route.

## Verified release and infrastructure

| Field | Value |
| --- | --- |
| Project and zone | `slabspro-slabsuser20`, Mumbai `asia-south1-a` |
| VM | `harbourline-aml-copilot`, Debian 12, `n2d-standard-2`, 2 vCPU and 8 GiB RAM |
| Durable storage | 10 GiB standard boot disk and 10 GiB `pd-standard` data disk `harbourline-data`. The data disk is retained independently and is mounted at `/srv/harbourline`. |
| Container | Non-root Harbourline user, read-only root filesystem, host loopback, bind mount `/srv/harbourline/app:/app/.local` |
| Deployed source | `09089e0208b8b82cbf9566c3f17b71c7347d157a` |
| Scanned image digest | `sha256:9f694d81c660b440ef30a963fbfb4071bd5ca22860c47f16f6b9aee334f796a5` |
| Registries | Private `ghcr.io/zeel-doshi/harbourline-aml-copilot` and `asia-south1-docker.pkg.dev/slabspro-slabsuser20/harbourline-registry/harbourline-aml-copilot` share this digest. |
| Runtime and deployment | Dedicated `harbourline-runtime` and `harbourline-deployer` service accounts. Short-lived GitHub Workload Identity Federation restricts the numeric repository and main ref. |
| Runtime secrets | The runtime identity has per-secret access to the two Mumbai-replicated Groq secrets and Artifact Registry read access. The deployment identity has repository-scoped write access. The public demo hostname is explicitly enabled in a root-only VM configuration file. Environments without that setting stay closed to public Quick Demo Login. |
| AI policy | Groq `openai/gpt-oss-20b`, 60 daily reserved requests and USD 0.25 daily reservation ceiling. The application preserves provider cooldown, independent execution limits and deterministic fallback. |

[CI and scanned image publication](https://github.com/zeel-doshi/harbourline-aml-copilot/actions/runs/46666364094) · [Protected promotion and deployment](https://github.com/zeel-doshi/harbourline-aml-copilot/actions/runs/46667288148)

The release passed 104 backend and five frontend tests, frontend build, Gitleaks, dependency audits, non-root persistent-volume smoke and the configured Trivy gate for fixable HIGH and CRITICAL findings. Unfixed findings are excluded by that gate. The deployment reused the existing VM, Artifact Registry and data disk. Six prior conversation turns matched before and after the container replacement, and SQLite integrity and the 222-document count were unchanged. A GitHub-hosted runner verified the public HTTPS response and the signed-out API boundary. Fresh Chromium verified every Quick Demo identity and team, normal login, sign-out, restricted PDFs, public governance write denial and enabled Groq caps. This is a single-instance synthetic deployment. The bank's future private India-region inference architecture remains separate.

## Estimated cost

USD public on-demand estimate for 730 running hours, before tax, discounts and actual usage.

| Component | Estimate |
| --- | --- |
| Mumbai `n2d-standard-2` | USD 0.055766/hour, about USD 40.71/month |
| Active ephemeral IPv4 | USD 0.005/hour, about USD 3.65/month before shared free allowance |
| Two provisioned 10 GiB standard disks | Approximately USD 0.96/month combined |
| Baseline | Approximately USD 45.32/month if continuously running. About USD 2.92 for 48 hours of compute and IPv4, plus storage and usage charges. |
| Registry and Secret Manager | Image retention is around a US cent per 0.1 GiB-month beyond the account-wide registry allowance. Active secret versions cost up to USD 0.06 per version-location-month beyond allowance. Access operations can add cost. |
| Usage-dependent | Internet egress, log ingestion and retained snapshots depend on actual usage. Caddy, ACME and the dedicated firewall rule added no separate VM, certificate or load-balancer fee. |

Billing is enabled. The active identity could not read the lab budget or invoice. Compute and the current ephemeral IPv4 stop accruing when the VM stops. Persistent Disk, retained images, applicable active secret versions, snapshots and log retention can continue to incur charges. A smaller compatible machine may reduce cost after the assessment, subject to lab availability, boot compatibility and measured workload. No resize was performed.

[VM pricing](https://cloud.google.com/products/compute/pricing/general-purpose) · [Disk pricing](https://cloud.google.com/compute/disks-image-pricing) · [Networking](https://cloud.google.com/vpc/network-pricing) · [Artifact Registry](https://cloud.google.com/artifact-registry/pricing) · [Secret Manager](https://cloud.google.com/secret-manager/pricing) · [Logging](https://cloud.google.com/products/observability/pricing)

## Access and rollback

For exact IAP, health, start, stop, restart, rotation and rollback commands see the [operational runbook](OPERATIONAL_RUNBOOK.md). Keep the VM and disk available during the assessment. The release helper restores the prior container if startup or smoke validation fails. The previous verified image `sha256:0015e03cf26e966bd0be214661eb9afe6c51002ef1899ccb3fbac5ec6a2fab84` was built from `a21b3676f39755ef666d58c7365ee30228d4228e`. Disable public ingress before an IAP rollback. See the runbook for the opt-out procedure.

Normal employee login, wrong-password denial, team isolation and protected PDF access were verified through HTTPS. A separate inference-off SQLite copy on the same GCP VM verified South L2 handover, North QA replay and rejection of unconfirmed decisions. The assessment database retained its original zero reviews and findings. The preceding assessment image was checked for credential material in its 13 layers, metadata and sampled application and proxy logs. The public correction passed redacted source-history scanning and uses the existing runtime-only Secret Manager configuration.
