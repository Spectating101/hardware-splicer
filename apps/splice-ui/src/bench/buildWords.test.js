import { describe, expect, it } from "vitest";
import { billSays, byQuote, costSays, counts, inTheirWords, meaning, modelGroups, noDelivery, outcome, priceSays, reviewed, ruling, sectionsOf, stands, thingNames } from "./buildWords.js";
import { faceOf, families } from "./versions.js";
import { fieldLabel } from "./SchemaForm.jsx";

it("says the same words once, in the order they came", () => {
  const groups = byQuote([{ quote: "a", says: 1 }, { quote: "b", says: 2 }, { quote: "a", says: 3 }]);
  expect(groups.map((g) => [g.quote, g.rules.length])).toEqual([["a", 2], ["b", 1]]);
});

describe("how far a design was shown to work", () => {
  const done = (more = {}, result = {}) => ({ state: "done", stage: "finished", tests: { class: "behaviour" }, result: { ok: true, ...result }, ...more });
  const all = { not_tested: [] };
  const some = { not_tested: [{}, {}] };

  it.each([
    ["nothing left out, nobody else read it", done(), all, "ok", "Worked in simulation"],
    ["something left out", done(), some, "partly", "Worked in simulation"],
    ["read, nothing found", done({}, { review: { blocking: 0, text: "" } }), all, "ok", "Worked in simulation and reviewed"],
    ["read, nothing found, something left out", done({}, { review: { blocking: 0 } }), some, "partly", "Worked in simulation and reviewed"],
    ["asked, but it did not read it", done({}, { review: { blocking: null, text: "Not read" } }), all, "ok", "Worked in simulation"],
    ["the reader disagrees", done({}, { review: { blocking: 2 } }), all, "problems", "Not finished"],
    ["HS had no test for the machine", done({ tests: { class: null } }), all, "unknown", "Not tested"],
    ["the reader disagrees and HS had no test", done({ tests: { class: null } }, { review: { blocking: 1 } }), all, "problems", "Not finished"],
    ["its tests failed, whatever a reader said", done({}, { ok: false, review: { blocking: 0 } }), all, "problems", "Not finished"],
    ["only the exceptions were tried", done(), { not_tested: [{ kind: "main_job" }] }, "unknown", "Main job not tested"],
    ["stopped", done({ stage: "stopped" }), all, "problems", "Not finished"], ["crashed", done({ state: "error" }), all, "problems", "Not finished"],
    ["interrupted", { state: "interrupted" }, undefined, "problems", "Not finished"],
  ])("%s", (_, build, made, tone, label) => expect(outcome(build, made)).toMatchObject({ tone, label }));

  it("says the same on a card, from the list's own counts", () => {
    const row = { state: "done", stage: "finished", ok: true, tested: true };
    expect(outcome({ ...row, untested: 3, review: null })).toEqual({ tone: "partly", label: "Worked in simulation", open: 3 });
    expect(outcome({ ...row, untested: 1, main_job_untested: true, review: null })).toEqual({ tone: "unknown", label: "Main job not tested", open: 1 });
    expect(outcome({ ...row, untested: 0, review: { blocking: 0 } })).toMatchObject({ tone: "ok", label: "Worked in simulation and reviewed" });
    expect(outcome({ ...row, untested: 0, review: { blocking: null } }).label).toBe("Worked in simulation");
  });

  it("never says passed, and says when nobody read it a second time", () => {
    for (const [build, made] of [[done(), all], [done({}, { review: { blocking: 2 } }), some], [done({}, { review: { blocking: null } }), some]]) {
      const said = `${outcome(build, made).label} ${meaning(build, { ...made, rules: [{ result: "passed" }] })}`;
      expect(said).not.toMatch(/pass/i);
    }
    expect(meaning(done(), { ...all, rules: [{ result: "passed" }] })).toContain("Nobody has read it a second time.");
    expect(meaning(done({}, { review: { blocking: 1 } }), { ...all, rules: [{ result: "passed" }] })).toContain("A second reader knows of 1 serious fault in it, so do not build it yet.");
    expect(reviewed(done({}, { review: { blocking: null } }))).toBe("unread");
  });

  it("is not finished, and not a draft either, while something is known that its tests do not see", () => {
    const part = done({ open_points: [{ kind: "part", blocks: true }], reading: { readings: 1, of_this: true, known: 0 } });
    expect(outcome(part, all)).toEqual({ tone: "problems", label: "Not finished", faults: 0 });
    expect(stands(part)).toBe(true);
    expect(outcome({ state: "done", stage: "finished", ok: true, tested: true, untested: 0, unfinished: true, known_faults: 3 })).toMatchObject({ label: "Not finished", faults: 3 });
    expect(outcome(done({ open_points: [{ kind: "budget", blocks: false }], reading: { readings: 1, of_this: true, known: 0 } }), all).label).toBe("Worked in simulation and reviewed");
    expect(outcome(done({ stage: "stopped", reading: { readings: 3, of_this: true, known: 3 } }), all)).toMatchObject({ label: "Not finished", faults: 3, draft: true });
  });

  it("says what it costs with the delivery, and beside the budget", () => {
    const bill = { sellers: [{}, {}], parts_ntd: 588, delivery_ntd: 580, delivery_estimated: 1, total_ntd: 1168, budget_ntd: 600, over_ntd: 568 };
    expect(costSays(bill)).toBe("NT$588 for the parts and about NT$580 for delivery from 2 sellers, of which 1 is an estimate. That is NT$568 over your NT$600.");
    expect(costSays({ ...bill, delivery_estimated: 0, over_ntd: 0, budget_ntd: 2000 })).toBe("NT$588 for the parts and NT$580 for delivery from 2 sellers. That is within your NT$2,000.");
  });

  it("counts what worked, what did not, what was left out and what was assumed", () => {
    expect(counts({ rules: [{ result: "passed" }, { result: "failed" }, { result: "not tested" }], not_tested: [{}], measure_first: [{ measured: null }, { measured: 3 }] }))
      .toEqual({ worked: 1, failed: 1, untested: 1, assumed: 1 });
    expect(counts({ tested: [{ runs: 3, passed: 3 }, { runs: 2, passed: 1 }], not_tested: [] })).toEqual({ worked: 1, failed: 1, untested: 0, assumed: 0 });
  });
});

describe("ruling", () => {
  it("never calls an untested thing done, and counts what ran", () => {
    expect(ruling({ result: "passed", runs: 3 })).toBe("Did it, 3 runs");
    expect(ruling({ result: "passed", runs: 0 })).toBe("Did it, watched in every run");
    expect(ruling({ result: "failed", runs: 1 })).toBe("Did not, 1 run");
    expect(ruling({ result: "not tested", runs: 2 })).toBe("Not tested");
  });
  it("says how many of the asked-for things were shown", () => {
    const build = { result: { ok: true }, tests: { class: "behaviour" } };
    expect(meaning(build, { rules: [{ result: "passed" }, { result: "not tested" }], not_tested: [{}] })).toContain("did 1 of the 2 things");
    expect(meaning(build, { rules: [{ result: "not tested" }] })).toContain("HS had no test");
  });
});

describe("prices", () => {
  it("says what a price rests on, and that nothing was checked where nothing says it was", () => {
    expect(priceSays({ unit_ntd: 5 })).toBe("not checked");
    expect(priceSays({ unit_ntd: null })).toBe("no price");
    expect(priceSays({ unit_ntd: 5, price: { state: "found", says: "found at a shop", shop: "Ruten", shop_name: "TI SN74HC595N Shift Registers 2V~6V DIP-16", seen: "2025-12-23T01:00:00" } })).toBe("found at Ruten, 23 Dec 2025");
    expect(priceSays({ unit_ntd: 5, price: { state: "estimate", says: "an estimate" } })).toBe("an estimate");
    expect(priceSays({ unit_ntd: 5, price: { state: "wrong", says: "not to be trusted" } })).toBe("look it up again");
    expect(billSays({})).toBe("None of these prices was checked at a shop.");
    expect(billSays({ prices: { found: { lines: 2, ntd: 800 }, estimate: { lines: 1, ntd: 300 }, not_checked: { lines: 0, ntd: 0 }, wrong: { lines: 0, ntd: 0 } } })).toBe("NT$800 found at shops, NT$300 estimated.");
  });
});

describe("a person's own things", () => {
  it("tells two things of the same name apart by their state, or by number where even that is the same", () => {
    expect(thingNames([{ name: "Android phone", condition: "cracked back; boots" }, { name: "Android phone", condition: "dead port" }, { name: "pad" }]))
      .toEqual(["Android phone, cracked back", "Android phone, dead port", "pad"]);
    expect(thingNames([{ name: "phone", condition: "" }, { name: "phone", condition: "" }])).toEqual(["phone (1)", "phone (2)"]);
  });
  it("puts their names where a document says own-1", () => {
    const have = [{ name: "phone" }, { name: "phone" }, { name: "game pad" }];
    expect(inTheirWords("### `own-1` (top)\nsame as own-2, not `own-3`, own-9 or own-1-ANDROID", have)).toBe("### your phone 1 (top)\nsame as your phone 2, not your game pad, own-9 or own-1-ANDROID");
    expect(inTheirWords(null, have)).toBeNull();
  });
  it("splits a long document into what a person can choose from", () => {
    expect(sectionsOf("# Test\n\n## 1. your phone (top)\nBoot it\n### Empty\n## Power\nMeter")).toEqual([{ title: "Your phone (top)", text: "Boot it\n" }, { title: "Power", text: "Meter\n" }]);
    expect(sectionsOf("Check the supply")).toEqual([{ title: "", text: "Check the supply\n" }]);
    expect(sectionsOf(null)).toEqual([]);
  });
});

describe("versions of one request", () => {
  const b = (id, more) => ({ id, state: "done", stage: "finished", ok: true, tested: true, untested: 0, asks: id, after: null, started_at: 0, ...more });
  it("puts a design with the one it was made from, and with others that ask for the same thing", () => {
    const list = [b("d", { asks: "x", started_at: 4 }), b("c", { after: "b", started_at: 3 }), b("b", { after: "a", started_at: 2 }), b("a", { asks: "x", started_at: 1 }), b("e", { started_at: 5 })];
    expect(families(list).map((v) => v.map((x) => x.id))).toEqual([["a", "b", "c", "d"], ["e"]]);
    expect(families([b("p", { after: "q" }), b("q", { after: "p" })]).flat()).toHaveLength(2); // a loop in the records loses nothing
    expect(families([b("k", { after: "gone" })])).toHaveLength(1);
  });
  it("shows the newest that got furthest, never a broken one over a working one", () => {
    expect(faceOf([b("a"), b("b", { ok: false })]).id).toBe("a");
    expect(faceOf([b("a"), b("b", { review: { blocking: 1 } })]).id).toBe("a");
    expect(faceOf([b("a", { picture: "x" }), b("b")]).id).toBe("a");
    expect(faceOf([b("a", { picture: "x" }), b("b", { picture: "y" })]).id).toBe("b");
  });
});

it("labels a tool's inputs in words, with the unit where the name has one", () => {
  expect([fieldLabel("near_mm"), fieldLabel("step"), fieldLabel("wheel_mm"), fieldLabel("slope_deg"), fieldLabel("vout_v"), fieldLabel("some_new_thing")])
    .toEqual(["Report gaps smaller than (mm)", "3D model file", "Wheel (mm)", "Slope (°)", "Vout (V)", "Some new thing"]);
});

it("lists models by what they show, once each", () => {
  const f = (path, edits = true, edited = false) => ({ path, edits, edited });
  expect(modelGroups([f("design/cad/lid.step"), f("design/cad/lid.stl", false), f("design/cad/case_open.step"), f("design/b/main_rev1.kicad_pcb", false),
    f("design/x/lid.step"), f("design/only.stl", false), f("edits/lid-edit1.step", true, true)])).toEqual([
    { group: "The whole thing", models: [{ path: "design/cad/case_open.step", name: "Case open" }] },
    { group: "Circuit boards", models: [{ path: "design/b/main_rev1.kicad_pcb", name: "Main rev1" }] },
    { group: "Single parts", models: [{ path: "design/cad/lid.step", name: "cad/lid.step" }, { path: "design/x/lid.step", name: "x/lid.step" }, { path: "design/only.stl", name: "Only" }] },
    { group: "Your edits", models: [{ path: "edits/lid-edit1.step", name: "Lid edit1" }] }]);
});

describe("a sum without delivery", () => {
  const buys = [{ name: "Motor", from: "buy" }];
  it("is said to be one, and claims nothing about the budget", () => {
    expect(noDelivery({ cost: { total_ntd: 699, delivery_ntd: null }, budget_ntd: 700, parts: buys })).toBe("Delivery is not in this sum, so nobody knows yet whether it stays within your NT$700.");
    expect(noDelivery({ cost: { total_ntd: 900, delivery_ntd: null }, budget_ntd: 700, parts: buys })).toBe("Delivery is not in this sum.");
  });
  it("says nothing where delivery is counted, nothing is bought, or an older engine does not tell", () => {
    expect(noDelivery({ cost: { total_ntd: 699, delivery_ntd: 60 }, budget_ntd: 700, parts: buys })).toBe("");
    expect(noDelivery({ cost: { total_ntd: 0, delivery_ntd: null }, parts: [{ name: "Old wire", from: "own" }] })).toBe("");
    expect(noDelivery({ cost: { total_ntd: 699 }, parts: buys })).toBe("");
  });
});
