import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BuyCheck } from "./BuyCheck.jsx";

const NONE = { going: null, failed: null, check: null, changed: false, claude: null };
const FOUND = { title: "The pump takes an 8 mm hose", what: "The design has 6 mm.", harm: "stops", part: 1, name: "Pump 5 V", where: { says: "the shop page", link: "https://shop.example/p" }, words: "外徑 8mm", found_again: true, instead: "An 8 mm hose", costs: "about NT$20", sure: "certain", by: "Claude" };
const CHECK = { at: "2026-12-24 16:05", read_by: "a fresh Claude, on your plan", why_not_read: null, may_fail_by: "Claude", look: [], fits: 1, bought: 3,
  wrong: [{ ...FOUND, title: "The cord gets hot", harm: "danger", where: { says: "STEPS.md, line 7", file: "STEPS.md", line: 7 }, found_again: false, sure: "likely" }, FOUND],
  not_checked: [{ what: "The box", why: "no size on the page" }], may_fail: [{ what: "It leaks", why: "Nobody tried it.", test: "Fill it in the sink", costs: "nothing" }] };
let answers;
function serve(first, afterPost) {
  answers = { GET: first, POST: afterPost };
  vi.stubGlobal("fetch", vi.fn(async (_url, init) => {
    if (init?.method === "POST") answers.GET = answers.POST;
    return { ok: true, status: 200, json: async () => answers.GET };
  }));
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = async (props) => { render(<BuyCheck id="k1" files={[{ path: "design/STEPS.md" }]} onRead={() => {}} {...props} />); return screen.findByRole("region", { name: "Check before I buy" }); };

describe("check before I buy", () => {
  it("starts only when it is pressed, and says that it is at it", async () => {
    serve(NONE, { ...NONE, going: { since: Date.now() / 1000, does: "reads the shop pages" } });
    await open();
    expect(fetch.mock.calls.every(([, init]) => init?.method !== "POST")).toBe(true);
    await userEvent.setup().click(screen.getByRole("button", { name: "Check before I buy" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/HS reads the shop pages\. The whole check takes about fifteen to twenty minutes/);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("lists what is wrong, the worst first, with where it was seen, what to do and what it costs", async () => {
    serve({ ...NONE, check: CHECK });
    const onRead = vi.fn();
    const page = await open({ onRead });
    expect(within(page).getByRole("heading", { name: "2 things to put right before you buy" })).toBeInTheDocument();
    expect(within(page).getAllByRole("heading", { level: 4 }).map((h) => h.textContent)).toEqual(["Can hurt somebody or start a fire", "Will not work or not go together", "Most likely to make it fail"]);
    expect(within(page).getByRole("link", { name: "the shop page" })).toHaveAttribute("href", "https://shop.example/p");
    await userEvent.setup().click(within(page).getByRole("button", { name: "STEPS.md, line 7" }));
    expect(onRead).toHaveBeenCalledWith("design/STEPS.md");
    expect(page).toHaveTextContent(/HS did not find these words again/);
    expect(page).toHaveTextContent(/An 8 mm hose.*about NT\$20/);
    expect(page).toHaveTextContent(/1 thing could not be checked.*no size on the page/);
    expect(page).toHaveTextContent(/It leaks.*Fill it in the sink/);
    expect(page).toHaveTextContent(/24 December 2026, 16:05/);
  });

  it("shows each part beside its shop's photo, what the design counts on first, and never calls one the same that nobody settled", async () => {
    const looks = [
      { part: 1, name: "Pump 5 V", same: "yes", differs: [], picture: "01-1.jpg" },
      { part: 2, name: "Relay board", same: "no", differs: [{ what: "The pin row is at the right corner, ours in the middle", matters: "yes", why: "step 6 leads the thin wires there" }, { what: "The board is lighter blue", matters: "no", why: "" }], picture: "02-3.jpg" },
      { part: 4, name: "Socket", same: null, differs: [], picture: "04-1.jpg", why: "The reader said nothing about it." },
      { part: 5, name: "Resistor", same: null, why: "the ground behind the part is not plain" }];
    serve({ ...NONE, check: { ...CHECK, looks } });
    const part = within(await open()).getByRole("region", { name: "Our model beside the shop's photos" });
    expect(part).toHaveTextContent(/3 parts: 1 differs, 1 looks the same, 1 could not be told\./);
    expect(within(part).getAllByRole("figure").map((f) => within(f).getByRole("img").getAttribute("alt").split(":")[0])).toEqual(["Relay board", "Socket", "Pump 5 V"]);
    expect(within(part).getAllByRole("img")[0].getAttribute("src")).toMatch(/\/k1\/before-buying\/beside\/02-3\.jpg\?at=2026-12-24/);
    expect(part).toHaveTextContent(/ours in the middleThe design counts on this: step 6 leads the thin wires there/);
    expect(part).toHaveTextContent(/The reader said nothing about it/);
    expect(part).toHaveTextContent(/1 part could not be held beside a photo\..*Which could not, and why.*the ground behind the part is not plain/);
  });

  it("says why no part was held beside a photo, and nothing where the answer is from before that was done", async () => {
    serve({ ...NONE, check: { ...CHECK, looks: [], no_photos: "There is no STEP model HS could draw." } });
    expect(await open()).toHaveTextContent(/No part was held beside its shop's photo: There is no STEP model/);
    cleanup();
    serve({ ...NONE, check: CHECK });
    expect(await open()).not.toHaveTextContent(/held beside its shop's photo/);
  });

  it("says that an answer is old when the project has changed", async () => {
    serve({ ...NONE, check: CHECK, changed: true });
    expect(await open()).toHaveTextContent(/The project has changed since then/);
  });

  it("never reads as nothing wrong", async () => {
    serve({ ...NONE, check: { ...CHECK, wrong: [], read_by: null, why_not_read: "Claude is switched off here." } });
    const page = await open();
    expect(page).toHaveTextContent(/Nobody read it\. Claude is switched off here\..*not enough to buy on/);
    expect(page).toHaveTextContent(/The rules found nothing, and nobody has read it/);
    cleanup();
    serve({ ...NONE, check: { ...CHECK, wrong: [] } });
    expect(await open()).toHaveTextContent(/The reader found nothing wrong, which is not a promise/);
  });

  it("says when only the rules can look, and that an older version was checked", async () => {
    serve({ ...NONE, claude: "Claude's five hours are under the floor you set: 20% left, and HS stops at 25%.", older: { id: "k0", at: "2026-12-23 10:00", wrong: 4 } });
    const page = await open();
    expect(page).toHaveTextContent(/under the floor you set.*Only the rules would look/);
    expect(page).toHaveTextContent(/An older version was checked on 23 December 2026, 10:00, with 4 things to put right\. This one was not/);
  });
});
