// @vitest-environment node
import { describe, expect, it } from "vitest";
import { withComparison, filterFindingGroups, findingTargets } from "./DeviceWorkspace.jsx";

describe("comparison override", () => {
  const manifest = { compare: { base: "7", target: "5" }, revisions: [{ id: "7" }, { id: "5" }, { id: "5c" }] };

  it("compares two of the manifest's own revisions", () => {
    expect(withComparison(manifest, "?compare=5,5c").compare).toEqual({ base: "5", target: "5c" });
  });

  it("ignores unknown, repeated or malformed pairs", () => {
    for (const search of ["", "?compare=5,9", "?compare=5,5", "?compare=5", "?compare=7,5,5c"]) {
      expect(withComparison(manifest, search)).toBe(manifest);
    }
  });
});

describe("evidence filters",()=>{
  const groups=[{id:"fit",items:[{id:"pair",state:"clash",view:{selected:"5:part:a",also:["5:part:b"]}},{id:"old",state:"open",view:{selected:"7:part:b"}},{id:"record",state:"recorded",view:{}}]}];
  it("matches exact revision-specific view targets including second clash parts",()=>{
    expect(findingTargets(groups[0].items[0],"5:part:b")).toBe(true);
    expect(findingTargets(groups[0].items[0],"7:part:b")).toBe(false);
    expect(filterFindingGroups(groups,"selected","5:part:b")[0].items.map(x=>x.id)).toEqual(["pair"]);
    expect(filterFindingGroups(groups,"selected",null)).toEqual([]);
  });
  it("does not drop open and failing findings when attention is selected",()=>{
    expect(filterFindingGroups(groups,"attention")[0].items.map(x=>x.id)).toEqual(["pair","old"]);
    expect(filterFindingGroups(groups,"all")[0].items).toHaveLength(3);
  });
});
