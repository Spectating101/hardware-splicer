import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NewProject } from "./NewProject.jsx";

const MAP = { id: "phone", name: "Phone", modules: [{ id: "main_board", name: "Main board: all of it", function: "A small computer", needs: [], gives: ["computer"], alone: "yes" }, { id: "battery", name: "Battery", function: "Power", needs: [], gives: [], alone: "no" }], splices: [], hazards: [] };
const piece = { name: "Step-down converter, 4 V, 3 A", figures: { v: [3.7, 4.4], a: 3 }, says: "Not chosen yet." };
const need = (sources) => ({ needs: [{ key: "my phone/main_board/0", device: "my phone", module: "main_board", part: "Main board", what: "power", by: "battery contacts", say: "About 4 V.", sources }], without: [], joins: [], unsaid: [] });
const AGENTS = [{ id: "ann", say: "Ann", ready: true, why: null, goes_to: "Example" }, { id: "bob", say: "Bob", ready: true, why: null }, { id: "cy", say: "Cy", ready: false, why: "not signed in" }];
let sent;
beforeEach(() => {
  sent = [];
  window.localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(async (url, init = {}) => {
    const at = String(url).replace(/^\/api/, "");
    const got = init.body ? JSON.parse(init.body) : null;
    if (got) sent.push([at, got]);
    const body = at === "/v1/builds/salvage" ? { items: got.names.map((name) => ({ name, is: { kind: "phone", say: "a phone", sure: true, choices: [] }, match: { id: "phone", map: "phone", mapped: true, name: "Phone", gives: { computer: 1 }, first_tests: [], hazards: [] } })), kinds: [] }
      : at === "/v1/splice-maps/phone" ? MAP
      : at === "/v1/splice-maps/joins" ? (got.record.devices.some((d) => d.modules.some((m) => m.state === "used")) ? need([{ name: "12 V adapter", state: "refused", verdict: "does not fit: can destroy it", why: "12 V on 4.45 V", missing: piece }, ...(got.record.made.length ? [{ name: piece.name, between: true, state: "not_known", verdict: "would fit; no product is chosen yet", why: "still to be shown", missing: null }] : [])]) : { needs: [], without: [], joins: [], unsaid: ["my phone"] })
      : at === "/v1/builds/reading" ? { splice: { devices: [{ name: "my phone", map: "phone", modules: [{ module: "battery", state: "out", quote: "without its battery", by: "rule", says: "The request leaves it out." }] }] }, joins: null }
      : at === "/v1/builds/agents" ? { agents: AGENTS } : at === "/v1/builds" ? { id: "aaaaaaaaaaaa" } : null;
    return { ok: Boolean(body), status: body ? 200 : 404, json: async () => body };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("A new project on the project screen", () => {
  it("shows what is inside, refuses the join that would destroy the part, offers the missing piece and sends all of it", async () => {
    const user = userEvent.setup();
    const started = vi.fn();
    render(<NewProject designers={[]} live onStarted={started} />);
    await user.type(screen.getByLabelText("Thing 1"), "my phone");
    await user.click(await screen.findByRole("button", { name: "Take the Main board" }, { timeout: 3000 }));
    await user.click(screen.getByRole("button", { name: /^2 Joins/ }));
    await user.click(await screen.findByRole("button", { name: /Main board needs power, battery contacts/ }, { timeout: 3000 }));
    expect(screen.getByText("Does not fit: can destroy it")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Join them/ })).toBeNull(); // what would destroy it cannot be joined
    await user.click(screen.getByRole("button", { name: "Add it" }));
    await user.click(await screen.findByRole("button", { name: /Step-down converter.*Would fit/ }, { timeout: 3000 }));
    expect(screen.getByRole("button", { name: "Join them, not known yet" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close" }));
    await user.type(screen.getByLabelText("What it should do"), "Run it without its battery");
    expect(await screen.findByText("without its battery", { selector: "q" }, { timeout: 3000 })).toBeInTheDocument(); // what HS read, beside the words it read it in
    await user.click(screen.getByRole("button", { name: "Begin" }));
    const [, build] = sent.find(([at]) => at === "/v1/builds");
    expect(build.work).toBe("session");
    expect(build.splice.devices[0].modules).toEqual([expect.objectContaining({ module: "battery", state: "out", by: "rule" }), { module: "main_board", state: "used", by: "person", says: "You took it.", from: "you" }]);
    expect(build.splice.made.map((m) => m.name)).toEqual([piece.name]);
    expect(started).toHaveBeenCalledWith("aaaaaaaaaaaa", null);
  }, 20000);
  it("begins anew when asked, brings back what was there, and does not sow the same beginning again over what was written since", async () => {
    const user = userEvent.setup(); const seed = { have: [{ name: "a kettle", condition: "" }], nonce: 1 }; const first = render(<NewProject designers={[]} live={false} seed={seed} focus={1} onStarted={() => {}} />);
    expect(screen.getByLabelText("Thing 1")).toHaveValue("a kettle"); await user.click(screen.getByRole("button", { name: "Add another thing" })); expect(screen.getByLabelText("Thing 2")).toHaveFocus(); await user.click(screen.getByRole("button", { name: "Add another thing" })); expect(screen.queryByLabelText("Thing 3")).toBeNull(); await user.type(screen.getByLabelText("Thing 2"), "a router");
    first.unmount(); const again = render(<NewProject designers={[]} live={false} seed={seed} focus={1} onStarted={() => {}} />); expect(screen.getByLabelText("Thing 2")).toHaveValue("a router"); // left the page and came back
    again.rerender(<NewProject designers={[]} live={false} seed={seed} focus={2} onStarted={() => {}} />); expect(screen.getByLabelText("Thing 1")).toHaveValue(""); expect(screen.queryByLabelText("Thing 2")).toBeNull(); // New was pressed on the page itself
    await user.click(screen.getByRole("button", { name: "Bring back what was here" })); expect(screen.getByLabelText("Thing 2")).toHaveValue("a router"); await user.click(screen.getByRole("button", { name: "Start over" })); expect(screen.getByLabelText("Thing 1")).toHaveValue("");
  });
  it("offers to mend a thing first, with what was written of it, and only where there is a page for that", async () => {
    const onMend = vi.fn(); const seed = { have: [{ name: "a kettle", kind: "kettle", condition: "does not heat" }], nonce: 7 }; const { rerender } = render(<NewProject designers={[]} live={false} seed={seed} focus={1} onStarted={() => {}} onMend={onMend} />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Try to mend it first" })); expect(onMend).toHaveBeenCalledWith({ name: "a kettle", kind: "kettle", condition: "does not heat" });
    rerender(<NewProject designers={[]} live={false} seed={seed} focus={1} onStarted={() => {}} />); expect(screen.queryByRole("button", { name: "Try to mend it first" })).toBeNull();
  });
  it("shows at the thing what a repair found out about mending it, and sends it along", async () => {
    const user = userEvent.setup(); const mending = { worth: "yes", shop: false, mend_ntd: 242, used_ntd: 1500, seen_on: "2026-12-26", used: [], says: "Mending it costs about NT$242; a used one that works sells for about NT$1,500, so mending it is worth it." };
    render(<NewProject designers={[]} live seed={{ goal: "Move a camera", have: [{ name: "my printer", condition: "takes no paper", mending }], nonce: 11 }} onStarted={vi.fn()} />);
    expect(screen.getByText(mending.says)).toHaveAttribute("data-worth", "yes"); await user.type(screen.getByLabelText("Condition of thing 1"), " at all"); expect(screen.getByText(mending.says)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Begin" })); expect(sent.find(([at]) => at === "/v1/builds")[1].have[0]).toEqual({ name: "my printer", condition: "takes no paper at all", mending });
  });
  it("lets one's own Claude in where one chooses who works on it, and knows it at once", async () => {
    const user = userEvent.setup(); const was = global.fetch; let on = false; const mine = (more) => ({ on, can: true, why: null, explain: "It uses your plan.", ...more });
    vi.stubGlobal("fetch", vi.fn(async (url, init = {}) => { const at = String(url).replace(/^\/api/, "");
      if (at === "/v1/builds/designers/claude") { if (init.body) on = JSON.parse(init.body).on; return { ok: true, status: 200, json: async () => mine() }; }
      if (at === "/v1/builds/agents") return { ok: true, status: 200, json: async () => ({ agents: [{ id: "claude-code", say: "Claude Code", ready: on, why: on ? null : "Claude is switched off here." }, { id: "bob", say: "Bob", ready: true, why: null }] }) };
      return was(url, init); }));
    render(<NewProject designers={[]} live seed={{ goal: "Run it", nonce: 21 }} onStarted={vi.fn()} />);
    expect(await screen.findByText("Bob")).toBeInTheDocument(); await user.click(screen.getByRole("button", { name: "Change" }));
    await user.click(await screen.findByRole("checkbox", { name: "Let Claude Code design too, on my own plan" }));
    await vi.waitFor(() => expect([...screen.getByLabelText("Who works on it").options].map((o) => [o.textContent, o.disabled])).toEqual([["Claude Code", false], ["Bob", false]]));
  });
  it("names who will work on it before anything begins, lets one take another, and sends the one it named", async () => {
    const user = userEvent.setup(); render(<NewProject designers={[]} live seed={{ goal: "Run it without its battery", nonce: 9 }} onStarted={vi.fn()} />);
    expect(await screen.findByText("Ann")).toBeInTheDocument(); expect(screen.getByText("Ann").closest("p")).toHaveTextContent("Ann works on it. What you wrote here goes to it, on Example's computers, when you begin. Change"); await user.click(screen.getByRole("button", { name: "Change" }));
    const list = screen.getByLabelText("Who works on it"); expect([...list.options].map((o) => [o.textContent, o.disabled])).toEqual([["Ann", false], ["Bob", false], ["Cy: not signed in", true]]); await user.selectOptions(list, "bob"); expect(screen.getByText("Bob").closest("p")).toHaveTextContent("Bob works on it.");
    await user.click(screen.getByRole("button", { name: "Begin" })); expect(sent.find(([at]) => at === "/v1/builds")[1]).toMatchObject({ work: "session", who: "bob" });
    cleanup(); render(<NewProject designers={[]} live seed={{ goal: "", nonce: 10 }} onStarted={vi.fn()} />); expect(screen.getByRole("button", { name: "Begin" })).toBeDisabled(); expect(screen.getByText("Say first what it should do.")).toBeInTheDocument(); // a button that does nothing says why
    await user.type(screen.getByLabelText("What it should do"), "Run it"); await screen.findByText("Ann"); await user.click(screen.getByRole("radio", { name: "My own agent does" })); expect(screen.queryByText("Ann")).toBeNull(); // then nobody of HS's works on it
  });
});
