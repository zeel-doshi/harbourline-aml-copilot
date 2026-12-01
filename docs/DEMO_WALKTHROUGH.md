# Harbourline browser walkthrough

Start an isolated database with mock AI and explicit local demo access using the [README](../README.md). Select a new database filename for a fresh run.

1. Open the login page. Verify manual sign-in appears above the nine Quick Demo groups. Select North L1 explicitly. Open **Assigned alerts** and check the 20-alert scope.
2. On **ALT-020**, read the vendor reason, open a citation, and generate the mock summary. Scroll the queue, evidence and assistant independently on desktop. At a narrow viewport switch between evidence and AI with the panel tabs. Inspect **ALT-004** for side-by-side KYC discrepancies and **ALT-010** for cutoff exclusions and unknown totals.
3. Open **ALT-001**. Acknowledge the pack, enter a rationale, confirm and simulate escalation. Sign out. Replay it as North L2. Repeat with **ALT-021** as South L1 and South L2. An L2 identity must be denied the other team's case.
4. Close **ALT-004** as North L1. As QA, replay its exact pack and record **Closure should have escalated**. Compliance should see one miss out of one sampled closure. The saved closure stays closed.
5. As Owner, inspect mock telemetry, then create a draft using vetted choices and run local checks. As Compliance, approve the exact evaluation. Return to Owner to activate. Revoke the approval through Compliance and check fallback availability on an unreviewed alert.
6. Review redacted oversight projections, expand pack provenance and audit history, then sign out. Change roles through the login screen after sign-out.

## Conversational rehearsal

Start with Quick Demo Login and mock inference on a separate database. Narrate mock mode explicitly.

1. Sign in as **North L1 · Mira Sen**. Open ALT-002 and choose **Open Investigation Assistant**.
   Ask why the alert triggered. Ask for recent cash deposits compared with historical activity and
   declared income. Confirm two qualifying cash postings and INR 485,000 against the fictional
   INR 300,000 threshold.
2. Ask to summarise KYC and the account statement. Follow a page citation and download the PDF.
   Open the SOP through a policy question. Ask about evidence gaps and draft notes. ALT-004 shows
   conflicting KYC, ALT-005 shows stale KYC, and ALT-006 has no valid KYC report.
3. Ask **Escalate this alert**. Review the exact pack and destination, edit the rationale, then
   confirm as the human decision-maker.
4. Sign in as **North L2 · Dev Rao**. Open the escalation and ask for the L1 rationale, reviewed
   pack and source-of-funds declaration.
5. To rehearse QA on an empty database, record a human review of ALT-004 as North L1 first.
   Sign in as **QA · Isha Shah**, open ALT-004 and ask to replay the reviewed snapshot.
   Ask **Prepare a QA finding for coaching** and confirm the draft after reviewing it.
6. Use **Operations Copilot** as CCO for simulated ageing and conditional capacity. Use **AI
   Operations → Agent drill-down** as Owner to choose L1, L2 or QA, open a task and inspect calls,
   tools and actions. Mock requests and unknown live costs are labelled separately.

## Redesigned walkthrough

Open ALT-002 as Mira Sen. Verify the alert trigger in **Overview**, filter the supplementary
transactions in **Transactions**, open a cited KYC PDF, then select **Related Accounts**. Inspect the
permitted linked account and expand **Observed internal fund movements**. Show the restricted
relationship metadata and the separate external totals. Ask the persistent Copilot to compare cash
deposits with declared income or summarise KYC and the account statement. The composer remains
available while evidence scrolls. Use **Review and decide** or confirm a prepared action. The L2
workspace leads with the saved rationale. QA compares original rationale and the exact reviewed
evidence side by side.

## Release rehearsal

Use the current loopback refactor on port 8000 and the isolated mock on 8001. For a reliable presentation, use the preserved ALT-001 threshold example, ALT-002 cash comparison, ALT-004 dormancy and KYC, ALT-006 authorised documents and restricted related-account details, and ALT-021 L2 replay. Finish with QA, CCO and Agent Owner. Verify labels, citations and human confirmation before advancing. Cloud access and actual external billing remain unverified. [Deployment status](DEPLOYMENT.md)
