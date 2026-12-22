import { describe, expect, it } from "vitest";
import { addressOf, readAddress } from "./address.js";

describe("addresses", () => {
  it.each([
    [{ at: "home" }, "/"],
    [{ at: "examples" }, "/?view=examples"],
    [{ at: "project", id: "abc", panel: "tests" }, "/?build=abc&panel=tests"],
    [{ at: "project", id: "abc", tool: "all", run: "hs_step_fit" }, "/?build=abc&tool=all&run=hs_step_fit"],
    [{ at: "example", kind: "job", id: "electric-lift" }, "/?job=electric-lift"],
    [{ at: "tools", tool: "check" }, "/?tool=check"],
  ])("%o has an address that leads back to it", (place, url) => {
    expect(addressOf(place)).toBe(url);
    expect(readAddress(url.slice(1))).toEqual(place);
  });

  it.each([
    ["?tab=build", { at: "home" }], ["?tab=overview", { at: "home" }], ["?tab=splice", { at: "home" }], ["?tab=nonsense&mode=learn", { at: "home" }],
    ["?tab=build&build=abc", { at: "project", id: "abc" }],
    ["?tab=jobs", { at: "examples" }], ["?tab=jobs&job=electric-lift", { at: "example", kind: "job", id: "electric-lift" }],
    ["?tab=jobs&job=x&heldout=coffee", { at: "example", kind: "heldout", id: "coffee" }],
    ["?tab=preflight", { at: "tools", tool: "check" }], ["?tab=measures", { at: "tools", tool: "measures" }], ["?tab=result", { at: "tools", tool: "all" }],
    ["?tab=tour", { at: "example", kind: "example", id: "servo-board" }], ["?tab=board", { at: "example", kind: "example", id: "servo-board", look: "layers" }],
    ["?tab=machine", { at: "example", kind: "example", id: "robot-arm" }],
  ])("an old link %s still lands somewhere sensible", (search, place) => expect(readAddress(search)).toEqual(place));

  it("keeps a recorded copy recorded as a person moves around it", () => {
    expect(addressOf({ at: "examples" }, "?snapshot=1")).toBe("/?snapshot=1&view=examples");
  });
});
