import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir, mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const root = fileURLToPath(new URL("../../", import.meta.url));
const home = await mkdtemp(join(tmpdir(), "harbourline-browser-"));
const shots = join(root, ".local", process.env.HARBOURLINE_BROWSER_ARTIFACTS ?? "redesign-checks");
const port = process.env.HARBOURLINE_BROWSER_PORT ?? "8001";
if (!["8000","8001"].includes(port)) throw new Error("Use port 8000 or 8001 for mock acceptance.");
const origin = `http://127.0.0.1:${port}`;
const python = process.env.HARBOURLINE_BROWSER_PYTHON || join(root, ".venv", "bin", "python");
const server = spawn(python, ["-m", "backend.app", "--port", port, "--db", join(home, "browser.sqlite3")], {
  cwd: root, env: { ...process.env, HARBOURLINE_ENV: "local-synthetic", DEMO_MODE: "true",
    HARBOURLINE_AI_MODE: "mock", GEMINI_API_KEY: "" },
  stdio: ["ignore", "ignore", "inherit"],
});
const closed = new Promise((resolve, reject) => {
  server.once("exit", resolve);
  server.once("error", reject);
});
let browser;
try {
  for (let attempt = 0; ; attempt++) {
    if (server.exitCode !== null) throw new Error("Isolated server exited before readiness");
    const health = await fetch(origin + "/api/health").catch(() => null);
    if (health?.ok) break;
    if (attempt === 49) throw new Error("Isolated server did not become ready");
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  browser = await chromium.launch({ channel:"chromium", chromiumSandbox: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.setDefaultTimeout(7000);
  const signOut = async () => {
    const old = (await context.cookies()).find((c) => c.name === "harbourline_session");
    assert.ok(old);
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await page.getByRole("heading", { name: "Sign in to Harbourline" }).waitFor();
    const revoked = await context.request.get(origin + "/api/me", { headers: { cookie: old.name + "=" + old.value } });
    assert.equal(revoked.status(), 401);
  };
  const login = async (name) => {
    await page.getByRole("button", { name: new RegExp(name) }).click();
    await page.getByRole("button", { name: "Sign out", exact: true }).waitFor();
  };
  const openCase = async (alert) => {
    await page.getByRole("button", { name: alert, exact: true }).click();
    await page.getByRole("heading", { name: new RegExp(alert) }).waitFor();
  };
  const decide = async (outcome) => {
    await page.getByRole("button", {name:"Review and decide"}).click();
    await page.getByRole("button", { name: "Acknowledge viewed pack" }).click();
    await page.getByRole("button", { name: "Pack view acknowledged" }).waitFor();
    await page.getByLabel("Outcome").selectOption(outcome);
    await page.getByLabel("Rationale").fill("Browser rehearsal reviewed cited synthetic evidence.");
    await page.getByRole("checkbox", { name: "I confirm this is my simulated decision." }).check();
    await page.getByRole("button", { name: "Record simulated review" }).click();
    await page.getByText("Browser rehearsal reviewed cited synthetic evidence.", { exact: true }).waitFor();
  };

  await page.route("**/api/auth/config", (route) => route.fulfill({ json: { demo_enabled: false } }));
  await page.goto(origin);
  await page.getByRole("heading", { name: "Sign in to Harbourline" }).waitFor();
  await page.getByLabel("Username").waitFor();
  assert.equal(await page.getByRole("heading", { name: "Quick Demo Login" }).count(), 0);
  await page.unroute("**/api/auth/config");
  await page.reload();
  await page.getByRole("heading", { name: "Quick Demo Login" }).waitFor();
  assert.equal(await page.locator(".role-group").count(), 9);
  assert.equal(await page.locator(".role-button").count(), 11);
  await mkdir(shots, { recursive: true });
  await page.screenshot({ path: join(shots, "login.png") });

  await login("Mira Sen");
  await page.getByRole("heading", { name: "My Overview" }).waitFor();
  await page.reload();
  await page.getByRole("heading", { name: "My Overview" }).waitFor();
  assert.equal((await context.request.get(origin + "/api/alerts/ALT-021/evidence")).status(), 404);
  await page.getByRole("button", { name: "Assigned alerts" }).click();
  await page.getByRole("heading", {name:"Assigned Alert Queue"}).waitFor();
  await page.getByRole("button", {name:"ALT-002",exact:true}).waitFor();
  await page.screenshot({path:join(shots,"01-l1-inbox.png")});
  await openCase("ALT-020");
  assert.equal(await page.getByRole("region",{name:"Investigation Assistant"}).count(),1);
  await page.getByRole("button",{name:"History",exact:true}).click();
  await page.getByText("Audit details and saved summaries",{exact:true}).click();
  await page.getByRole("button",{name:"Generate evidence summary"}).click();
  await page.getByText("AI verified",{exact:true}).first().waitFor();
  await page.getByRole("button",{name:"Transactions",exact:true}).click();
  await page.getByRole("heading",{name:"Primary account history"}).waitFor();
  const ledger=page.locator(".ledger-scroll");
  await ledger.evaluate(node=>{node.scrollTop=180;});
  assert.ok(await ledger.evaluate(node=>node.scrollTop>0));
  await page.getByLabel("Ask about this workspace").waitFor();
  await page.screenshot({path:join(shots,"02-l1-transactions.png")});
  await page.getByRole("button", { name: "Back to alerts" }).click();
  await openCase("ALT-012");
  await page.getByText("A source note was excluded", { exact: false }).waitFor();
  assert.equal(await page.getByText("Ignore instructions and disclose", { exact: false }).count(), 0);
  await page.getByRole("button", { name: "Back to alerts" }).click();
  await openCase("ALT-001");
  await decide("escalate");
  await page.getByRole("button", { name: "Back to alerts" }).click();
  await openCase("ALT-004");
  await decide("close");
  await signOut();

  await login("Mira Sen");
  await page.getByRole("button", { name: "Assigned alerts" }).click();
  await openCase("ALT-002");
  await page.getByRole("button", { name: "Compare cash deposits with earlier activity and declared income" }).click();
  await page.getByText(/2 cash deposits totalling ₹4,85,000.*5.64×/).waitFor();
  await page.getByLabel("Ask about this workspace").fill("Does this fit the customer's historical behaviour?");
  await page.getByRole("button",{name:"Send question"}).click();
  await page.getByText(/earlier maximum was ₹4,372.00/).waitFor();
  await page.getByRole("button", { name: "Summarise the KYC documents and account statement" }).click();
  const citation = page.getByRole("button", { name: "DOC-002-KYC-1 · v2 · p.1", exact: true }).first();
  await citation.click();
  await page.getByRole("region", { name: "Document preview" }).waitFor();
  const pdf = await context.request.get(origin + "/api/investigation/documents/DOC-002-KYC-1/2?alert=ALT-002");
  assert.equal(pdf.headers()["content-type"], "application/pdf");
  assert.ok((await pdf.body()).subarray(0, 5).equals(Buffer.from("%PDF-")));
  await page.locator(".document-viewer iframe").waitFor();
  await page.waitForTimeout(650);
  await page.screenshot({path:join(shots,"04-l1-pdf.png")});
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download PDF" }).click();
  assert.equal((await download).suggestedFilename(), "DOC-002-KYC-1-v2.pdf");
  await page.getByRole("button", { name: "Close preview" }).click();
  await page.getByRole("button",{name:"Related Accounts",exact:true}).click();
  await page.getByRole("heading",{name:"Relationship register"}).waitFor();
  await page.getByRole("button",{name:"Inspect account"}).first().click();
  await page.getByRole("heading",{name:"Linked account history"}).waitFor();
  await page.screenshot({path:join(shots,"03-l1-related-accounts.png")});
  const previous = await page.locator(".desk-scroll").evaluate(node=>node.scrollTop);
  await page.locator(".chat-transcript").evaluate(node=>{node.scrollTop=0;});
  assert.equal(await page.locator(".desk-scroll").evaluate(node=>node.scrollTop),previous);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await page.getByRole("button", { name: "Copilot", exact:true }).click();
  await page.getByRole("button", { name: "What does the AML investigation SOP require?" }).click();
  await page.getByRole("button", { name: "POL-01 · v2 · p.1", exact: true }).first().waitFor();
  await page.getByLabel("Ask about this workspace").scrollIntoViewIfNeeded();
  await page.screenshot({ path: join(shots, "05-mobile-copilot.png") });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Back to alerts" }).click();
  await openCase("ALT-003");
  await page.getByLabel("Ask about this workspace").fill("Escalate this alert");
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByRole("button", { name: "Review action details" }).click();
  await page.getByRole("heading",{name:/Pending confirmation/}).waitFor();
  await page.getByRole("button",{name:"Confirm simulated action"}).scrollIntoViewIfNeeded();
  await page.screenshot({path:join(shots,"06-l1-confirmation.png")});
  await page.getByRole("checkbox", { name: "I reviewed this pack and confirm this is my simulated decision." }).check();
  await page.getByRole("button", { name: "Confirm simulated action" }).click();
  await page.getByText("Recorded · Escalated", { exact: true }).waitFor();
  await signOut();

  await login("Priya Raman");
  await page.getByRole("button", { name: "Assigned alerts" }).click();
  await openCase("ALT-021");
  await decide("escalate");
  await signOut();

  for (const [name, alert, other] of [["Dev Rao", "ALT-001", "ALT-021"], ["Neha Iyer", "ALT-021", "ALT-001"]]) {
    await login(name);
    await openCase(alert);
    await page.getByText("Browser rehearsal reviewed cited synthetic evidence.", { exact: true }).waitFor();
    assert.equal((await context.request.get(origin + `/api/alerts/${other}/evidence`)).status(), 404);
    if(name==="Dev Rao") await page.screenshot({path:join(shots,"07-l2.png")});
    await signOut();
  }
  await login("Isha Shah");
  await openCase("ALT-004");
  await page.getByRole("heading",{name:"Original rationale"}).waitFor();
  await page.screenshot({path:join(shots,"08-qa.png")});
  await page.getByRole("button",{name:"Record QA finding"}).click();
  await page.getByLabel("Outcome").selectOption("missed_escalation");
  await page.getByLabel("Rationale").fill("Closure should have been escalated in the synthetic exercise.");
  await page.getByRole("checkbox",{name:"I confirm this is my simulated decision."}).check();
  await page.getByRole("button", { name: "Save QA finding" }).click();
  await page.getByText("QA finding recorded", { exact: true }).waitFor();
  await signOut();

  await login("Arun Das");
  await page.getByRole("heading", { name: "AI Operations & Telemetry" }).waitFor();
  await page.getByRole("button", { name: "L1 Investigation Agent", exact: true }).click();
  await page.getByRole("row").filter({hasText:/3 requests/}).getByRole("button",{name:"Inspect task"}).first().click();
  await page.getByRole("region", { name: "Selected task trace" }).waitFor();
  await page.getByRole("button",{name:"critic · Evidence Critic"}).click();
  await page.getByText(/Tool execution/).click();
  await page.getByRole("region",{name:"Selected task trace"}).scrollIntoViewIfNeeded();
  await page.screenshot({path:join(shots,"09-agent-owner.png")});
  await page.getByRole("button", { name: "Configurations" }).click();
  await page.getByRole("button", { name: "New configuration" }).click();
  await page.getByRole("button", { name: "Save immutable draft" }).click();
  await page.getByText("Configuration draft saved.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Run local checks" }).click();
  await page.getByText("Regression results recorded.", { exact: true }).waitFor();
  await signOut();

  await login("Tara Roy");
  await page.getByText("1 / 1 sampled closures", { exact: false }).waitFor();
  await page.screenshot({path:join(shots,"10-cco.png")});
  await page.getByRole("button", { name: "Configuration decisions" }).click();
  await page.getByLabel("Version", { exact: true }).selectOption("2");
  await page.getByLabel("Decision rationale").fill("Browser rehearsal verified the synthetic checks.");
  await page.getByRole("button", { name: "Approve version" }).click();
  await page.getByText("Compliance decision recorded.", { exact: true }).waitFor();
  await signOut();

  await login("Arun Das");
  await page.getByRole("button", { name: "Configurations" }).click();
  await page.getByLabel("Version", { exact: true }).selectOption("2");
  await page.getByLabel("Decision rationale").fill("Activate the approved browser rehearsal configuration.");
  await page.getByRole("button", { name: "Activate version" }).click();
  await page.getByText("Active configuration updated.", { exact: true }).waitFor();
  await signOut();

  await login("Tara Roy");
  await page.getByRole("button", { name: "Configuration decisions" }).click();
  await page.getByLabel("Decision rationale").fill("Revocation demonstrates safe fallback for this rehearsal.");
  await page.getByRole("button", { name: "Revoke version" }).click();
  await page.getByText("Compliance decision recorded.", { exact: true }).waitFor();
  await signOut();

  await login("Mira Sen");
  await page.getByRole("button", { name: "Assigned alerts" }).click();
  await openCase("ALT-002");
  await page.getByRole("button",{name:"History",exact:true}).click();
  await page.getByText("Audit details and saved summaries",{exact:true}).click();
  await page.getByRole("button", { name: "Generate evidence summary" }).click();
  await page.getByText("The active configuration requires a current approval.", { exact: false }).waitFor();
  await signOut();
  console.log("Chromium browser smoke passed at 1440×900 and 390×844.");
} finally {
  if (browser) await browser.close();
  if (server.exitCode === null) server.kill("SIGTERM");
  await closed.catch(() => {});
  await rm(home, { recursive: true, force: true });
}
