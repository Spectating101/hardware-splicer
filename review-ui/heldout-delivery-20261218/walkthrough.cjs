const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const base = process.env.REVIEW_BASE || "http://127.0.0.1:8897";
const out = process.env.REVIEW_OUT;
const receipts = [];
(async () => {
  const api = await fetch(base+"/v1/bench/jobs");
  assert.equal(api.status,200);
  const listing = await api.json();
  assert(listing.heldout_jobs.some(j=>j.name==="tea-drying-cabinet"));
  assert(listing.heldout_jobs.some(j=>j.name==="rice-field-water-sampler"));
  const browser = await chromium.launch({headless:true});
  try {
    for (const [label,width,height] of [["desktop",1440,1000],["phone",390,844]]) {
      const page = await browser.newPage({viewport:{width,height},deviceScaleFactor:1,reducedMotion:"reduce"});
      const errors=[], archiveResponses=[], mutations=[];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("response",res=>{if(res.url().includes("/v1/bench/heldout-jobs/"))archiveResponses.push({url:res.url().replace(base,""),status:res.status()});});
      page.on("request",req=>{
        if(req.method()!=="GET" && (req.url().includes("/v1/bench/heldout-jobs/") || req.url().includes("/v1/bench/agent/") || req.url().includes("/v1/projects/")))mutations.push({method:req.method(),url:req.url()});
      });
      await page.goto(base+"/?tab=jobs&heldout=tea-drying-cabinet");
      const view=page.getByTestId("heldout-delivery-view");
      const timeline=view.getByRole("group",{name:"Choose recorded round"});
      await timeline.waitFor({timeout:30000});
      await page.evaluate(()=>document.fonts.ready);
      await timeline.getByRole("button",{name:/Round 4/}).click();
      assert.equal(await timeline.getByRole("button",{name:/Round 4/}).getAttribute("aria-pressed"),"true");
      const scenarios=view.getByRole("list",{name:"Recorded firmware scenarios"});
      assert.equal(await scenarios.getByText("pass",{exact:true}).count(),4);
      assert.equal(await view.getByRole("region",{name:"Recorded failures"}).getByText(/min wall 0.0 mm/).count(),1);
      assert.equal(await view.getByText("No judge result recorded in this round.").count(),1);
      const snap=async(name)=>page.screenshot({path:path.join(out,label+"-"+name+".png"),animations:"disabled"});
      await view.locator(".wb-job-head").scrollIntoViewIfNeeded();
      await snap("dryer-history");
      if(label==="phone"){
        await view.getByRole("region",{name:"Delivery scenarios"}).scrollIntoViewIfNeeded();
        await snap("dryer-scenarios");
      }
      await view.getByRole("region",{name:"Recorded failures"}).scrollIntoViewIfNeeded();
      await snap("dryer-failures");
      await view.getByLabel("Held-out job").selectOption("rice-field-water-sampler");
      await view.getByRole("heading",{name:/rice.field.*sampler/i}).waitFor();
      await view.getByRole("group",{name:"Choose recorded round"}).waitFor();
      assert.equal(await view.getByRole("list",{name:"Recorded firmware scenarios"}).getByText("pass",{exact:true}).count(),5);
      assert.equal(await view.getByText("9 items reviewed · 0 recorded objections").count(),1);
      assert.equal(await view.getByText(/Per-judge results not recorded/).count(),1);
      await view.locator(".wb-job-head").scrollIntoViewIfNeeded();
      await snap("sampler-history");
      if(label==="phone"){
        await view.getByRole("region",{name:"Delivery scenarios"}).scrollIntoViewIfNeeded();
        await snap("sampler-scenarios");
      }
      await view.getByRole("region",{name:"Independent salvage review"}).scrollIntoViewIfNeeded();
      await snap("sampler-review");
      assert.equal(mutations.length,0,JSON.stringify(mutations));
      assert.equal(errors.length,0,JSON.stringify(errors));
      assert.equal(archiveResponses.filter(r=>r.status===200).length,2,JSON.stringify(archiveResponses));
      const overflow=await view.evaluate(el=>({scrollWidth:el.scrollWidth,clientWidth:el.clientWidth}));
      assert(overflow.scrollWidth<=overflow.clientWidth+1,JSON.stringify(overflow));
      receipts.push({viewport:[width,height],archiveResponses,mutations,pageErrors:errors,overflow});
      await page.close();
    }
  } finally {await browser.close();}
  fs.writeFileSync(path.join(out,"browser-receipt.json"),JSON.stringify(receipts,null,2)+"\n");
  console.log(JSON.stringify(receipts,null,2));
})().catch(error=>{console.error(error);process.exitCode=1;});
