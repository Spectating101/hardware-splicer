const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
const base = process.env.REVIEW_BASE || 'http://127.0.0.1:8896';
const out = process.env.REVIEW_OUT;
const project = 'ender3-penplotter-digital';
const api = base + '/v1/projects/' + project;
const getProject = async () => {
  const response = await fetch(api);
  assert.equal(response.status, 200);
  return (await response.json()).project;
};
(async () => {
  const before = await getProject();
  assert.equal(before.revision, 1);
  const browser = await chromium.launch({headless:true, args:['--use-gl=swiftshader','--enable-unsafe-swiftshader']});
  const receipt = [];
  try {
    for (const [label, width, height] of [['desktop',1440,1000],['phone',390,844]]) {
      const page = await browser.newPage({viewport:{width,height},deviceScaleFactor:1,reducedMotion:'reduce'});
      const errors = [], assessmentRequests = [], writes = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('request', req => {
        if (req.method()==='POST' && req.url().includes('/parts/substitutions')) assessmentRequests.push(req.url());
        if (['POST','PUT','PATCH','DELETE'].includes(req.method()) && req.url().includes('/v1/projects/')) writes.push([req.method(),req.url()]);
      });
      await page.goto(base+'/projects/'+project);
      await page.getByTestId('project-bench').waitFor({timeout:30000});
      await page.locator('[data-scene-status=settled]').waitFor({timeout:90000});
      const row = page.locator('[data-row="v1:part:pen-clamp"]');
      if (!(await row.isVisible())) {
        const parts = page.locator('.fd-sheets').getByRole('button',{name:'Parts',exact:true});
        if (await parts.isVisible()) await parts.click();
        else await page.locator('.fd-tree').getByRole('button',{name:'Assembly',exact:true}).click();
      }
      await row.waitFor({state:'visible',timeout:10000});
      await row.click();
      const selected = page.getByRole('button',{name:'Prepare selected substitution',exact:true});
      await selected.waitFor({state:'visible'});
      assert.equal(await row.getAttribute('aria-pressed'),'true');
      await selected.scrollIntoViewIfNeeded();
      await page.screenshot({path:path.join(out,label+'-selection.png')});
      const beforeOpen = writes.length;
      await selected.click();
      const target = page.locator('#selected-substitution-study select').first();
      await page.waitForFunction(()=>document.querySelector('#selected-substitution-study select')?.value==='fixture-clamp');
      assert.equal(await target.inputValue(),'fixture-clamp');
      assert.equal(assessmentRequests.length,0,'opening a draft must not assess');
      assert.equal(writes.length,beforeOpen,'opening a draft must not write');
      await page.locator('#selected-substitution-study').scrollIntoViewIfNeeded();
      await page.screenshot({path:path.join(out,label+'-substitution.png')});
      assert.deepEqual(await getProject(),before,'opening a draft must not alter saved project');
      console.log(label,'target',await target.inputValue(),'no automatic writes',writes.length,'pageerrors',errors.length);
      // Prove an actual explicit assessment succeeds through the real API.
      const candidate = page.locator('#selected-substitution-study textarea');
      await candidate.fill(JSON.stringify({part_id:'proposed-clamp',name:'Proposed clamp (declared fixture)'},null,2));
      const assessment = page.waitForResponse(r=>r.request().method()==='POST'&&r.url().includes('/parts/substitutions'),{timeout:30000});
      await page.getByRole('button',{name:'Assess substitution',exact:true}).click();
      const response = await assessment;
      const body = await response.json();
      assert.equal(response.status(),201,JSON.stringify(body));
      const result = body.assessment;
      assert.equal(result.specification.replace_part_id,'fixture-clamp');
      assert.equal(result.physical_authority_granted,false);
      assert.equal(result.report.automatic_design_changes_applied,false);
      assert.equal(result.baseline_binding,'retained_part_assembly');
      assert.deepEqual(await getProject(),before,'explicit assessment must not alter saved project');
      assert.equal(errors.length,0,JSON.stringify(errors));
      assert.equal(writes.filter(x=>x[1].includes('/parts/substitutions')).length,1);
      receipt.push({label,width,height,scene:'settled',selected:'v1:part:pen-clamp',target:'fixture-clamp',automatic_writes:0,assessment_http:response.status(),assessment_status:result.report.status,assessment_id:result.assessment_id,revision:before.revision,physical_authority_granted:false,automatic_design_changes_applied:false,page_errors:errors});
      await page.close();
    }
  } finally { await browser.close(); }
  fs.writeFileSync(path.join(out,'browser-receipt.json'),JSON.stringify(receipt,null,2)+'\n');
})().catch(e=>{console.error(e);process.exitCode=1});
