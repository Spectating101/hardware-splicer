import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Bench from "./Bench.jsx";
import { firstSentence } from "./Kept.jsx";
import { besideDoc, ofBuild, projectLinks } from "./projectLinks.js";
import { faceOf } from "./versions.js";

const ROW = { id: "k1", title: "Slim deck", state: "done", stage: "finished", started_at: 5, finished_at: 5, ok: null, kept: true, slug: "slim-deck", version: 1, summary: "Two phones that fold.",
  standing: { state: "reviewed", says: "Reviewed, not built", why: "A second agent read it" }, picture: "design/pictures/a.png", have: [] };
const PROJECT = { slug: "slim-deck", title: "Slim deck", summary: "Two phones that fold.", standing: ROW.standing, goal: "A slim terminal", have: [], cost: { total_ntd: 2550, shop: 0, used: 2400, estimate: 150, unpriced: 1 },
  pictures: [{ path: "design/pictures/a.png", caption: "Open", kind: "picture" }, { path: "design/pictures/b.png", caption: "Cut in half", kind: "drawing" }], models: [],
  parts: [{ name: "Phone", qty: 2, from: "buy", unit_ntd: 1200, price: "used", seen_on: "2025-12-24", link: "https://shop.example/p" }, { name: "Skin", qty: 1, from: "buy", unit_ntd: 150, price: "estimate" }, { name: "Hinge", qty: 1, from: "salvage", donor: "a broken DS", unit_ntd: null }],
  steps: [{ label: "0", title: "Open the phone", text: "Warm the **back**.", check: "The back is off." }, { label: "1", title: "Fit the hinge", text: "Glue it, see DESIGN.md.", picture: "design/pictures/b.png", check: "It holds 1 kg." }],
  tests: [{ says: "It is 14 mm thick", result: "passed", how: "calculated", note: "Adds up." }, { says: "The hinge holds", result: "not_tested", how: "by hand", note: "No published figure." }, { says: "As thin as a Duo", result: "failed", how: "calculated" }],
  reviews: [{ by: "A builder", on: "2025-12-24", verdict: "It can be built.", found: 3, fixed: 2, path: "design/review.md" }], open: [{ says: "The video link: step 1 settles it", blocks: false }, { says: "Which phones", blocks: true }],
  docs: [{ path: "design/DESIGN.md", name: "The whole design" }] };
const FILES = [{ path: "design/DESIGN.md", bytes: 900, kind: "document" }, { path: "design/review.md", bytes: 90, kind: "document" }, { path: "design/pictures/a.png", bytes: 9, kind: "drawing" }];

let texts;
beforeEach(() => {
  const answers = { "/v1/builds": { designers: [], builds: [ROW] }, "/v1/builds/k1": { ...ROW, turns: [], request: { goal: "A slim terminal", have: [], budget_ntd: null }, result: null },
    "/v1/builds/k1/made": { id: "k1", project: PROJECT, files: FILES, parts: { rows: [] }, not_tested: [], failures: [], gate_problems: [], tested: [], claim_boundary: "Nothing was built." },
    "/v1/bench/jobs": { jobs: [], heldout_jobs: [] }, "/v1/bench/design-boards": { boards: [] } };
  texts = { "design/DESIGN.md": "# The deck\n\nSee [the review](review.md) and `pictures/a.png`, not [the plan](../secret.md).", "design/review.md": "# Review\n\nFine." };
  vi.stubGlobal("fetch", vi.fn(async (url) => {
    const at = new URL(String(url).replace(/^\/api/, ""), "http://x");
    if (at.pathname.endsWith("/file")) return { ok: true, status: 200, text: async () => texts[at.searchParams.get("path")] };
    const body = answers[at.pathname];
    return { ok: Boolean(body), status: body ? 200 : 404, json: async () => body ?? {} };
  }));
  window.localStorage.clear();
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = async (query = "") => { window.history.replaceState({}, "", `/?build=k1${query}`); const r = render(<Bench />); await screen.findByText("Reviewed, not built"); return r; };

describe("a kept project", () => {
  it("stands on the start page under its own words, never as a verdict of HS", async () => {
    window.history.replaceState({}, "", "/");
    render(<Bench />);
    expect(await screen.findByRole("button", { name: /Slim deck Two phones that fold\. Reviewed, not built/ })).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/worked in simulation|not finished/i);
  });

  it("opens on what it is and what is still open, what blocks it first", async () => {
    await open();
    expect(await screen.findByText("A second agent read it.")).toBeInTheDocument();
    const under = (name) => screen.getByRole("heading", { name }).nextElementSibling;
    expect(under("Settle before you build")).toHaveTextContent(/^Which phones\.$/);
    expect(under("Not known yet, and can wait")).toHaveTextContent(/^The video link: step 1 settles it\.$/);
    expect(under("Settle before you build").compareDocumentPosition(under("Not known yet, and can wait"))).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    await userEvent.setup().click(screen.getByRole("button", { name: "step 1" })); // the guide's own number, which is not the second in the list
    expect(within(screen.getByRole("tabpanel")).getByRole("button", { name: /Fit the hinge/ })).toHaveAttribute("aria-expanded", "true");
    await userEvent.setup().click(screen.getByRole("button", { name: /^3 Design/ }));
    expect(screen.getByRole("button", { name: /^Tests 1 checks out, 1 does not, 1 not tested/ })).toBeInTheDocument();
  });

  it("shows its pictures one at a time with what each one shows, and enlarges them", async () => {
    const user = userEvent.setup();
    await open();
    expect(screen.getByAltText("Open")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cut in half" }));
    expect(screen.getByAltText("Cut in half")).toHaveAttribute("src", expect.stringContaining("path=design%2Fpictures%2Fb.png"));
    expect(screen.getByText("Drawing. Nothing has been built.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Enlarge: Cut in half" }));
    expect(screen.getByRole("dialog", { name: "Cut in half" })).toBeInTheDocument();
  });

  it("says what each price rests on, and what has none", async () => {
    await open("&panel=parts");
    expect(await screen.findByText("NT$2,550 in all, old devices included.")).toBeInTheDocument();
    expect(screen.getByText(/NT\$2,400 used prices, NT\$150 estimated\. 1 part without a price/)).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Phone Shop page 2 1,200 used price, 24 Dec 2025/ })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Hinge Out of a broken DS\. 1 comes with the device/ })).toBeInTheDocument();
  });

  it("leads through the steps one at a time and remembers what is done", async () => {
    const user = userEvent.setup();
    await open("&panel=steps");
    expect(await screen.findByText("The back is off.")).toBeInTheDocument();
    expect(screen.queryByText("It holds 1 kg.")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Done, next step" }));
    expect(screen.getByText("It holds 1 kg.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enlarge the picture of this step" })).toBeInTheDocument(); // the model stays; the step carries its own picture
    cleanup();
    await open("&panel=steps");
    expect(await screen.findByText("1 of 2 steps done")).toBeInTheDocument();
    expect(within(screen.getByRole("tabpanel")).getByRole("button", { name: /Fit the hinge/ })).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.getByText("All 2 steps done")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Now try what nobody has tested" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start again" }));
    expect(screen.getByText("The back is off.")).toBeInTheDocument();
  });

  it("shows what was not tested as plainly as what checks out, and who read it", async () => {
    await open("&panel=tests");
    const list = (name) => screen.getByRole("heading", { name }).nextElementSibling;
    await screen.findByRole("heading", { name: "Does not check out" });
    expect(list("Not tested")).toHaveTextContent("The hinge holdsTo be tried by hand. No published figure.");
    expect(list("Checks out")).toHaveTextContent("It is 14 mm thickCalculated. Adds up.");
    expect(screen.getByText("Found 3 problems, 2 mended, 1 still open.")).toBeInTheDocument();
  });

  it("reads its documents in the app, with their own links, and goes back to where they were opened", async () => {
    const user = userEvent.setup();
    await open("&panel=files");
    await user.click(await screen.findByRole("button", { name: "The whole design" }));
    expect(await screen.findByRole("heading", { name: "The deck" })).toBeInTheDocument();
    expect(window.location.search).toContain("doc=design%2FDESIGN.md");
    expect(screen.queryByRole("link", { name: "the plan" })).toBeNull();
    expect(screen.getByRole("link", { name: "pictures/a.png" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "the review" }));
    expect(await screen.findByRole("heading", { name: "Review" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Slim deck" }));
    await waitFor(() => expect(screen.getByRole("tab", { name: "Files" })).toHaveAttribute("aria-selected", "true"));
  });
});

describe("a long open point", () => {
  it("is its first sentence and the rest on a click; a figure's dot does not end it", () => {
    expect(firstSentence("Short. And done.")).toEqual(["Short. And done.", ""]);
    const long = "The tape stands about 2.5 mm past its start in the first round. That is true only when the play was taken out by hand first, which cannot be done then, so a builder would think it had lost steps";
    expect(firstSentence(long)).toEqual(["The tape stands about 2.5 mm past its start in the first round.", expect.stringMatching(/^That is true only .* lost steps\.$/)]);
  });
});

describe("an older version", () => {
  it("says it is not the newest, and can become it again", async () => {
    const asked = [];
    const was = fetch.getMockImplementation();
    fetch.mockImplementation(async (url, init = {}) => {
      const at = String(url).replace(/^\/api/, "");
      if (init.method === "POST") { asked.push(at); return { ok: true, status: 200, json: async () => ({ ...ROW, id: "k3" }) }; }
      if (at === "/v1/builds") return { ok: true, status: 200, json: async () => ({ designers: [], builds: [{ ...ROW, id: "k2", after: "k1", started_at: 9, version: 2 }, ROW] }) };
      return was(url);
    });
    await open();
    expect(await screen.findByText("This is version 1, not the newest.")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Go back to this one" }));
    expect(asked).toEqual(["/v1/builds/k1/restore"]);
    await waitFor(() => expect(window.location.search).toContain("build=k3"));
  });
});

describe("what a text points at", () => {
  it("finds steps by the guide's own names and documents by their file name, and leaves what it does not know", () => {
    const at = [];
    const links = projectLinks({ at: ofBuild("k1"), files: FILES, from: "design/project.json", steps: [{ label: "0", title: "Try" }, { label: "A", title: "Software" }, { label: null, title: "Week" }], onRead: (p) => at.push(p), onPicture: () => {}, onStep: (n) => at.push(n) });
    const found = links.words('Do "Software, part A" and step 0.2, not step 7; see DESIGN.md or OTHER.md.').filter((w) => typeof w !== "string");
    expect(found.map((w) => w.says)).toEqual(["part A", "step 0.2", "DESIGN.md"]);
    found[0].to.onClick(); found[1].to.onClick();
    expect(at).toEqual([1, 0]);
    expect(links("pictures/a.png")).toMatchObject({ picture: expect.stringContaining("a.png") });
    expect(links("https://shop.example")).toMatchObject({ target: "_blank" });
    expect(links("missing.md")).toBeNull();
  });
});

describe("paths and versions", () => {
  it("reads a link from the document's own folder and never above the project", () => {
    expect(besideDoc("design/notes/a.md", "../pictures/x.png")).toBe("design/pictures/x.png");
    expect(besideDoc("design/a.md", "../../etc/passwd")).toBeNull();
  });

  it("shows the newest version of a kept project, and gives way only to a newer design that worked", () => {
    const kept = (id, at) => ({ id, kept: true, started_at: at, state: "done", standing: { state: "design", says: "Designed" } });
    const built = (id, ok) => ({ id, started_at: 9, state: "done", stage: "finished", ok, tested: true, untested: 0 });
    expect(faceOf([kept("a", 1), kept("b", 2)]).id).toBe("b");
    expect(faceOf([kept("a", 1), built("x", false)]).id).toBe("a");
    expect(faceOf([kept("a", 1), built("x", true)]).id).toBe("x");
  });
});
