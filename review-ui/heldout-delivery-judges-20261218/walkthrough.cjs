const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const base = process.env.REVIEW_BASE || "http://127.0.0.1:8898";
const out = process.env.REVIEW_OUT;
const receipts = [];
(async () => {
  const listing = await (await fetch(base + "/v1/bench/jobs")).json();
  for (const slug of ["tea-drying-cabinet","rice-field-water-sampler","orchid-greenhouse-mister","coffee-sample-cooler"])
    assert(listing.heldout_jobs.some(j=>j.name===slug));
  const browser = await chromium.launch({headless:true});
  try {
    for (const [label,width,height] of [["desktop",1440,1000],["phone",390,844]]) {
      const page = await browser.newPage({viewport:{width,height},deviceScaleFactor:1,reducedMotion:"reduce"});
      const errors=[], archiveResponses=[], mutations=[], snapshots=[];
      page.on("pageerror",error=>errors.push(error.message));
      page.on("response",res=>{if(res.url().includes("/v1/bench/heldout-jobs/"))archiveResponses.push({url:res.url().replace(base,""),status:res.status()});});
      page.on("request",req=>{
        if(req.method()!=="GET" && (req.url().includes("/v1/bench/heldout-jobs/") || req.url().includes("/v1/bench/agent/") || req.url().includes("/v1/projects/")))mutations.push({method:req.method(),url:req.url()});
      });
      const view=page.getByTestId("heldout-delivery-view");
      const timeline=view.getByRole("group",{name:"Choose recorded round"});
      const scenarios=view.getByRole("list",{name:"Recorded firmware scenarios"});
      const review=view.getByRole("region",{name:"Independent salvage review"});
      const snap=async(name,locator)=>{
        await locator.evaluate(el=>el.scrollIntoView({block:"start",behavior:"instant"}));
        await page.evaluate(()=>document.fonts.ready);
        await page.screenshot({path:path.join(out,label+"-"+name+".png"),animations:"disabled"});
        snapshots.push(label+"-"+name+".png");
      };
      const selectRound=async(n)=>{
        await timeline.waitFor({timeout:30000});
        const button=timeline.getByRole("button",{name:new RegExp("Round "+n)});
        await button.click();
        assert.equal(await button.getAttribute("aria-pressed"),"true");
      };
      await page.goto(base+"/?tab=jobs&heldout=orchid-greenhouse-mister");
      await selectRound(1);
      assert.equal(await scenarios.getByText("Not run this round",{exact:true}).count(),7);
      assert.equal(await scenarios.locator(".is-ok,.is-error").count(),0);
      assert.equal(await view.getByText(/Controller validation stopped simulation/).count(),1);
      assert.equal(await review.getByText("No judge result recorded in this round.").count(),1);
      await snap("greenhouse-round1-history",view.locator(".wb-job-head"));
      await snap("greenhouse-round1-scenarios",view.getByRole("region",{name:"Delivery scenarios"}));
      await view.getByLabel("Held-out job").selectOption("coffee-sample-cooler");
      await view.getByRole("heading",{name:/coffee sample cooler/i}).waitFor({timeout:30000});
      await selectRound(2);
      assert.equal(await scenarios.getByText("pass",{exact:true}).count(),7);
      assert.equal(await view.getByText("Delivery suite passed. Independent salvage review blocked the round with 2 merged objections.").count(),1);
      assert.equal(await review.getByText("5 items reviewed · 2 recorded objections").count(),1);
      assert.equal(await review.getByText("gemini-neon:b",{exact:true}).count(),2);
      assert.equal(await review.getByText(/Per-judge results not recorded/).count(),1);
      await snap("coffee-round2-history",view.locator(".wb-job-head"));
      await snap("coffee-round2-review",review);
      await selectRound(3);
      assert.equal(await scenarios.getByText("pass",{exact:true}).count(),7);
      assert.equal(await view.getByText("Delivery suite passed. Independent salvage review recorded no merged objections.").count(),1);
      assert.equal(await review.getByText("5 items reviewed · 0 recorded objections").count(),1);
      assert.equal(await review.getByText("gemini-neon:b",{exact:true}).count(),0);
      assert.equal(await review.getByText(/Per-judge results not recorded/).count(),1);
      await snap("coffee-round3-history",view.locator(".wb-job-head"));
      await snap("coffee-round3-review",review);
      assert.equal(errors.length,0,JSON.stringify(errors));
      assert.equal(mutations.length,0,JSON.stringify(mutations));
      assert.equal(archiveResponses.filter(r=>r.status===200).length,2,JSON.stringify(archiveResponses));
      const overflow=await view.evaluate(el=>({scrollWidth:el.scrollWidth,clientWidth:el.clientWidth}));
      assert(overflow.scrollWidth<=overflow.clientWidth+1,JSON.stringify(overflow));
      receipts.push({viewport:[width,height],archiveResponses,mutations,pageErrors:errors,overflow,snapshots,
        verified:{greenhouseRound1:{notRun:7},coffeeRound2:{scenarioPasses:7,mergedObjections:2,judge:"gemini-neon:b"},coffeeRound3:{scenarioPasses:7,mergedObjections:0}}});
      await page.close();
    }
  } finally {await browser.close();}
  fs.writeFileSync(path.join(out,"browser-receipt.json"),JSON.stringify(receipts,null,2)+"\n");
  console.log(JSON.stringify(receipts,null,2));
})().catch(error=>{console.error(error);process.exitCode=1;});
