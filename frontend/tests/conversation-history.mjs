import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {mkdir,mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {chromium} from "playwright";

const root = fileURLToPath(new URL("../../",import.meta.url));
const tmp = await mkdtemp(join(tmpdir(),"harbourline-history-"));
const shots = process.env.HARBOURLINE_BROWSER_SCREENSHOTS || join(root,".local","copilot-persistence-checks");
const port = process.env.HARBOURLINE_BROWSER_PORT ?? "8000";
if (!["8000","8001"].includes(port)) throw new Error("Use port 8000 or 8001 for mock acceptance.");
const origin = `http://127.0.0.1:${port}`;
const python=process.env.HARBOURLINE_BROWSER_PYTHON || join(root,".venv","bin","python");
let server, browser;
async function start() {
  server=spawn(python,["-m","backend.app","--port",port,"--db",join(tmp,"history.sqlite3")],{
    cwd:root,env:{...process.env,HARBOURLINE_ENV:"local-synthetic",DEMO_MODE:"true",HARBOURLINE_AI_MODE:"mock"},
    stdio:["ignore","ignore","inherit"]});
  for(let n=0;n<75;n++){
    if (server.exitCode!==null) throw Error("history server failed");
    if ((await fetch(origin+"/api/health").catch(()=>null))?.ok) return;
    await new Promise(r=>setTimeout(r,100));
  }
  throw Error("history server startup timed out");
}
async function stop() {
  if (server?.exitCode===null) {
    const ended=once(server,"exit");
    server.kill("SIGTERM");
    await ended;
  }
}
const login=async(page,name)=>{
  await page.goto(origin+"/login");
  await page.getByRole("button",{name:new RegExp(name)}).click();
  await page.getByRole("button",{name:"Sign out",exact:true}).waitFor();
};
const open=async(page,id)=>{
  await page.getByRole("button",{name:"Assigned alerts",exact:true}).click();
  await page.getByRole("button",{name:id,exact:true}).click();
  await page.getByRole("heading",{name:new RegExp(id)}).waitFor();
};
const ask=async(page,question)=>{
  await page.getByLabel("Ask about this workspace").fill(question);
  const reply=page.waitForResponse(r=>r.url()===origin+"/api/investigation/ask"&&r.request().method()==="POST");
  await page.getByRole("button",{name:"Send question"}).click();
  const res=await reply;
  assert.equal(res.status(),200);
  return res.json();
};
try {
  await mkdir(shots,{recursive:true});
  await start();
  browser=await chromium.launch({channel:"chromium",chromiumSandbox:true});
  let context=await browser.newContext({viewport:{width:1440,height:900}});
  let page=await context.newPage();
  await login(page,"Mira Sen");
  await open(page,"ALT-004");
  const first=await ask(page,"What is the issue?");
  const explanation=page.locator(".chat-prose").getByText(/prolonged period of inactivity/).first();
  await explanation.waitFor();
  assert.equal(await page.locator(".chat-limitation").filter({hasText:"KYC sources disagree"}).count(),1);
  await page.screenshot({path:join(shots,"01-dormancy-response.png")});
  const guidance=await ask(page,"What should I do now?");
  assert.equal(guidance.thread,first.thread);
  assert.deepEqual(guidance.tools,["gaps","policies"]);
  const latest=page.locator(".chat-turn").last();
  assert.match(await latest.innerText(),/Start by checking this case evidence gap: KYC sources disagree/);
  assert.doesNotMatch(await latest.innerText(),/220 days/);
  await latest.getByRole("button",{name:/POL-01.*p\.1/}).first().click();
  await page.getByRole("heading",{name:"AML Investigation SOP",exact:true}).waitFor();
  await page.screenshot({path:join(shots,"04-contextual-guidance.png")});
  await page.keyboard.press("Escape");
  await ask(page,"Summarise the KYC documents");
  await page.getByRole("heading",{name:"Summarise the KYC documents",exact:true}).waitFor();
  await page.reload();
  await open(page,"ALT-004");
  await page.getByRole("heading",{name:"Summarise the KYC documents",exact:true}).waitFor();
  assert.equal(await page.getByLabel("Private conversations").inputValue(),first.thread);
  await page.getByRole("button",{name:"Sign out",exact:true}).click();
  await login(page,"Mira Sen");
  await open(page,"ALT-004");
  await page.getByRole("heading",{name:"What is the issue?",exact:true}).waitFor();
  const recalled=await ask(page,"Show me the document you mentioned");
  assert.equal(recalled.thread,first.thread);
  assert.ok(recalled.items.some(x=>x.document?.id.startsWith("DOC-004-KYC")));
  await open(page,"ALT-002");
  await page.getByText("Ask a question about the evidence available in this workspace.").waitFor();
  assert.equal(await page.getByRole("heading",{name:"What is the issue?",exact:true}).count(),0);
  await open(page,"ALT-004");
  await page.getByRole("heading",{name:"Show me the document you mentioned",exact:true}).waitFor();
  assert.equal(await page.getByLabel("Private conversations").inputValue(),first.thread);
  await page.getByRole("button",{name:"New conversation",exact:true}).click();
  const next=await ask(page,"What happened here?");
  assert.notEqual(next.thread,first.thread);
  await page.getByLabel("Private conversations").selectOption(first.thread);
  await page.getByRole("heading",{name:"What is the issue?",exact:true}).waitFor();
  await page.screenshot({path:join(shots,"02-restored-thread.png")});
  await browser.close();
  await stop();
  await start();
  browser=await chromium.launch({channel:"chromium",chromiumSandbox:true});
  context=await browser.newContext({viewport:{width:390,height:844}});
  page=await context.newPage();
  await login(page,"Mira Sen");
  await open(page,"ALT-004");
  await page.getByRole("button",{name:"Copilot",exact:true}).click();
  await page.getByRole("heading",{name:"What happened here?",exact:true}).waitFor();
  assert.equal(await page.getByLabel("Private conversations").inputValue(),next.thread);
  await page.getByLabel("Private conversations").selectOption(first.thread);
  await page.getByRole("heading",{name:"What is the issue?",exact:true}).waitFor();
  await page.screenshot({path:join(shots,"03-mobile-after-restart.png")});
  await page.getByRole("button",{name:"Sign out",exact:true}).click();
  await login(page,"Priya Raman");
  const invalid=await context.request.get(`${origin}/api/investigation/history?alert=ALT-004&thread=${first.thread}`);
  assert.equal(invalid.status(),404);
  console.log("Conversation history passed: refresh, reauthentication, alert isolation, new/earlier conversation, browser closure, server restart and other employee denial.");
} finally {
  if (browser) await browser.close();
  await stop();
  await rm(tmp,{recursive:true,force:true});
}
