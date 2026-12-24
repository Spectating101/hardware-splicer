// Runs a machine's web page as a person's phone would, with a stand-in for the machine at the other end. Driven by hardware_splicer.web_part_check:
// reads {files: {"/path": [type, base64]}, origin, start, screen, partner, steps, min_touch_px} from the file it is given, writes one JSON line.
"use strict";
const {chromium} = require("playwright");
const RE = (s) => new RegExp(s, "i");

async function main(job) {
  const out = {errors: [], outside: [], sent: [], steps: [], missing: []};
  const browser = await chromium.launch(job.browser_args?.length ? {args: job.browser_args} : {});
  const page = await (await browser.newContext({viewport: {width: job.screen[0], height: job.screen[1]}, hasTouch: true, isMobile: true, deviceScaleFactor: 2, serviceWorkers: "block"})).newPage();
  page.on("pageerror", (e) => out.errors.push(String(e.message || e)));
  const kept = new Map(Object.entries(job.files));
  await page.route("**/*", async (route) => {
    const rq = route.request(), u = new URL(rq.url());
    if (u.protocol === "data:" || u.protocol === "blob:") return route.continue();
    if (u.origin !== job.origin) { out.outside.push(u.href); return route.abort(); }
    const path = decodeURIComponent(u.pathname);
    if (["PUT", "POST", "DELETE"].includes(rq.method())) {
      if (rq.method() === "DELETE") kept.delete(path); else kept.set(path, [rq.headers()["content-type"] || "application/octet-stream", (rq.postDataBuffer() || Buffer.alloc(0)).toString("base64")]);
      return route.fulfill({status: 200, body: "ok"});
    }
    const f = kept.get(path) || kept.get(path === "/" ? job.start : path + ".html");
    if (!f) { if (path !== "/favicon.ico") out.missing.push(path); return route.fulfill({status: 404, body: ""}); }
    return route.fulfill({status: 200, contentType: f[0], body: Buffer.from(f[1], "base64")});
  });
  const sockets = new Set(); let away = false;
  if (job.partner) await page.routeWebSocket((u) => u.pathname === job.partner.path, (ws) => {
    if (away) { ws.close(); return; }
    sockets.add(ws); const timers = [];
    const say = (text, m) => { if (!away) ws.send(text.replace(/\$(\d)/g, (_, i) => (m ? m[+i] ?? "" : ""))); };
    for (const r of job.partner.says || []) {
      if (r.when) continue;
      if (r.every_ms) timers.push(setInterval(() => say(r.send), r.every_ms)); else timers.push(setTimeout(() => say(r.send), r.after_ms || 0));
    }
    ws.onMessage((m) => { const t = String(m); out.sent.push([Date.now(), t]); for (const r of job.partner.says || []) { const hit = r.when && RE(r.when).exec(t); if (hit) setTimeout(() => say(r.send, hit), r.after_ms || 0); } });
    ws.onClose(() => { sockets.delete(ws); timers.forEach(clearInterval); });
  });
  await page.goto(job.origin + "/", {waitUntil: "load"}); await page.waitForTimeout(job.settle_ms ?? 500);
  out.secure = await page.evaluate("isSecureContext");
  const look = async (where) => {
    const r = await page.evaluate((min) => {
      const small = [], w = document.documentElement;
      for (const e of document.querySelectorAll("button, a[href], input:not([type=hidden]), select, textarea, [role=button]")) {
        const b = e.getBoundingClientRect(), s = getComputedStyle(e); if (!b.width || !b.height || s.visibility === "hidden" || s.opacity === "0") continue;
        const l = e.closest("label")?.getBoundingClientRect(), h = Math.max(b.height, l && /checkbox|radio/.test(e.type) ? l.height : 0), wd = Math.max(b.width, l && /checkbox|radio/.test(e.type) ? l.width : 0);
        if (h < min - .5 || wd < min - .5) small.push(`${(e.innerText || e.getAttribute("aria-label") || e.name || e.id || e.tagName).trim().slice(0, 40)} (${Math.round(wd)} x ${Math.round(h)})`);
      }
      return {small, sideways: w.scrollWidth - w.clientWidth};
    }, job.min_touch_px);
    for (const s of r.small) if (!(out.small ||= []).some((x) => x.what === s)) out.small.push({what: s, where});
    if (r.sideways > 1) (out.sideways ||= []).push({where, by_px: r.sideways});
  };
  await look("at the start");
  for (const [i, s] of (job.steps || []).entries()) {
    const t0 = Date.now(), within = s.within_ms || 3000, r = {step: s.says || JSON.stringify(s), ok: true};
    try {
      if (s.type) await page.fill(s.type[0], s.type[1], {timeout: within});
      if (s.tap) { const p = page.locator(s.tap).first(); if (s.hold_ms) { await p.scrollIntoViewIfNeeded({timeout: within}); const b = await p.boundingBox({timeout: within}); await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await page.mouse.down(); await page.waitForTimeout(s.hold_ms); await page.mouse.up(); } else await p.click({timeout: within}); }
      if (s.partner === "away") { away = true; for (const w of sockets) w.close(); sockets.clear(); }
      if (s.partner === "back") away = false;
      if (s.wait_ms) await page.waitForTimeout(s.wait_ms);
      const until = async (what, f) => { while (!(await f())) { if (Date.now() - t0 > within + (s.hold_ms || 0) + (s.wait_ms || 0)) throw Error(what); await page.waitForTimeout(20); } };
      if (s.expect_sent) { await until(`the page did not send /${s.expect_sent}/ within ${within} ms`, () => out.sent.some(([t, m]) => t >= t0 && RE(s.expect_sent).test(m))); r.after_ms = out.sent.find(([t, m]) => t >= t0 && RE(s.expect_sent).test(m))[0] - t0; }
      if (s.expect_text) await until(`"${s.expect_text}" is not on the screen within ${within} ms`, async () => RE(s.expect_text).test(await page.evaluate("document.body.innerText")));
      if (s.not_sent && out.sent.some(([t, m]) => t >= t0 && RE(s.not_sent).test(m))) throw Error(`the page sent /${s.not_sent}/ and should not have`);
    } catch (e) { r.ok = false; r.why = String(e.message || e).split("\n")[0]; }
    out.steps.push(r); await look(`after step ${i + 1}`);
  }
  if (job.picture) await page.screenshot({path: job.picture});
  await browser.close(); out.sent = out.sent.slice(0, 200).map(([, m]) => m); out.outside = [...new Set(out.outside)]; out.missing = [...new Set(out.missing)]; return out;
}
main(JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"))).then((r) => { console.log("RESULT " + JSON.stringify(r)); process.exit(0); }, (e) => { console.error(String(e.stack || e)); process.exit(3); });
