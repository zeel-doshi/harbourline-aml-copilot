import assert from "node:assert/strict";
import {chromium} from "playwright";

const scenarios = [
  ["Mira Sen","l1","ALT-002",10], ["Dev Rao","l2","ALT-003",4],
  ["Isha Shah","qa","ALT-006",6], ["Tara Roy","cco",null,0], ["Arun Das","owner",null,0],
];
const browser = await chromium.launch({channel:"chromium",chromiumSandbox:true});
try {
  for (const port of [8002,8001]) {
    const origin = `http://127.0.0.1:${port}`;
    for (const [name,role,alert,count] of scenarios) {
      const context = await browser.newContext({viewport:{width:1440,height:900}});
      const page = await context.newPage();
      page.setDefaultTimeout(7000);
      await page.goto(origin+"/login");
      await page.getByRole("button",{name:new RegExp(name)}).click();
      await page.getByRole("button",{name:"Sign out",exact:true}).waitFor();
      const employee = await (await context.request.get(origin+"/api/me")).json();
      assert.equal(employee.role_code,role);
      assert.equal(employee.ai_mode,port===8002?"live":"mock");
      if (port===8002) {
        assert.equal(employee.assistant_provider,"Groq");
        assert.equal(employee.assistant_model,"openai/gpt-oss-20b");
        assert.equal(employee.gemini_configured,false);
      }
      if (alert) {
        if (role==="l1") await page.getByRole("button",{name:"Assigned alerts",exact:true}).click();
        const queue = await (await context.request.get(origin+"/api/alerts")).json();
        assert.equal(role==="l1" ? queue.filter(row=>row.status==="assigned").length : queue.length,count);
        if (role==="qa") assert.equal(queue.filter(row=>row.qa_status==="qa_pending").length,4);
        await page.getByRole("button",{name:alert,exact:true}).click();
        await page.getByRole("heading",{name:new RegExp(alert)}).waitFor();
      } else {
        const heading = role==="owner" ? "AI Operations & Telemetry" : "Operational Oversight";
        await page.getByRole("heading",{name:heading}).first().waitFor();
      }
      const history = origin+"/api/investigation/history"+(alert ? "?alert="+alert : "");
      assert.deepEqual(await (await context.request.get(history)).json(),[]);
      await page.getByRole("button",{name:"Sign out",exact:true}).click();
      await page.getByRole("heading",{name:"Sign in to Harbourline"}).waitFor();
      await context.close();
      console.log(port,role,"quick login and workspace verified");
    }
  }
} finally {
  await browser.close();
}
