// Run with Node, Playwright and Chromium from the repository root.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
  try {
    const page = await browser.newPage({viewport:{width:375,height:720}});
    page.setDefaultTimeout(2500);
    await page.route("https://example.test/**", route => route.fulfill({
      contentType:"text/html",body:"<style>body{background:#091831;font:16px Arial}</style>"
    }));
    await page.route("https://example.test/avatar.svg", route => route.fulfill({
      contentType:"image/svg+xml",body:'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle cx="16" cy="16" r="15" fill="teal"/></svg>'
    }));
    await page.goto("https://example.test/");
    await page.addScriptTag({path:"custom_components/health_sync/health-sync-card.js"});
    await page.evaluate(() => {
      const card = document.createElement("health-sync-card");
      card.setConfig({entry_id:"alpha"});
      document.body.append(card);
      window.sent = [];
      card.hass = {user:{id:"a"},language:"it",states:{
        "person.beta":{attributes:{friendly_name:"Bianca",entity_picture:"/avatar.svg",user_id:"b"}}
      },callApi: async (method,url,data) => {
        if(method==="POST") return window.sent.push(data);
        if(url.endsWith("history")) return {owner:true,records:[]};
        return {people:{"person.beta":"b","person.chiara":"c"},shares:{b:["steps"]},metrics:["steps","heart_rate"]};
      }};
    });
    const click = name => page.getByRole("button",{name,exact:true}).click();
    await click("Famiglia");
    const rows = page.locator(".contact");
    assert.match(await rows.first().innerText(),/Bianca.*Attiva · Passi/s);
    assert.match(await rows.last().innerText(),/Chiara/);
    await rows.first().locator("img").evaluate(img=>img.decode());
    assert.equal(await rows.last().locator("span").innerText(),"C");
    await rows.last().click();
    assert(await page.getByText("Salva").isDisabled());
    await page.getByText("Frequenza cardiaca").click();
    page.once("dialog", d=>d.dismiss());
    await click("Salva");
    assert.deepEqual(await page.evaluate(()=>sent),[]);
    page.on("dialog", d=>d.accept());
    await click("Salva");
    assert.match(await rows.last().innerText(),/Attiva · Frequenza cardiaca/);
    await rows.first().click();
    await click("Revoca");
    assert.match(await rows.first().innerText(),/Nessuna condivisione/);
    assert.deepEqual(await page.evaluate(()=>sent),[{user:"c",metrics:["heart_rate"]},{user:"b",metrics:[]}]);
    await click("Chiudi");
    console.log("PASS Family UI");
  } finally {await browser.close();}
})();
