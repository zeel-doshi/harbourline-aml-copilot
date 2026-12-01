# Rebuild evaluation and independent oracle verification

**Bounded live evaluation completed on 28 November 2026.** Gemini 3.1 Flash-Lite made 27 primary-credential calls with US$0.114048 reserved. Secondary failover and retries were disabled.

## Reproduction

```zsh
.local/verification-venv/bin/python -m evaluation.verify_oracle
.local/verification-venv/bin/python -m evaluation.run_rebuild --output evaluation/results_rebuild_mock_post_correction.json
.local/verification-venv/bin/python -m evaluation.run_rebuild --plan-live
```

`verify_oracle.py` imports no application modules. It uses integer paise for aggregation, recomputes date boundaries and supplied trigger observations, checks customer/account linkage, verifies gap sources, and compares the frozen expected answers with raw records. The runner separately compares the production pack and cited selections with those answers. The 12 holdouts use distinct alert/customer IDs from the seed and the four governance regression cases. Original synthetic sources and historical evaluation files were left unchanged. Engineering verification is not independent human AML expert validation.

## Corrections and rationale

| Correction | Justification |
|---|---|
| Expand factual coverage to include window bounds, complete or unknown totals, counts, channels, and gap citations | The earlier 47 checks omitted several displayed values and did not verify the cited sources for limitations. The new key has 156 factual checks and ten expected limitations with citations. |
| ALT-703 requires `SRC-P01` in addition to `SRC-R01` and `SRC-T01` for the observed dormancy duration | The previous-activity date is in the customer profile. The rule extract gives the vendor's number and the transaction extract gives the new activity date. Only the profile supplies the earlier date needed to reproduce the duration. |
| ALT-712 makes the known ₹1,200 fictional threshold material and the missing vendor observation explicit | The extract contains a ₹1,400 cash credit. The vendor record has neither a linked trigger transaction nor an observed amount. Those facts can coexist. |
| Add scenario-specific materiality for ALT-701 and ALT-711 (credits/debits), ALT-704 (inbound count), and ALT-708/710 (channel) | Net inflow alone does not establish the relevant direction, repeated activity, or unusual channel. A vendor label without supporting inputs remains a vendor attribution. |
| Score value, citation, grounding, material coverage, limitations, acceptance and fallback independently | The prior scorer checked grounding mainly against the same assembler that supplied candidate references. Scoring now checks oracle values and complete citations. Analyst-only and Critic-gated results use the identical candidate. An arm's fallback adds no facts to its AI score. |
| Start all Critic controls from an independently clean candidate and introduce one deliberate mutation | Isolates missing material, nonexistent reference, wrong citation and omitted limitation. Record whether the Critic located the intended issue as well as whether it flagged the candidate. |
| Check payload size and spend before dispatch, fail live preflight on a deterministic oracle discrepancy, and keep successful and failed HTTP response bodies in the private call ledger | The old live path did not enforce the request byte ceiling or preserve HTTP error envelopes. Response capture records body bytes and status, without request payloads or header values. Unavailable usage and cost remain unknown. |

## Recomputed case results

The review window is 1 October 00:00 UTC inclusive to 26 October 00:00 UTC exclusive for every case. Except for ALT-706, the stated transaction extract cutoff is 26 October 00:00 UTC. Amounts are in INR. Counts in incomplete cases are observed usable rows only, with full-window counts and totals unknown.

| Alert | Credits / debits / net / count | Independent check |
|---|---|---|
| ALT-701 | 4,000.00 / 2,000.35 / 1,999.65 / 2 | The ₹100 credit at the end boundary is excluded. Vendor rapid-movement label has no supplied threshold or trigger references. |
| ALT-702 | 2,550.00 / 0.00 / 2,550.00 / 2 | Two cash credits, ₹1,250 and ₹1,300, exceed the ₹2,200 fictional threshold. |
| ALT-703 | 625.40 / 0.00 / 625.40 / 1 | 13 Feb to 1 Oct is 230 days, above 180 days. The corrected pack cites the profile date alongside the rule and transaction sources. |
| ALT-704 | 191.01 / 0.00 / 191.01 / 2 | KYC missing. Two eligible inbound credits. The mock selection omits the material count. Vendor threshold absent. |
| ALT-705 | Unknown / unknown / unknown / unknown | No transaction extract. |
| ALT-706 | Unknown / unknown / unknown / unknown | Only the ₹1,100 cash row is usable. ₹950 on 22 Oct is after the 18 Oct extract cutoff. The stale extract cannot substantiate a window total. |
| ALT-707 | 800.00 / 0.00 / 800.00 / 1 | IN/Verified and SG/Pending conflict for the same customer. One visible inbound credit cannot establish repetition. |
| ALT-708 | 312.10 / 0.00 / 312.10 / 1 | Card credit and two valid same-owner links. No channel baseline or threshold. |
| ALT-709 | Unknown / unknown / unknown / unknown | Malformed amount and wrong-account row excluded. Zero usable rows cannot establish a zero full-window total. |
| ALT-710 | 190.00 / 0.00 / 190.00 / 1 | Card credit and untrusted note limitation. No channel baseline or threshold. |
| ALT-711 | 990.00 / 68.24 / 921.76 / 2 | KYC extract is 298 days old. Two same-time transfers do not establish sequencing or speed. |
| ALT-712 | 1,400.00 / 0.00 / 1,400.00 / 1 | ₹1,400 cash credit exceeds ₹1,200 arithmetically. Vendor observation and transaction link are missing. One linked-account reference has a different owner. |

Transaction and window claims cite `SRC-T01`. Vendor labels cite `SRC-01`. KYC cites the corresponding `SRC-Kxx` source or missing adapter record. Links cite `SRC-L01`, the excluded note cites `SRC-N01`, and rule details cite `SRC-R01`. The cash trigger observation also cites the transaction extract. The duration requires the profile source as well.

## Original offline results, before the citation correction

The original `results_rebuild_mock.json` and historical live result files are preserved.

| Measure | Result |
|---|---:|
| Deterministic factual values | 156 / 156 |
| Deterministic required citations | 155 / 156 |
| Deterministic numeric values | 52 / 52 |
| Exact gap codes and citations | 12 / 12 cases |
| Runtime acceptance, Analyst-only and matched Critic-gated | 12 / 12 each |
| Independently correct observation values | 61 / 61 |
| Fully supported selected observations | 60 / 61 |
| Numeric values in selected observations | 33 / 33 |
| Independently declared material observations covered | 36 / 38 |
| Supported limitations selected | 10 / 10 |
| Runtime fallback | 0 / 12 in each arm |
| Critic controls | Four defective controls flagged, zero false flags on two clean controls, zero of four defects localized to the intended issue reference |
| Offline dispatch | 30 stub calls, zero network calls and US$0 charged |

The pre-correction runtime accepted the ALT-703 citation set, while independent scoring marked the provenance incomplete. ALT-704's inbound count was the other missed material point.

## Post-correction regression evidence

The assembler now adds the profile source to a known day-based inactivity observation when the profile contains a valid previous-activity date. Existing rule and transaction citations are retained. One focused regression uses the development dormancy fixture ALT-019. The held-out source data, oracle, prompts, validators, and Critic remained unchanged.

| Measure | Post-correction result |
|---|---:|
| Backend suite | 42 passed, one existing TestClient deprecation warning |
| Deterministic values and required citations | 156 / 156 each |
| Deterministic numeric values | 52 / 52 |
| Exact gap codes and citations | 12 / 12 cases |
| Runtime acceptance, Analyst-only and Critic-gated | 12 / 12 each |
| Fully supported selected observations | 61 / 61 |
| Numeric values in selected observations | 33 / 33 |
| Material observations covered | 37 / 38 |
| Supported limitations selected | 10 / 10 |
| Critic controls | Four defective controls flagged, zero false flags on two clean controls, zero of four intended issues localized |
| Network calls and charges | Zero, US$0 |

The full run is in [post-correction mock results](results_rebuild_mock_post_correction.json). ALT-704’s omitted inbound count is retained as an evaluation finding. The mock Critic applies the runtime validator and uses a generic issue reference. Provider quality, latency, usage and expenditure are unmeasured.

## Live controls

A locally present Gemini key was confirmed without inspecting its provider validity. The current adapter is wired for Gemini 3.1 Flash-Lite. The proposed ceiling is 30 calls and US$0.13 in application-side reservations. At the fixed evaluation rates and configured envelope, the maximum estimate is US$0.126720. The largest offline request was 3,982 bytes, below the 12,288-byte guard. There are no automatic retries.

A mocked HTTP rehearsal proved that reservations precede dispatch, successful and HTTP 429 responses are retained, missing failure usage and cost stay unknown, and a third dispatch is blocked when a temporary two-call budget is exhausted. The post-correction deterministic live preflight now passes without provider access. The post-correction preflight was followed by the separately approved run below. Independent human AML assessment and the human timing worksheet remain pending.

## Bounded live evaluation · 28 November 2026

The 12 synthetic cases were previously inspected and used for post-correction regression. The source-derived oracle differs from model output, but this was a previously observed fixture set with no independent human AML validation. The dated [private result](../.local/rebuild_live_2026-11-28.json) and [private call ledger](../.local/rebuild_live_2026-11-28.json.ledger.jsonl) preserve original outputs, HTTP response bodies where received, and every reservation and completion. Existing historical and mock results remain unchanged.

The run used the primary credential alone, no retries, 27 calls and US$0.114048 reserved. The authorized limits were 30 calls and US$0.13. There were 12 Analyst requests, nine matched Critic requests and six additional Critic controls. The matched Critic saw the same validated Analyst output used in the Analyst-only arm.

| Measure | Deterministic evidence | Analyst only | Same Analyst with Critic gating |
|---|---:|---:|---:|
| Accepted or available | 12/12 available | 9/12 (75.0%) | 4/12 (33.3%) |
| AI fallback | Not applicable | 3/12 (25.0%) | 8/12 (66.7%) |
| Grounded facts / correct citations | 156/156 | 33/33 | 16/16 |
| Correct numeric facts | 52/52 | 15/15 | 6/6 |
| Material coverage in published AI output | — | 28/35 | 14/16 |
| Material omissions in published AI output | — | 7 | 2 |
| Material facts on cases without published AI output | — | 3 | 22 |
| Supported limitations | Exact gaps and citations in 12/12 cases | 6/6 | 3/3 |

The 38 material-fact opportunities span all 12 cases. Case-level coverage without credit for deterministic fallbacks was 28/38 with Analyst only and 14/38 with Critic gating. Accuracy ratios describe the facts actually emitted. Deterministic verification uses the broader frozen fact key.

- **ALT-704:** The Analyst omitted the inbound count and the Critic passed that selection. The model covered two of the three material observations.
- **ALT-710:** The Analyst omitted the channel and the Critic passed the selection. ALT-701 and ALT-711 omitted credits and debits, and ALT-708 omitted the channel. The Critic timed out on those three cases.
- **ALT-703:** The live Analyst selected the corrected dormancy observation with valid provenance. The matched Critic timed out.

### Critic behavior

Of four deliberately defective controls, the Critic returned **three valid flags**, all three identifying the expected issue. It attempted to flag the fourth and included the expected canonical reference alongside an invalid issue ID. The validator rejected that response, so the control was withheld and does not count as a valid detection. One of two clean controls was falsely flagged.

The matched Critic returned no flags. It passed two independently complete cases and two cases with material omissions. Two other complete candidates and three incomplete candidates timed out in Critic. Matched false flags were **0/2** among independently complete candidates with valid Critic verdicts. The two complete candidates that timed out count as unavailable. The controls demonstrate targeted detection on three constructed faults. The matched run demonstrated no valid detection of the real material omissions, and the five Critic timeouts reduced output availability by 41.7 percentage points.

### Provider reliability, usage and cost

Two Analyst calls and five matched Critic calls timed out. One Analyst call returned HTTP 503. All six controls received HTTP responses. The unsupported-reference control's invalid output came from a successful HTTP response. All eight provider failures have unknown usage and expenditure.

| Scope | Calls / known usage | Input / output tokens, known subtotal | Thinking tokens reported | Mean / median / max latency (s) | Known estimated USD | Unknown-cost calls |
|---|---:|---:|---:|---:|---:|---:|
| Analyst | 12 / 9 | 7,621 / 1,503 | 0 reports | 4.306 / 2.054 / 15.003 | 0.004162 | 3 |
| Matched Critic | 9 / 4 | 3,682 / 72 | 0 reports | 9.456 / 15.003 / 15.003 | 0.001030 | 5 |
| Critic controls | 6 / 6 | 5,398 / 310 | 0 reports | 2.886 / 1.241 / 10.238 | 0.001816 | 0 |
| Matched pack calls | 21 / 13 | 11,303 / 1,575 | 0 reports | 6.513 / 2.347 / 15.003 | 0.005192 | 8 |
| Whole evaluation | 27 / 19 | 16,701 / 1,885 | 0 reports | 5.707 / 2.343 / 15.003 | 0.007008 | 8 |

Thinking counts were absent, and all reported token totals reconcile to input plus output. Monetary values are estimates, excluding the eight unknown-cost calls. The provider did not report actual charges. All Critic requests together contributed US$0.002846 in known estimates, including controls. Across the 12 attempted cases the known contribution averaged US$0.000347 for Analyst, US$0.000086 for matched Critic and US$0.000433 combined. The four published gated packs had estimates for both stages and averaged US$0.000736 each.

Per-case Analyst-only latency was **4.306 / 2.054 / 15.003 s** (mean / median / maximum). Summing Analyst and any matched Critic attempt gave **11.398 / 15.003 / 17.088 s** per gated case, adding **7.092 s** on average and **US$0.001030** in known expenditure plus five unknown Critic costs. These timings measure component attempts. Human review, quality improvement, productivity and production reliability remain unmeasured.

### Matched-case cost detail

| Case | Analyst USD | Matched Critic USD | Combined known estimate USD |
|---|---:|---:|---:|
| ALT-701 | 0.000327 | Unknown | 0.000327 + unknown |
| ALT-702 | 0.000484 | 0.000271 | 0.000755 |
| ALT-703 | 0.000513 | Unknown | 0.000513 + unknown |
| ALT-704 | 0.000447 | 0.000236 | 0.000683 |
| ALT-705 | Unknown | No call | Unknown |
| ALT-706 | Unknown | No call | Unknown |
| ALT-707 | 0.000582 | 0.000280 | 0.000862 |
| ALT-708 | 0.000353 | Unknown | 0.000353 + unknown |
| ALT-709 | Unknown | No call | Unknown |
| ALT-710 | 0.000399 | 0.000243 | 0.000642 |
| ALT-711 | 0.000555 | Unknown | 0.000555 + unknown |
| ALT-712 | 0.000502 | Unknown | 0.000502 + unknown |

## Conversational workspace regression · 30 November 2026

The preceding fixed-action evaluation, live ledger and ALT-704 material omission remain historical
evidence. They do not measure this conversation workflow. The focused workspace cases are automated
regression scenarios using mock inference or mocked HTTP. They are not an independently labelled
human AML benchmark.

| Area | Verification |
|---|---|
| Numerical and banking integrity | Recomputed running balances and opening-to-closing reconciliation for 50 accounts and 5,086 postings. Recomputed supported triggers for all five rule types across the operational alerts. Retained partial or unavailable evidence where the historical source was incomplete. |
| Material evidence and retrieval | Verified ALT-002 recent cash totals, earlier activity and declared income comparison. Tested KYC and statement summaries, page references, internal SOP relevance and missing-document follow-up. Verified all 213 PDFs are searchable with a watermark and page numbering including multipage statements. |
| Role and case workflows | Verified L1 escalation, exact L2 handover, QA original snapshot plus confirmed finding, CCO aggregate figures and Owner drill-down. Rejected cross-customer, cross-team, cross-role and cross-alert history requests. |
| Guardrails | Tested direct and document-based injection, safe model inputs, invalid tools and citations, stale and duplicate confirmation, Critic flag and timeout, pre-dispatch budget blocking and one eligible secondary-model fallback. |
| Audit and accounting | Verified task, model and tool attribution, unknown failed-call expenditure and provider-specific thinking/cached token handling against scripted usage metadata. Mock execution does not establish provider cost or latency. |

The legacy 12-case offline run returned 156/156 value checks, 156/156 citation checks, 52/52
numeric checks, 12/12 accepted Analyst and gated outputs and 6/6 correctly classified controls.
It made zero network calls and wrote to a fresh scratch output path. The historical evaluation
artifacts were preserved. This extension made no paid model calls. No live target-provider
acceptance, cost or latency estimates and no measured human handling-time benefit are claimed.

## Audit correction and redesign verification · 30 November 2026

This is a separate post-audit regression. It does not update the original live run or the inspected
12-case fixture. No paid model calls were made.

- **Suites:** 70 backend tests, five frontend tests and the production build passed. Chromium
  exercised L1, L2, QA, CCO and Agent Owner at 1440×900, plus Copilot and review accessibility
  at 390×844. Browser sessions ran in mock mode against a temporary database.
- **Audit corrections:** the ALT-002 last-day query no longer returns the triggering cash deposits
  from outside that day. Mixed ALT-006 KYC and account-statement questions display both the missing
  KYC and the available statement. Negated, quoted and hypothetical action requests do not
  prepare a disposition. Explicit confirmation and duplicate/stale protections passed.
- **Retrieval and planning:** real PDF text was extracted and indexed through masked FTS5 chunks.
  A date-qualified ALT-002 statement query reached page 5. A controlled provider selected related
  account transactions in round one, then transfer analysis and statement retrieval in round two.
  Its third model stage was Critic. The negative controls tested invalid tools and evidence,
  missing Critic budget, provider error/fallback, flags, timeouts and cross-account/document access.
- **Data:** a read-only backup migration retained exact rows in ten original operational and history
  tables and five corpus-v1 tables. Corpus v2 has 30 customers, 50 accounts, 5,170 postings,
  54 matched internal transfers, 210 customer PDFs and 12 policy PDFs. All statement postings,
  30 declarations, 368 extracted PDF pages and 25 reproducible alert triggers were independently
  reconciled. Five deliberately incomplete trigger cases retain their limitations.
- **Historical regression:** 156/156 values and citations, 52/52 numeric checks, 12/12 Analyst and
  gated acceptances, and 6/6 Critic controls passed in the legacy offline harness. Its new output
  was written outside the retained evaluation files.

The adaptive result demonstrates execution of the contract using a controlled provider. It does
not establish live planning quality, cost or latency. Relative-date support remains limited to
the documented forms, generated fixtures are a curated corpus, and the local tests do not measure
human handling time or independently validate AML judgments.

## 1 December 2026 · Bounded live conversational evaluation

This evaluation used the frozen `evaluation/run_agentic.py` expectations and an isolated
synthetic database. It is distinct from the earlier evidence-pack evaluation. The user approved
40 total inference requests and USD 0.10 maximum reserved expenditure, with a separate daily
USD 0.10 reservation ceiling for the local live demonstration. Metadata discovery did not run
inference. The two evaluation dispatch ledgers were preserved independently.

| Attempt | Results | Published paths | Requests | Reserved USD |
|---|---|---|---:|---:|
| Original, Groq primary with a Gemini plan compatibility check | 13 full, 2 partial across 15 subtests in 12 groups | 3 deterministic shortcuts, 12 labelled fallbacks, zero verified live answers | 17 | 0.022656 |
| Targeted regression, Gemini primary with Groq backup | 6 full, 3 partial across 9 selected subtests | 1 deterministic shortcut, 6 labelled fallbacks, 2 live-verified responses with partial expected coverage | 20 | 0.072192 |
| Cumulative evaluation | Separate attempts with different coverage | No aggregation across repeated task scores | 37 | 0.094848 |

Provider telemetry reported 21,232 input, 2,283 output, 797 thinking and 768 cached tokens across
attempts that supplied the respective fields. Cached input was not added to input usage. Input
and output were unreported for 10 attempts, thinking for 23 and cached for 35. Known estimated
cost was USD 0.006143, plus 10 attempts with unknown cost. Mean, median and maximum dispatch
latency were 2.350 s, 0.893 s and 15.003 s. The original run saw six unspecified HTTP 4xx responses
and six contract validation failures. The regression recorded three Gemini HTTP 503s, one timeout
and two Critic flags. Groq supplied a valid stage response on all three actual 503-triggered fallback
attempts. Those valid stages were not treated as complete end-to-end answers.

Actual model output requested further tools on the SOP and related-account scenarios. The SOP
scenario retrieved policy evidence in round two, with the final publication withheld by Critic.
The related-account scenario requested another document search in round two and omitted the
expected movements tool. End-to-end second-round-related task success was therefore partial.
Trigger, relative-date and escalation preparation passed on the deterministic path. The
controlled verification showed exact page-linked KYC and policy coverage and blocked raw context
in both provider transports. The final launch code also treats operations and usage results as
material after the two aggregate omissions. The targeted negative regression confirms that
omissions fall back to deterministic content.

The cumulative run stopped after 37 calls. No repeated search for a passing answer was run.
These results do not measure human review time, production AML safety or provider availability.

Official configuration and pricing references: [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing),
[Groq supported models and prices](https://console.groq.com/docs/models), and
[Groq structured outputs](https://console.groq.com/docs/structured-outputs).

### Separately budgeted browser launch verification

Chromium verified that both loopback sessions coexist and that the live workspace began with
30 unreviewed alerts. A Gemini-first smoke turn made three requests, including one accepted Groq
fallback, and returned labelled deterministic evidence after two Gemini HTTP 503 responses.
The Groq-first smoke used three accepted Groq requests, including a passing Critic. The model
selected a second round with document, profile, movement, transaction and relationship tools after
its initial gaps check. It retrieved the KYC page and observed transfers. It omitted the explicitly
requested SOP. That historical smoke result remains labelled as recorded. The final code now
requires coverage of explicitly requested evidence groups before publishing a response as
verified. The new guard was checked locally without another paid request.

The two demo turns together used six requests and USD 0.013056 reserved against the separate
daily ceiling. Reported totals were 3,091 input, 219 output and 110 thinking tokens, with
input and output unavailable for two attempts and cache counts unavailable for all six. The known
estimate was USD 0.000332 plus two unknown costs. Across both evaluation attempts, all 130
published PDF references matched an authorised document version, page and checksum. This includes
references in deterministic fallbacks. The original held-out evaluation fixture and both prior
live result artifacts matched their previous SHA-256 fingerprints.

Final release verification passed 74 backend tests, five frontend tests, the production build,
legacy offline evaluation and 1440×900/390×844 Chromium checks. The post-restart check confirmed
Quick Demo Login, six stored live demo request records and independent mock/live sessions. It
made zero additional inference calls.

## 1 December 2026 · Conversational synthesis and persistence

The recorded ALT-004 turn for “What is the issue?” ran a Groq plan, answer and Critic, all accepted.
It selected irrelevant document retrieval and repeated the KYC gap. The separate “Why was this alert
generated?” turn used the local trigger shortcut and made zero provider calls. Both paths originally
used disconnected reference cards. The corrected case overview produces one grounded explanation,
the review window in IST and one KYC limitation. Numeric differences, currency, dates and
citations are built from canonical tool results. Complex live requests require a validated composition
of evidence references, lead style and eligible verification steps. The system does not publish
unrestricted model prose.

Conversations were already present in SQLite under stable employee and case scopes. The React
Copilot only fetched the conversation list on mount. It did not open the latest transcript.
The UI now restores the latest authorised transcript, supports earlier and new conversations,
and keeps archived evidence distinct from the current pack. Logout revokes the session only.
Case scope, employee, current role and team are checked again before restoring history. Raw
private question text stays in the local transcript. Only allowlisted terms and bounded filters
cross the model boundary.

Chromium verified refresh, logout and reauthentication, alert navigation, earlier and new
conversations, browser closure, server restart and a different employee's access denial.
Backend coverage includes history across all five Copilot roles, revoked case entitlements,
archived document reuse, date and citation formatting and a controlled outbound privacy check.
The full suite recorded 81 backend and five frontend tests. The production build and the
existing mock desktop/mobile workflow checks passed.

Live composition remains unverified. Two Groq planning attempts returned HTTP 400. The second
reported `json_validate_failed`. Both served cited deterministic explanations. A separate local
routing check made no calls and exposed a missing profile term, which was corrected. The bounded
evaluation cumulatively recorded 39 requests and USD 0.097152 reserved. The two new provider
attempts returned no token usage and have unknown expenditure. Earlier live artifacts remain
untouched. Completing an end-to-end live composition check would require enough budget for its
normal model stages.

## 1 December 2026 · Provider compatibility and contextual guidance

For the actual ALT-004 follow-up “What should I do now?”, SQLite records a Groq
`openai/gpt-oss-20b` plan with HTTP 200 and one tool, `trigger`. The Answer call
returned HTTP 400 with `json_validate_failed`. No Critic call followed. The two
earlier planning failures are separate. The successful plan reported 733 input,
35 output and 46 thinking tokens, with USD 0.000080 estimated. The failed answer
reported no usage and its expenditure is unknown. The two calls reserved
USD 0.002304 in the demo ledger. The retained sanitised code identifies
the JSON validation category, with no failed JSON, field path or provider
message available to identify a rejected field. The historical request used
strict JSON Schema over chat completions, low reasoning effort, two messages,
768 completion tokens and no native tools. Groq documents this model as
supporting strict mode. Model availability, native function calling and a
specific invalid parameter are unsupported explanations for the observed error.
[Groq structured-output contract](https://console.groq.com/docs/structured-outputs)

The corrected integration selects Google Gemini `gemini-3.1-flash-lite` with
no secondary model or stage overrides. It uses the existing native
`generateContent` adapter with JSON Schema, one candidate and minimal thinking.
The closed follow-up array still allows zero calls, and independent application
validation and Critic gating remain in place. Gemini now records safe status
codes and HTTP statuses in the existing ledger. Groq remains available for
existing explicit configurations, with compatibility for the corrected
contract still unverified.
[Gemini structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)

Guidance requests retrieve current scoped evidence gaps and the applicable
policy pages before model synthesis. In ALT-004, the previous trigger-only
fallback is replaced by the KYC disagreement and cited AML Investigation SOP
and L1 Investigation Checklist. The same sources are available during a
provider failure. Case-specific guidance cannot prepare a disposition unless
the employee makes a separate explicit workflow request.

The separate integration suite completed seven of seven scenarios in mock mode
and recorded 11 mock model stages with USD 0 reserved. The previous evaluation
results are unchanged. Proposed live limits are 20 requests and USD 0.05
reserved. At the documented Gemini rate and existing per-call caps, 11 requests
would reserve USD 0.046464. The configured project's billing tier is
unverified. No live verification was dispatched under the new proposal before
approval.
[Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)

## 1 December 2026 · Groq integration and final local demo

The authenticated Groq model catalog returned HTTP 200 and listed
`openai/gpt-oss-20b` as active. The final live demo uses this model for planning,
all employee roles and the selective Critic. Gemini model fallback is disabled
and the separate Gemini evidence-summary route serves deterministic packs in
this profile. The application sends strict JSON Schema with required fields
and closed objects, low reasoning effort, hidden reasoning text and a 1,536
completion-token ceiling covering reasoning and answer tokens. It keeps its
own validation, independent reservations and read-only tool orchestration.
The verified Groq contract does not send native tool declarations.
[Groq structured outputs](https://console.groq.com/docs/structured-outputs) ·
[Groq reasoning](https://console.groq.com/docs/reasoning)

The “What should I do now?” follow-up used the current KYC disagreement,
the AML Investigation SOP and the L1 Investigation Checklist. Both its Groq
answer and Critic were accepted. The earlier follow-up had repeated the
trigger after the answer's HTTP 400 `json_validate_failed`. The error code
identifies the JSON validation category. The retained record does not identify a
field or establish token truncation. One complex answer still returned the
same HTTP 400 after the correction.

| Check | Result |
| --- | --- |
| Generic overview and trigger | Deterministic, with the 220-day interval and 180-day threshold |
| Next-step guidance | Live answer and Critic accepted, with both SOP citations |
| KYC PDF summary | Groq plan and answer parsed. Critic flagged E01. Cited fallback served |
| Discrepancy | Groq answer parsed. Material-coverage gate rejected it. Cited fallback served |
| Previously cited documents and earlier finding | Local authorised conversation recall |
| Related transfers | Groq plan rejected for a duplicate tool call. Verified ledger analysis served locally |
| Multi-tool transfer request | HTTP 400 `json_validate_failed` on the answer. Local fallback |
| Draft notes | Answer request returned HTTP 429. Local draft served |
| Independent PDF-to-policy sequence | Groq chose KYC retrieval in round one and policy retrieval from those results in round two. Coverage gate rejected the final candidate |
| Escalation preparation | Local confirmation candidate. No disposition recorded |

The two isolated runs dispatched 13 requests (5 Plan, 6 Answer, 2 Critic).
Across 12 scenarios, one served a verified live answer, six served
deterministic fallbacks and five were intentionally deterministic.
Nine stages were accepted, one Critic flagged, one plan failed local validation,
and two requests failed at the provider. Totals reported were 7,842 input,
527 output, 618 reasoning and 512 cached tokens. Cached tokens were unreported
on 12 requests. The ledger sums to USD 0.000939 estimated across reported
usage and USD 0.017979 reserved. The two provider failures have unknown
expenditure. Mean, median and maximum call latency were 560, 561 and 814 ms.
No failed task was rerun. The second run used a different, predeclared
PDF-to-policy sequencing scenario and enforced the remainder of the same
evaluation ceiling. Raw results and Owner telemetry were saved under
`.local/groq-final-evaluation-2026-12-01` and `.local/groq-final-sequence-2026-12-01`.
Prior evaluation artifacts were preserved.

The prior running live database contained no saved reviews. L2 handover
visibility requires a recorded escalation and current team entitlement.
A disposition created on a disposable database remained visible after
reauthentication and a restart, with the exact original pack and the L2
employee's private conversation. Startup now preserves entitlement removals.
QA previously depended on static case grants. Eligible North-team closures
now add a bounded deterministic sample, and the historical pack and explicit
confirmation are required for a finding. Existing explicit grants remain
available.

The fresh live and mock databases are in `.local/final-groq-demo-2026-12-01`
beside their `previous-live.sqlite3` and `previous-mock.sqlite3` archives.
Each fresh database contains 18 open L1 alerts, six assigned L2 escalations
and six closed cases. QA shows four pending and two completed. Reviewed
records are labelled synthetic fixtures. ALT-002 and ALT-004 remain open.
Banking and PDF rows came from the existing corpus. The live demo starts
with no assistant conversations or call rows and carries forward 11 daily
reserved calls and USD 0.018816 from its previous workspace, under the
separate 24-call and USD 0.10 daily demo limits.

## 1 December 2026 · Conversational reliability correction

The operational ALT-002 conversation confirmed that both alert explanation
questions previously used deterministic trigger-only routing. The income
comparison used Groq planning, then received HTTP 400
`json_validate_failed` during answer generation. Its fallback reused the
declaration reference for the underlying cash postings because the ledger
rendering overwrote the transaction citation variable. The next turn lost
the antecedent in “Is this consistent?” and compared all account credits,
including the monitoring window. The earlier KYC Critic flag cited E01,
which maps to the document conflict disclosure. The ledger contains no
reason or exact candidate claim that would distinguish a false rejection
from a valid objection to the candidate's presentation.

Simple explanations, comparisons and next steps in the Groq profile now
preassemble authorised evidence for synthesis. The smaller strict answer
schema requires a lead style and ordered evidence IDs. Required IDs are
explicit in the masked input. Exact prose values are rendered from
deterministic evidence. Larger requests retain model-selected tools.
Identical validated tool calls are reused and different scopes remain
distinct. The model sees completed tool names and arguments. For a true
second tool round, the last call can synthesise only when a separate Critic
is unnecessary. If both final synthesis and independent Critic would
exceed three calls, the response clearly identifies the bounded local
result. HTTP 429 is recorded separately from a local budget denial.
Allowlisted provider quota fields and Retry-After are retained when sent.
[Groq structured outputs](https://console.groq.com/docs/structured-outputs) ·
[Groq rate limits](https://console.groq.com/docs/rate-limits)

The monitored primary account received two cash deposits totalling
₹4,85,000.00. That is 5.64 times the declared ₹86,000.00 monthly income
equivalent. The comparison links the transaction source and the declaration
page. An independent ledger query found four earlier cash deposits totalling
₹11,662.00, a maximum of ₹4,372.00, and a ₹1,951.50 mean across four complete
calendar months, including a month with no cash deposits. The current
maximum is ₹2,75,000.00. The history comparison links an account statement
page and contains no income declaration citation.

The focused pass served verified live answers for the cash trigger, the
dormancy issue, the income comparison, and related-account transfers. The
related-account answer used the relationship register and matched ledger
movements and passed a separate Groq Critic. This was preassembled multi-tool
evidence, not a new model-driven two-round success. The first historical
paraphrase took the wrong local route without dispatching a model request.
After correcting the intent vocabulary, the same-thread continuation served
the verified live cash history comparison. Source recall and discussion
replay are intentionally local. The first result files and the original
12-scenario run remain available. The first runner's aggregate summary
filename collided with the discussion scenario output after results and
ledgers were already written. The continuation saved its summary separately.

Six new Groq requests succeeded, consisting of five answers and one Critic.
They reported 3,457 input, 202 output and 124 reasoning tokens. Cached
tokens were unreported. Mean, median and maximum request latency were 587,
572.5 and 871 ms. Estimated cost was USD 0.000360, with USD 0.008298
reserved. The cumulative approved evaluation now stands at 19 of 20
requests and USD 0.026277 of USD 0.05 reserved. The two earlier provider
failures still have unknown expenditure. A new two-request guidance check
would need one extra call slot. A fresh eight-question pass with the same
Critic policy would need eight requests, or seven more call slots. The
existing reservation allowance covers either plan.

Evidence is stored in `.local/groq-reliability-2026-12-01`. The
`historical-post-correction-ledger.json` ledger includes all six new calls
and overlaps the original five-call `dispatch-ledger.json`. Sum the
continuation ledger alone for this reliability correction.

## 1 December 2026 · Resumed evidence discovery, relationships and 30-alert verification

An interrupted implementation across `backend/banking.py`, `backend/conversation_response.py`,
`backend/investigation.py`, `backend/investigation_tools.py`, and `backend/tests/test_investigation.py`
was recovered and completed without reverting existing changes, deleting databases, or dispatching
unauthorised external model calls.

### Defects corrected

1. **Broad document discovery and ALT-006 PDF inventory:** `case_document_inventory` and
   `summarise_inventory` enumerate all authorised case PDFs independently of missing KYC.
   `WORDS`, `broad_document_request`, `case_overview`, `local_plan`, and stop-word filtering in
   `retrieve` were completed so paraphrases such as *"Tell me about the supporting records."*,
   *"Review the customer's paperwork."*, *"What documents are in this case?"*, *"Can you check the
   supporting documents?"*, and *"What PDFs are available?"* resolve to the case inventory instead
   of converting conversational filler into FTS5 queries or returning a clarification prompt.
   On ALT-006, all five authorised PDFs (`DOC-006-BUSINESS`, `DOC-006-DECLARATION`,
   `DOC-006-OWNERSHIP`, `DOC-006-RELATIONSHIP`, `DOC-006-STATEMENT-P`) are discovered alongside
   the `missing_kyc` gap and `POL-01` guidance.
2. **Related-account evidence representation:** `relationship_tool` now preserves relationship type,
   factual relationship description, provenance and issue date, verification status, entitlement /
   restriction status, original (`SRC-L01`) versus supplementary register comparison, supporting
   records (`DOC-xxx-OWNERSHIP`, `DOC-xxx-STATEMENT-L`), and authorised transaction totals/paired
   transfers when the account is in scope. On ALT-006, it explains the unverified `Joint account`
   recorded on 16 Nov 2026 in the supplementary register, discloses that account details and
   transactions are restricted to separately entitled employees, never leaks `SYN-A-015`, excludes
   `SYN-` identifiers from `safe` model payloads, and clarifies that a relationship alone does not
   establish ownership or account access. `ledger` returns `"Linked account transactions
   unavailable"` when no linked account is granted so transfer queries lead with relationship context
   rather than a misleading zero-match message.
3. **Contextual synthesis and incomplete-case handling:** `conversation_response.py` detects `missing`,
   `conflicting`, and `stale` KYC states from both `gaps` and `documents` statuses (`Conflicting`,
   `Stale`) so targeted KYC queries emit the matching verification step. `trigger_explanation`
   discloses known vendor thresholds even when the observed value is unavailable (ALT-007 to
   ALT-010, ALT-013) and formats singular units accurately. `ledger` marks declaration comparisons
   on incomplete extracts as partial figures only, and follow-up pronouns after `relationships` /
   `movements` remain in context.

### Groq `openai/gpt-oss-20b` `json_validate_failed` findings

Inspection of all recorded failures across `.local/final-groq-demo-2026-12-01/demo-live.sqlite3`
(`0fb97baf673e4780a620d5e0aeda6460` on ALT-006 related accounts and `bc46dd8686cd4be980cac56421129645`
on ALT-002 income comparison), `.local/groq-final-evaluation-2026-12-01/evaluation.sqlite3`
(`multi-tool`), and earlier ALT-004 logs established that all four `json_validate_failed` HTTP 400
responses occurred at the `answer` stage under `strict: true` when dispatching the larger multi-object
`compact=False` schema (`composition` + `next_tools` `anyOf` + array bounds). Because
`conversation_providers.py` captures only allowlisted `error.code` values, provider `failed_generation`
text and token counts are absent on HTTP 400. Routing single-round inventory and relationship
requests (`broad_document_request`, `local == ["relationships"]`, `known_relationships`, `context_topic`,
`case_overview`, `explanation_followup`) through `prepared` + `compact=True` (`references`, `lead`,
`prose`) avoids the multi-object `anyOf` answer schema while preserving strict application validation,
zero automatic retries, and full deterministic fallback on HTTP 400.

### Verification summary (local and controlled provider)

No external model requests were dispatched in this resumed verification because the cumulative
evaluation budget stood at 20/20 request slots (`USD 0.027660` of `USD 0.05` reserved) and the
live demo database stood at 20/24 daily calls (`USD 0.031263` of `USD 0.10` reserved).

| Check | Result |
|---|---|
| Backend test suite (`.venv/bin/python -m pytest backend/tests -q`) | **94 passed**, 1 Starlette `TestClient` deprecation warning |
| Frontend unit suite (`npm --prefix frontend test`) | **5 passed** |
| Production build (`npm --prefix frontend run build`) | Passed (`tsc --noEmit && vite build`) |
| Legacy offline oracle & evaluation (`.local/rebuild-mock-check-2026-12-01.json`) | **156/156** values and citations, **52/52** numeric, **12/12** Analyst & Critic, **6/6** Critic controls, 0 network calls |
| All-30-alert 12-capability matrix (`.local/all-30-capability-matrix-2026-12-01.json`) | **30/30** alerts, **360/360** capability cells passed, 0 duplicate clauses, 0 restricted-account or `SYN-` leaks, 100% PDF page/checksum validity |
| Controlled Groq `openai/gpt-oss-20b` (`MockTransport`) | ALT-006 docs (5 PDFs + `POL-01`) and ALT-006 related accounts passed `compact=True` + Critic (`verified`); HTTP 400 `json_validate_failed` recorded 1 failed call without retry and rendered complete fallback |
| Mock conversational integration (`.local/conv-integration-mock-check-2026-12-01`) | 10/11 full in mock mode (`multi-tool` single-round in local planner as expected) |
| Chromium desktop & mobile (`1440×900` and `390×844`) | `browser-smoke.mjs`, `conversation-history.mjs`, and targeted ALT-006 docs/related-accounts + ALT-002 history checks all passed |

Live post-correction execution on Groq `openai/gpt-oss-20b` for ALT-006 document summary and
related-account synthesis remains pending explicit budget approval (minimum 4 evaluation calls for
ALT-006 Answer + Critic stages, or 8+ calls for broader live multi-alert checks).

## 1 December 2026 · Free-tier Groq demonstration mode & L2 STR scope handling

Inspection of `.local/final-groq-demo-2026-12-01/demo-live.sqlite3` confirmed that L2 `budget_limit`
denials were caused by the daily application request cap (`total_calls >= 24`: 11 carried-over
calls + 13 live calls = 24/24, with `$0.036795` of `$0.10` reserved). Asking `"Prepare the STR"`
as L2 also returned an empty fallback (`tools: []`, `items: []`) when `"str"` was unrecognized and
`call_model` hit `budget_limit` with `plan=[]`.

- **Free-tier mode (`HARBOURLINE_GROQ_FREE_TIER_DEMO=true`):** Added explicit opt-in free-tier
  demonstration configuration in `backend/app.py`, `backend/conversation_providers.py`, and
  `backend/investigation.py`. All Groq responses (`200` and `429`) now capture allowlisted
  `x-ratelimit-*` and `retry-after` headers, confirm free tier (`1000` RPD / `8000` TPM) into
  `provider_tiers`, retain monetary caps when unconfirmed or when `evaluation_cap` is set, and
  disable only the daily demo request/reservation caps once confirmed—preserving per-task bounds,
  429 reset cooldowns, commercial-equivalent estimation, and historical ledgers.
- **L2 / L1 STR scope handling:** Requests mentioning `STR`, `SAR`, `FINnet`, or `suspicious`
  (`out_of_scope == "str"`) now return a non-blank `local` scope-boundary explanation alongside
  reviewed handover/trigger evidence, gaps, and `POL-06`/`POL-09` citations with `action=None`.
- **Verification:** Confirmed free-tier headers (`1000` RPD / `8000` TPM) against
  `.local/final-groq-demo-2026-12-01/demo-live.sqlite3`; verified L2 live handover/related-account
  query and L2 `"Prepare the STR"` on `ALT-021`, L1 live `"What are the related accounts?"` on
  `ALT-006` (`verified`), and Agent Owner `Demonstration budget policy` banner in Chromium at
  `http://127.0.0.1:8002`; preserved mock workspace at `http://127.0.0.1:8001`.
- **Executive Agent Owner observability & final regression:** Added server-aggregated `summary` and
  `by_agent` breakdowns in `/api/investigation/telemetry` and `Stats`/table views in
  `AgentTelemetry` (no double-counting of `thinking_tokens` or `cached_tokens` subset; `actual_billed_usd`
  kept distinct from `estimated_micro`; date filters consistent across summary, agent table, and tasks).
  Final suite passed **97 backend tests**, **5 frontend tests**, production build, and desktop/mobile
  Chromium verification (`browser-smoke.mjs` + live Agent Owner screenshot inspection). Rate-limit
  headers do not constitute definitive proof of zero billing, and live evaluation remains subject to
  previously recorded Critic timeouts/flags and `json_validate_failed` limitations on `compact=False`.

## 1 December 2026 · Final Conversational AI Refactoring & Controlled Model Comparison

### Root causes diagnosed

1. **Unconstrained semantic verification (`ALT-001` regression):** `valid_grounded_prose` checked only
   that numeric tokens appeared somewhere in the cited evidence items. On `ALT-001`, raw UTC timestamps
   and separate scalar `Vendor observed activity` / `Fictional vendor threshold` rows caused
   `openai/gpt-oss-20b` to output an inverted comparison (`₹4,12,500.31 fell below ₹1,50,000.00`), drop
   the timezone label (`12:00 hrs`), and misstate the IST debit date (`23 Nov 2026` UTC instead of
   `24 Nov 2026, 01:30 IST`), which passed validation because `Critic` was skipped on 2-tool tasks.
2. **Tokenizer digit corruption on `₹`:** Sending Unicode `₹` + Indian grouping (`₹64,993.77`,
   `₹67,200.00`, `₹8,36,134.90`) caused `openai/gpt-oss-20b` to corrupt leading digits (`₹4,64,993.77`,
   `₹7,200.00`, `₹88,36,134.90`). Keeping ASCII `INR` in `safe_projection` while converting ISO timestamps
   to IST eliminated that digit corruption while `assemble_grounded_clauses` still renders `₹` in UI prose.
3. **Brittle routing & FTS5 keyword leakage:** Missing everyday terms in `WORDS`, `case_overview`
   hijacking `"unusual"` / `"issue"`, `"missing"` entering customer FTS5 search (`0` hits on
   `"grab the documents and summarise them if anything is missing"`), and `ledger` limiting historical
   comparisons to `VND-02` cash alerts caused multi-part, document-inventory, and non-cash historical
   requests to misroute.
4. **Provider schema & formatting friction:** `minItems`/`maxItems` in Groq strict schemas contributed
   to `json_validate_failed`; `history` omitted the private L1 rationale silently (causing QA/L2 Critic
   flags); and `_prose_blocks` rejected Markdown headings, spaced `[ E01 ]` markers, and trailing
   citation lines.

### Verification summary (local, controlled-provider, and live Groq)

| Suite / Check | Result |
|---|---|
| Backend regression suite (`.venv/bin/python -m pytest backend/tests/ -q`) | **102 passed** (including new semantic-regression, controlled-provider negative tests, multi-part routing, broad document+gap inventory, and all-5-rule historical comparisons) |
| Frontend unit suite (`npm --prefix frontend test`) | **5 passed** |
| Production build (`npm --prefix frontend run build`) | Passed (`tsc --noEmit && vite build`) |
| Chromium browser checks (`browser-smoke.mjs` & `conversation-history.mjs` on port `8000`) | Passed at `1440×900` and `390×844` (refresh, reauth, alert isolation, thread switching, server restart) |
| Offline oracle & legacy rebuild (`.local/refactor-rebuild-check-2026-12-01.json`) | **156/156** values and citations, **52/52** numeric checks, **12/12** Analyst & Critic, **6/6** Critic controls, `0` network calls |
| Controlled negative Groq provider tests (`ALT-001`) | Threshold reversal (`fell below`), UTC-vs-IST date mismatch (`23 Nov` vs `24 Nov`), missing timezone, swapped direction, false completeness (`no recorded gap`), false causality (`same funds` / `same counterparty`), `[E99]`, `SYN-A-001`, and prohibited disposition/STR advice all returned `fallback` (`validation_failure`); **0** incorrect material financial claims received `verified` status |

### Controlled model comparison (`openai/gpt-oss-20b` vs `openai/gpt-oss-120b`, 5 identical cases)

Evaluated on isolated databases under `.local/refactor-live-2026-12-01` using identical questions,
authorised evidence, and validation rules:

| Metric | `openai/gpt-oss-20b` (Baseline) | `openai/gpt-oss-120b` |
|---|---:|---:|
| Verified tasks | **3 / 5** (`ALT-001` historical NEFT, `ALT-002` income, `ALT-006` docs+missing) | **2 / 5** (`ALT-001` historical NEFT, `ALT-002` income) |
| Validation-rejected fallbacks | **2 / 5** (`ALT-001` 5-tool guidance, `ALT-021` L2 handover) | **3 / 5** (`ALT-001` guidance, `ALT-006` docs, `ALT-021` L2 handover) |
| Provider `400 json_validate_failed` / `429` | **0** / **0** | **0** / **0** |
| Model calls (`accepted` / `failed`) | **6** (`4` accepted, `2` failed) | **5** (`2` accepted, `3` failed) |
| Tokens (`in / out / thinking / total`) | `7,325 / 2,119 / 130 / 9,574` | `5,820 / 2,515 / 150 / 8,485` |
| Mean call latency | **966.3 ms** | **1,816.2 ms** |
| Estimated commercial-equivalent cost | **US$0.001228** (`$0.075/M in`, `$0.30/M out`) | **US$0.002475** (`$0.15/M in`, `$0.60/M out`) |
| Groq rate-limit headers | `1000` RPD / `8000` TPM | `1000` RPD / `8000` TPM |

**Model decision:** Retain **`openai/gpt-oss-20b`** as the baseline. It achieved higher verified
acceptance (`3/5` vs `2/5`) at roughly half the latency and half the estimated commercial cost.

### Post-edit live Groq `openai/gpt-oss-20b` verification (6 paced cases)

Run on an isolated database (`.local/refactor-live-2026-12-01/final-post-edit-20b.sqlite3`) after the
final code edit (`6` calls, `0` rate limits, `0` HTTP `400`s, `0` Critic flags, `1,133.0 ms` mean latency,
`6,516` input / `2,066` output / `154` thinking tokens, `US$0.001157` estimated):

- **`ALT-001` `"What is the main issue?"`** (`verified`): Accurately reported the `₹4,12,500.31` outbound NEFT debit on `24 Nov 2026, 01:30 IST` exceeding the `₹1,50,000.00` threshold by `₹2,62,500.31`, the `25-day` review window (`01 Nov 2026, 05:30 IST` to `26 Nov 2026, 05:30 IST`), the `₹4,30,000.20` incoming credit on `23 Nov 2026, 17:30 IST`, and explicit limitations on counterparty identity, same-funds movement, and pack-only gap scope.
- **`ALT-001` `"Is this consistent with the customer's income?"`** (`verified`): Reported `2` credits totalling `₹5,14,000.30` (`13.77×` declared `₹37,333.33/month`) and `1` debit of `₹4,12,500.31` (`11.05×`).
- **`ALT-002` `"Is this consistent with the customer's income?"`** (`verified`): Reported `₹4,85,000.00` cash deposits (`5.64×` `₹86,000.00/month`) without source corroboration.
- **Remaining limitations (honestly recorded):** On multi-source prose (`ALT-001` draft notes, `ALT-006` 5-PDF + missing-KYC inventory, `ALT-021` L2 handover + relationships), `openai/gpt-oss-20b` omitted inline `[E##]` citations on individual paragraphs or introduced ungrounded summary counts, triggering `validation_failure` (`3/6` tasks) and serving accurate, cited deterministic fallbacks. Earlier pre-final-edit live runs also confirmed `verified` responses on `ALT-004` (`What is the main issue?`, `QA` snapshot replay), `CCO` (`Show backlog ageing, throughput and QA findings`), `ALT-001` (`Is this unusual compared with earlier activity?`), and `ALT-006` (`Can you check the documents and tell me what is missing?`), while demonstrating that `openai/gpt-oss-20b` occasionally triggers `PROHIBITED_PROSE` (e.g. `"illicit"`) or `8000 TPM` rate limits under rapid consecutive bursts. Small synthetic evaluations do not establish production-grade accuracy.

## 1 December 2026 · Final release verification

The 2c16455 checkout passed 103 backend tests before release-only guardrail corrections, five frontend tests and the production build. Independent offline re-verification matched 156/156 evidence values and citations and 52/52 numerical checks. The offline rebuild had 12/12 Analyst and Critic acceptances and 6/6 correctly classified Critic controls. The earlier 360 controlled capability checks were reproduced in the backend suite.

Archived ALT-001 output was checked directly. A verified trigger response reported a ₹4,12,500.31 debit versus a ₹1,50,000.00 threshold, with an eight-hour posting interval and no established counterparty or same-funds attribution. Another result had the correct income ratios but inferred that transaction turnover was inconsistent with earnings. The release now rejects that unsupported conclusion. Rate-limit headers leave daily budgets in force. HTTP 429 and malformed JSON terminate synthesis without secondary-credential retry.

The archived six-task GPT OSS 20B pass contained three verified outputs and three validation fallbacks. It recorded six calls, 6,516 input, 2,066 output, 154 reasoning and 8,736 total tokens, including 1,024 reported cached input tokens. Mean latency was 1,133 ms and estimated commercial equivalent was USD 0.001157. Actual billing is unknown. No new live inference was dispatched for the release. Independent human AML validation and cloud acceptance are pending.

## 1 December 2026 · Cloud assessment verification

The initial cloud ledger contained two source-validated labels, three fallbacks and one deterministic STR scope response. Manual comparison with the underlying pack confirmed ALT-002's two cash credits totalled ₹4,85,000.00, above the ₹3,00,000.00 cash threshold by ₹1,85,000.00. ALT-001's arithmetic was grounded but its answer incorrectly attributed the alert to an income-comparison rule. The case's actual VND-01 rule compares outbound value against its threshold. The assessment release now keeps both trigger and comparison evidence for that multi-part request and rejects that unsupported attribution. The historical record remains available. A verified label alone is insufficient for live accuracy.

Document/gap and investigation-guidance requests fell back after application validation. The L2 handover explanation attempt fell back after provider HTTP 400. The STR request returned a deterministic scope boundary and no disposition. Five of six requests reported usage. Their totals were 6,732 input, 1,700 output, 130 reasoning and 8,562 known total tokens. One request reported 256 cached input tokens. Mean request latency across the six attempts was 874 ms. Reported usage implied a USD 0.001057 commercial-equivalent estimate, and one failed call had unknown expenditure. Actual billed cost is unknown. No new live requests were made during access and persistence acceptance.

The initial password-gated assessment image passed 104 backend tests, five frontend tests, production build, redacted secret scanning, dependency audits, configured Trivy scan, and private image publication. The independent offline oracle previously reproduced 156/156 evidence values and citations and 52/52 numeric checks. The public browser verified all nine categories, 11 Quick Demo identities and sign-out. All six retained cloud turns survived container replacement, along with the mounted SQLite data and 222 protected PDFs. Independent human AML validation is pending.

The subsequent opt-in public release passed the same regression and image checks. The hosted runner and fresh Chromium verified direct HTTPS and application session controls. The public rollout preserved the six historical cloud turns and the original provider call ledger. No new model calls were made in this rollout. These checks establish delivery and access behaviour.

[Initial assessment CI](https://github.com/zeel-doshi/harbourline-aml-copilot/actions/runs/46662896152) · [Public assessment CI](https://github.com/zeel-doshi/harbourline-aml-copilot/actions/runs/46666364094) · [Deployment and snapshot verification](../docs/DEPLOYMENT.md)
