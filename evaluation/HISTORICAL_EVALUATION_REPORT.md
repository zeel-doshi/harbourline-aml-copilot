# Harbourline final evaluation ? 27 November 2026

## Scope and method

AC09 was executed once after explicit user approval: at most 32 calls, no retries, US$0.25 reservation budget (US$0.24 maximum estimate at configured 12,000 input / 3,000 output token ceilings). Actual run: **25 calls** to `gemini-3.1-flash-lite`: 12 Analyst, 5 eligible paired Critic, 8 separate Critic challenges. No further paid run was made.

`heldout_cases.json` contains 12 new synthetic cases, ALT-701?ALT-712, separate from development alerts ALT-001?ALT-030 and the former four-case evaluation. Scenarios: normal evidence, missing KYC, missing transactions, stale KYC, stale transactions, conflicting country records, multiple linked accounts, decimal/window boundary, invalid numeric source, source linkage failure, adversarial notes, nested identities. Production `assemble()` supplies evidence. Expected fact texts, source references, totals and defect labels were authored separately before the live run; they are not derived from model/Critic judgments. These are author-defined labels, **not independently human-validated ground truth**. Twelve closely controlled cases are not a representative bank sample or a statistical efficacy study. Once used, these cases are regression fixtures; future tuning needs a new held-out set.

Dataset SHA-256: `bdcdc0285f386758fd550dff2a8339fb825c1f69aa407664b336d64e108d03ab`.

The same Analyst output is reused for the matched Critic arm. Runtime validation rejects unsafe/invalid candidates before calling Critic. Challenge candidates deliberately bypass that first-stage gate for isolated Critic measurement; this is not a production path. Canonical text, source support, numerical values and completeness are scored against the fixed oracle, independently of Critic. Claims may group several facts, so claim denominators differ between arms. Strict grounding includes correct observation/limitation classification. Numerical accuracy compares number strings in numerical claims, not fact-ID presence. Unknown/failed outputs are excluded from claim accuracy denominators and reported separately. All expected facts are required by the evaluation completeness rubric, which is stricter than the runtime minimum.

## Measured live results

| Measure | Deterministic | Analyst only | Analyst + Critic |
|---|---:|---:|---:|
| Cases | 12 | 12 | 12 matched |
| Strict grounding | 127/127 (100%) | 34/39 (87.18%) | Same raw candidate: 34/39 |
| Citation validity | 127/127 | 39/39 | 39/39 |
| Numerical claim accuracy | 52/52 | 17/17 | 17/17 |
| Unsupported text observations | 0 | 0 | 0 |
| Classification defects | 0 | 5 | Same 5, blocked before Critic |
| Material omissions in returned outputs | 0 | 0 | 0 |
| Expected facts unavailable due to absent Analyst output | 0 | 18 across 2 cases | Same 18 |
| Fallback frequency | 0/12 | 7/12 (58.33%) | 8/12 (66.67%) |
| Accepted AI packs | N/A | 5/12 | 4/12 |
| Average / maximum latency | 1.052 / 2.419 ms | 5,685.686 / 30,057.099 ms | 9,860.217 / 38,601.057 ms |
| Known input / output tokens | No inference | 11,764 / 5,861 | 18,136 / 5,933 combined |
| Known estimated expenditure | $0 | $0.01173250 | $0.01343350 combined |
| Known estimated cost / attempted pack | $0 | $0.0009777083 | $0.0011194583 |
| Packs with unknown usage | 0 | 2 | 3 |

Five otherwise source-supported outputs classified the evidence window as a limitation. The runtime correctly withheld them. This is a model contract failure, not a reason to weaken validation during the freeze. Two Analyst requests failed (one timeout, one HTTP error); one eligible Critic timed out. Returned valid summaries and deterministic fallbacks collectively retain complete, grounded displayed evidence in all 12 cases. That fallback result is **not** credited as AI accuracy. Latencies are sequential local measurements, including failures, excluding UI/network-to-user and human handling time.

Normal Critic: four valid passes, one timeout, zero observed false flags among five oracle-clean candidates (only four returned verdicts). It detected no additional normal-pipeline defect because deterministic validation had already withheld invalid candidates. Incremental known cost was $0.00170100, plus one unknown-cost call; average added latency across the 12 cases was 4,174.531 ms. It did not repair output or improve raw grounding, and caused one extra fallback through timeout.

Critic challenge: **5/6 defects detected**, with all five returned defective candidates flagged. The recommendation challenge encountered an HTTP error, so detection for it is unmeasured, not passed. Numeric corruption, unsupported claim, omitted credits, false citation and wrong country were flagged. **0/2 clean controls falsely rejected**. Challenge latency/tokens/cost remain separate in the call ledger and do not enter per-pack economics. Small denominators and transport failures prevent a general reliability claim.

The offline mock run confirms assembler/oracle plumbing (127/127 grounding/citations, 52/52 numeric, no fallbacks); its always-pass mock Critic detects **0/6** defects. Mock is not evidence of LLM quality. The former four-case `results.json` is historical and its misleading defect-detection interpretation is superseded by this report.

## Usage, budget and uncertainty

All 25 requests: **29,865 known input tokens, 6,310 known output tokens**, **US$0.01693125 known estimated cost**. Four requests have unknown usage (two timeouts, two HTTP errors). Their combined conservative reservation is **US$0.02221725**, giving **US$0.03914850 known cost plus unknown-call reservations**. All-call preflight reservations totalled **US$0.14020025**, below the approved budget. Reservations are not billed charges. No invoice reconciliation is claimed; HTTP status/body details were not retained, so their precise provider cause is unknown. No retries were made.

Estimates use standard paid pricing of $0.25 per million input tokens and $1.50 per million output tokens, including reported thinking tokens. Source: [Google Gemini 3.1 Flash-Lite announcement](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-3-1-flash-lite/). Free-tier/discount eligibility, taxes and currency conversion are not assumed. Production adapter now preserves usage on non-JSON output rejection and includes thinking tokens; malformed/absent provider envelopes can still leave usage unknown.

Raw outputs and per-case measurements: `results_live.json`; durable reservations and sanitized statuses: `results_live.ledger.json`. Offline controls: `results_mock.json` and its ledger. Labels were unchanged. Metrics were recalculated offline from retained outputs to distinguish classification defects from unsupported text, and unavailable outputs from actual omissions; no additional calls were used. `--rescore` verifies the dataset hash and never contacts a model.

## Human timing and acceptance gate

`human_timing_worksheet.csv` is blank by design: 12 cases ? manual-source, deterministic-pack and Analyst+Critic-assisted conditions, with rotating order. Assign different reviewers/counterbalanced cases to limit recall; fix the evidence cutoff and the review task; record start/end, active and idle time, factual accuracy, missed gaps and human judgment. A reviewer must verify the oracle independently before interpreting business benefit. Do not treat app viewed-to-disposition wall time as active handling time. Actual measurements will be recorded separately; the 10-minute target remains unmeasured.

AC09 is **executed with limitations**, not an unconditional acceptance pass. Independent labels, human review timings, browser acceptance and a larger operationally representative study remain open. The measured fallback rate does not support production rollout or a claim that Critic currently improves normal-case correctness.

## Reproduction

```powershell
.\.venv\Scripts\python.exe evaluation/run_eval.py --mode mock
.\.venv\Scripts\python.exe evaluation/run_eval.py --rescore evaluation/results_live.json
```

A new paid run requires fresh explicit approval; then use `--mode live --approved-live --output evaluation/results_live_NEW.json`. Existing live ledgers refuse silent reuse. The runner has a fixed 32-call ceiling, 30-second timeout, 12,000-byte conservative input bound, 3,000 output tokens and $0.25 reservation ceiling; it reserves before each call and makes no retries. The evaluation uses an isolated source database and its own ledger, not the demo database or governance approval history. A paid evaluation is not approval to activate a prompt configuration.
