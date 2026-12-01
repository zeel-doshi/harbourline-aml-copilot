# Harbourline AML Evidence Console

A local prototype for the Harbourline Bank capstone. It assembles a cited evidence pack from synthetic nightly extracts so an L1 analyst can spend less time gathering data. The analyst records a simulated decision. L2 and QA can replay the pack that supported it.

## Run locally

Use Python 3.14 and Node.js 22.12 or newer. Run the following from the project root in PowerShell.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m backend.seed
.\.venv\Scripts\python.exe -m pytest backend/tests -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m backend.app
```

On macOS or Linux, use a durable installation of Python 3.14 and run the following commands.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
npm --prefix frontend ci
.venv/bin/python -m backend.seed
.venv/bin/python -m pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run build
.venv/bin/python -m backend.app
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). When that port is busy, append `--port 8001` to the launch command and open [http://127.0.0.1:8001](http://127.0.0.1:8001). FastAPI serves the compiled React app and API together on loopback. The launcher disables proxy headers.

The seed inserts or upgrades 30 versioned alerts. It preserves reviewed packs and audit history. Mira Sen has 20 North team assignments and Priya Raman has ten South team assignments. The app creates `.local/signing-secret` on first startup and uses `.local/harbourline.sqlite3` by default. Both are ignored, along with `.env`. For a clean rehearsal, append `--db .local/rehearsal.sqlite3` and choose a new filename if that rehearsal file already exists.

## Sign in

Open the [login screen](http://127.0.0.1:8000/login) and enter a synthetic username and password. Quick Demo Login is hidden and denied by default. Explicitly set `DEMO_MODE=true` and `HARBOURLINE_ENV=local-synthetic` to show nine groups containing 11 identities. Use **Sign out** to change identities. The table lists the public, fixed synthetic fixtures used for this local prototype.

| Account | Username | Demo password | Assigned alerts |
|---|---|---|---|
| Mira Sen · L1 North | `l1.north` | `Harbour-North-26!` | ALT-001 to ALT-020 |
| Priya Raman · L1 South | `l1.south` | `Harbour-South-26!` | ALT-021 to ALT-030 |
| North L2 Investigator | `l2` | `Harbour-Investigate-26!` | North escalations |
| South L2 Investigator | `l2.south` | `Harbour-South-L2-26!` | South escalations |
| QA Reviewer | `qa` | `Harbour-Quality-26!` | |
| Agent Owner | `owner` | `Harbour-Owner-26!` | |
| CCO / Compliance | `compliance` | `Harbour-Compliance-26!` | |
| Partner Operations Lead | `partner` | `Harbour-Partner-26!` | |
| Model Risk | `model.risk` | `Harbour-Risk-26!` | |
| InfoSec | `infosec` | `Harbour-Security-26!` | |
| DPO | `dpo` | `Harbour-Privacy-26!` | |

## Try the demo

- Sign in as **L1 Analyst · North**. Open **ALT-001** for Aarav Kulkarni and click a citation to inspect its source. Acknowledge the pack, enter a rationale, confirm your simulated decision, and escalate. Sign out and choose **L2 Investigator** to replay it.
- Sign in as **L1 Analyst · South** and open **ALT-021** to see the separate South queue. After a simulated escalation, South L2 can replay the saved South pack. North L2 is denied that case.
- Open **ALT-004** as L1 North to inspect two conflicting KYC records. Record a simulated close, then sign in as **QA Reviewer** and record a finding that the sampled closure should have been escalated. The original disposition remains in the audit history.
- Choose **Agent Owner** to inspect calls and fallbacks or run a local synthetic configuration regression. Sign in as **CCO / Compliance** to decide on the exact evaluated version. Return to Agent Owner to activate the approved version. Partner Operations, Model Risk, InfoSec and DPO have scoped read-only views.

[Full walkthrough](docs/DEMO_WALKTHROUGH.md) · [Operational runbook](docs/OPERATIONAL_RUNBOOK.md)

## AI modes

Normal startup leaves AI off even when a key exists. Mock mode runs both stages with deterministic fixture responses and no network:

```zsh
HARBOURLINE_ENV=local-synthetic DEMO_MODE=true HARBOURLINE_AI_MODE=mock \
  .venv/bin/python -m backend.app --port 8001 --db .local/mock-rehearsal.sqlite3
```

Live mode requires explicit enablement and a key in the local `.env`. Generating a summary can incur charges:

```zsh
HARBOURLINE_ENV=local-synthetic DEMO_MODE=false HARBOURLINE_AI_MODE=live \
  .venv/bin/python -m backend.app --port 8001 --db .local/live-rehearsal.sqlite3
```

The Analyst selects typed, cited reference IDs. The mandatory Critic checks that exact selection, with deterministic evidence retained on failures. Both stages use vetted instructions and an allowlisted, masked request. The flow uses one call per component by default, with 15 seconds per component, a 30-second shared inference deadline, a 12 KiB request ceiling and 768 configured output tokens. Five new runs per actor per minute and 60 reserved calls per UTC day apply. Default reservation is US$0.008448 per new generation and US$0.25 daily. Set the budget and USD-per-million rates using `.env.example`. The local estimates and reservations can differ from provider billing.

`GEMINI_API_KEY` is the default credential. Set `GEMINI_API_KEY_SECONDARY` in your local `.env` to allow one switch per generation after an eligible authentication or invalid-key response. Use an authorized backup key for the same project. A credential switch does not reset rate limits, quota, or deadlines. Before dispatching a failover attempt, Harbourline reserves another call and its cost inside the existing daily limits. HTTP 429, general permission or service errors, timeouts, Critic flags and output validation failures are terminal. The operations ledger stores only the `primary` or `secondary` alias. If only the secondary key is configured, it can serve as the initial credential. The evaluation runner uses the primary key alone with no failover or retries. [Gemini project rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

For browser regression, install the pinned Chromium build with `npm --prefix frontend exec -- playwright install chromium` if needed, then run `npm --prefix frontend run test:browser` with port 8001 free. It starts its own temporary database and mock server. The browser smoke reads `HARBOURLINE_BROWSER_PYTHON` when using a nonstandard virtual environment.

## Verification and capstone references

- [Rebuild verification and AC01–AC23 coverage](docs/implementation/REBUILD_VERIFICATION.md)
- The supplied problem statement and capstone presentations ([Harbourline_Capstone_v09.html](Harbourline_Capstone_v09.html) and [Harbourline_Capstone_v08.html](Harbourline_Capstone_v08.html)) are retained in the repository as reference materials.
- [Rebuild evaluation](evaluation/EVALUATION_REPORT.md) · [Historical evaluation](evaluation/HISTORICAL_EVALUATION_REPORT.md) · [Human timing worksheet](evaluation/human_timing_worksheet.csv)
- [Sponsor recommendation](docs/SPONSOR_RECOMMENDATION.md) · [Decision log](docs/DECISION_LOG.md)

## Conversational investigation workspace

Open an assigned alert and select **Open Investigation Assistant**. The existing **Evidence &
review** tab still serves the original workflow. The new workspace includes case-scoped private
conversations, filtered ledger analysis, a searchable evidence library, page citations, downloadable
PDFs and human-confirmed workflow actions. Generated records are synthetic and seeded into the
selected local database.

Use a separate rehearsal database with Quick Demo Login and mock inference.

```zsh
npm --prefix frontend run build
HARBOURLINE_ENV=local-synthetic DEMO_MODE=true HARBOURLINE_AI_MODE=mock \
  .venv/bin/python -m backend.app --port 8001 --db .local/workspace-demo.sqlite3
```

Open the local login screen. Sign in as Mira Sen, open ALT-002, and use the suggested cash,
KYC and SOP questions. Ask **Escalate this alert**, review and confirm the card, then sign in as
North L2 (Dev Rao) to inspect the handover. Use a fresh rehearsal filename to repeat the same
simulation from an open alert. [Local login](http://127.0.0.1:8001/login)

Gemini remains the default conversational provider. For an explicitly authorised live synthetic
run, set the provider, model and credential locally. Groq can be configured through
`HARBOURLINE_ASSISTANT_PROVIDER=groq`, a supported strict-JSON-schema model and `GROQ_API_KEY`.
A secondary provider or model is optional. Configure the respective pricing values for nondefault
models. The assistant reserves each attempt before dispatch and shares the existing daily limits.
Without live opt-in, mock calls stay in-process and recorded usage remains unreported.
The original evidence-pack route keeps its existing Gemini configuration.
[Groq structured output documentation](https://console.groq.com/docs/structured-outputs)

[Architecture and tool catalogue](docs/Harbourline_Architecture_Final.md) ·
[Demo walkthrough](docs/DEMO_WALKTHROUGH.md) · [Evaluation](evaluation/EVALUATION_REPORT.md)

## Redesigned investigation workspace

Install the pinned requirements, including `pypdf`, and build the frontend before launching:

```zsh
.venv/bin/python -m pip install -r requirements.txt
npm --prefix frontend run build
HARBOURLINE_ENV=local-synthetic DEMO_MODE=true HARBOURLINE_AI_MODE=mock \
  .venv/bin/python -m backend.app --port 8001 --db .local/workspace-redesign.sqlite3
```

Sign in at [Quick Demo Login](http://127.0.0.1:8001/login). As North L1, open ALT-002. Use
**Transactions** for the original review window and filterable supplementary ledger, **Documents**
to open an authenticated PDF drawer, and **Related Accounts** to inspect an authorised account,
relationship verification, recurring counterparties and matched transfers. The case and Copilot
stay open as you switch evidence tabs. **Review and decide** opens the human confirmation form.

Supplementary corpus v2 is generated at startup. It coexists with version 1 on upgraded databases.
For demo rehearsal, use a separate local database. Live conversational providers require distinct
authorisation from this mock workflow. [Architecture](docs/Harbourline_Architecture_Final.md) ·
[Runbook](docs/OPERATIONAL_RUNBOOK.md) · [Verification](evaluation/EVALUATION_REPORT.md)

## Live and mock demonstrations

Open the refactored local demo on [port 8000](http://127.0.0.1:8000/login) or the mock rehearsal on
[port 8001](http://127.0.0.1:8001/login). Port 8002 retains the earlier live database. These are loopback-only processes with separate database,
session and spending settings. Start as North L1 to open ALT-002. Live AI is available on complex
requests and predictable local operations still use deterministic evidence. The default
configuration remains opt-in for external inference.

The active live setup uses Groq `openai/gpt-oss-20b` for the primary Copilot and Critic with
Gemini fallback disabled. A separately configured `GROQ_API_KEY_SECONDARY` can be attempted once
when a dispatched request explicitly rejects the primary key. HTTP 429 applies across Groq aliases.
Invalid outputs, Critic flags and local budget denials return relevant deterministic assistance.
Both requests count against reservations. Free-tier rate-limit headers are observational and leave
local caps in force. Actual billed expenditure remains unreported by the provider.
STR/SAR/FINnet preparation remains outside prototype scope. The Agent Owner dashboard displays
executive request, token, latency, validation/fallback, estimated cost, and agent-level breakdowns.
The application checkpoint passed 103 backend tests, five frontend tests and the production build.
Final results and image references are recorded by the private main CI run.
[Runbook](docs/OPERATIONAL_RUNBOOK.md) · [Evaluation](evaluation/EVALUATION_REPORT.md) · [Cloud deployment status](docs/DEPLOYMENT.md) · [Capstone V0.11](Harbourline_Capstone_v11.html)

## Containerization & GitHub Actions CI/CD

A multi-stage `Dockerfile`, `.dockerignore`, `docker-compose.yml`, and `.github/workflows/ci.yml`
package the compiled React console and FastAPI backend as a non-root container with persistent
`/app/.local` storage (`harbourline_data` volume for SQLite, conversation history, evidence packs,
and `.local/signing-secret`) and a `/api/health` check.

```bash
docker compose build
docker compose up -d
```

Compose uses host networking so the container retains the application's loopback-only checks and can
be accessed at [port 8000](http://127.0.0.1:8000/login). Use a supported Docker host with host networking
enabled and port 8000 free. On push to `main` or `refactor/**`, `.github/workflows/ci.yml` runs backend/frontend
tests, oracle/rebuild checks, `npm audit` and `pip-audit`, container build and persistent-storage smoke
verification, Trivy `CRITICAL`/`HIGH` image scanning, and publishes the container image to private GHCR
(`ghcr.io/zeel-doshi/harbourline-aml-copilot`) without deploying to GCP.

## Hosted examiner assessment

[Open Harbourline HTTPS](https://harbourline.34-180-62-207.sslip.io/login). Choose any of the nine Quick Demo categories or sign in with a synthetic employee account. The assessment login page opens directly over HTTPS. Sign out before selecting another identity. [Verified release, costs and security](docs/DEPLOYMENT.md) · [V0.11 capstone](Harbourline_Capstone_v11.html)
