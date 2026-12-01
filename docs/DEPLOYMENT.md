# Harbourline synthetic deployment

## Release and target

The private repository publishes the exact Linux/amd64 image that passed unit tests, offline oracle, dependency audits, container health and persistence smoke tests, and Trivy. Use the image pinned by digest in the `harbourline-release` artifact of the successful main-branch CI run. The release pulls it back using the workflow token and checks its image ID and source revision. The Trivy policy gates fixable HIGH and CRITICAL issues and excludes unfixed findings. [CI history](https://github.com/zeel-doshi/harbourline-aml-copilot/actions/workflows/ci.yml)

Select a dedicated Compute Engine VM in Mumbai with a mounted Persistent Disk. A single application instance retains SQLite locking, FTS5, PDF BLOBs, private conversations and the versioned audit ledger across container restarts. Cloud Run's ephemeral filesystem would lose writable application state. PostgreSQL and object storage would require changes to SQLite-specific SQL, FTS and persistence validation. [Persistent Disk](https://docs.cloud.google.com/compute/docs/disks/persistent-disks) · [Compute pricing](https://cloud.google.com/products/compute/pricing)

The inspected shared lab project is `slabspro-slabsuser20`. Compute Engine and Cloud Billing APIs were disabled at inspection. The active identity has broad lab permissions and existing other-project identities are present. No Harbourline resources have been provisioned. Project confirmation, billing visibility and a resource ceiling are required before provisioning. Mumbai VM uptime, boot and data disks, snapshot retention, Artifact Registry and egress determine the eventual bill. Actual cloud cost is unavailable.

## Prepare the scoped target

Provision a dedicated `harbourline-aml-copilot` Linux VM, private `harbourline-registry` Docker repository and separate persistent disk. Assign a Harbourline runtime identity only Artifact Registry read access and access to individual Harbourline secrets if inference is authorised. Limit network access to approved IAP SSH and controlled egress. Keep the application bound to loopback. Mount the disk at `/srv/harbourline` and give the image's non-root UID write access to its `app` directory. Retain the disk on VM deletion and store versioned backups separately.

Install Docker, Google Cloud CLI, curl and jq on the VM. Install `deploy/gcp-vm-release.sh` as the root-owned `/usr/local/sbin/harbourline-release`. Grant the scoped deployer IAP/OS Login access on this VM and sudo access to that command only. Keep the assistant off and Quick Demo Login disabled until access is accepted. The built-in passwords are local synthetic fixtures. Any shared demonstration access requires authenticated IAP, a separate application login acceptance check and authorised handling of demo credential provisioning.

Configure `harbourline-gcp` with required reviewers and main-only deployment restrictions. Set `GCP_PROJECT`, `GCP_REGION`, `GCP_ZONE`, `GCP_WIF_PROVIDER` and `GCP_HARBOURLINE_DEPLOYER` as environment variables. Scope Workload Identity Federation to the numeric repository ID and approved main-branch environment. Grant that identity write access on the dedicated Artifact Registry repository. The deployment workflow accepts a successful main push CI run for the selected commit and proves the destination digest matches the scanned GHCR digest.

Runtime inference, if separately authorised, requires Secret Manager access scoped to the runtime identity on dedicated secret resources. Keep actual values outside the image, repository and GitHub workflow. Preserve the generated signing and masking key on the encrypted data disk or through approved secret backup. Keep provider rate limits, deadlines and application limits in force.

## Access, acceptance and rollback

With approved IAP and OS Login entitlements, forward local port 8000 to the VM's loopback and use the normal application login. Use a workstation with the chosen port free.

```sh
gcloud compute ssh harbourline-aml-copilot --project=APPROVED_PROJECT --zone=APPROVED_ZONE \
  --tunnel-through-iap -- -N -L 8000:127.0.0.1:8000
```

The helper verifies health, disabled Quick Demo Login, anonymous session denial, SQLite integrity and seeded case count. Following actual provisioning, verify role journeys, protected document access and restart a disposable conversation on the mounted volume. Run live cloud acceptance only after separate inference authorisation. No cloud acceptance is recorded yet. [Manual promotion workflow](https://github.com/zeel-doshi/harbourline-aml-copilot/actions/workflows/deploy-gcp.yml)

The helper restores the previous container if the candidate fails smoke checks. For a planned rollback, deploy the previously verified Artifact Registry digest and matching Git revision. Back up the disk before change and keep the original volume attached. Stop only the dedicated Harbourline VM when the demo ends. Storage continues to accrue charges while retained. Inventory resources before any explicitly requested cleanup.
