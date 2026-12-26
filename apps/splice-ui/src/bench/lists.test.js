import { describe, expect, it } from "vitest";
import { differs, shoppingList } from "./lists.js";

const part = (name, more = {}) => ({ name, qty: 1, from: "buy", unit_ntd: 10, link: "https://a.example/1", ...more });
const made = (parts, tests = [], total = 0) => ({ parts: { rows: [] }, project: { parts, tests, cost: { total_ntd: total } } });

describe("the parts list to shop from", () => {
  it("holds what has to be bought, with its sum and page, and no name becomes a formula", () => {
    const text = shoppingList(made([part("Fuse, 5 x 20 mm", { qty: 3, unit_ntd: 4 }), part("=1+1", { unit_ntd: null, link: "" }), part("Old adapter", { from: "salvage" })]));
    expect(text.replace("﻿", "").trim().split("\r\n")).toEqual(["Part,Quantity,NT$ each,NT$ in all,Shop page", '"Fuse, 5 x 20 mm",3,4,12,https://a.example/1', "'=1+1,1,,,"]);
  });
});

describe("two versions side by side", () => {
  it("tell what came, went and changed, and know a part again under a longer name", () => {
    const was = made([part("Fuse holder, 5 x 20 mm"), part("Relay"), part("Sleeve 5 mm")], [{ says: "It starts", result: "failed" }, { says: "It stops", result: "passed" }], 100);
    const now = made([part("Fuse holder, 5 x 20 mm, two notches"), part("Relay", { unit_ntd: 12 }), part("Heat sink")], [{ says: "It starts", result: "passed" }, { says: "It stops", result: "passed" }, { says: "It is quiet", result: "not_tested" }], 120);
    const d = differs(was, now);
    expect(d.parts.map((p) => [p.how, p.name])).toEqual([["new", "Heat sink"], ["gone", "Sleeve 5 mm"], ["changed", "Fuse holder, 5 x 20 mm, two notches"], ["changed", "Relay"]]);
    expect(d.tests).toEqual([{ says: "It starts", was: "failed", now: "passed" }, { says: "It is quiet", was: null, now: "not_tested" }]);
    expect([d.cost, d.count]).toEqual([[100, 120], [3, 3]]);
  });

  it("do not guess which of two alike it is", () => {
    const d = differs(made([part("Screw, M3"), part("Screw, M4")]), made([part("Screw, M5")]));
    expect(d.parts.map((p) => p.how)).toEqual(["new", "gone", "gone"]);
  });
});
