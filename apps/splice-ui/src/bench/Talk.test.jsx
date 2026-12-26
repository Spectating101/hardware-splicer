import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { gathered, Talk } from "./Talk.jsx";

const session = { state: "working", now: "Looks for a converter that stands 12 V", who: { id: "x", say: "An agent" }, choices: [{ id: "x", say: "An agent", ready: true }, { id: "y", say: "Another", ready: false, why: "Not signed in" }], says: [{ n: 1, by: "person", text: "Make it smaller" }], changed: "a" };
const serve = (sent) => vi.stubGlobal("fetch", vi.fn(async (url, init) => { sent.push([String(url).replace(/^\/api/, ""), JSON.parse(init.body)]); return { ok: true, status: 200, json: async () => ({}) }; }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("the conversation of a project", () => {
  it("says what is done now, and sends a sentence about what is chosen", async () => {
    const sent = [];
    serve(sent);
    const user = userEvent.setup();
    render(<Talk id="b1" session={session} look={async () => {}} about={{ kind: "part", key: "p1", name: "Main board" }} />);
    expect(screen.getByRole("status")).toHaveTextContent("Looks for a converter that stands 12 V");
    expect(screen.getByRole("option", { name: "Another" })).toBeDisabled();
    await user.type(screen.getByLabelText("Say something about the work"), "Is this one warm?{Enter}");
    expect(sent[0]).toEqual(["/v1/builds/b1/session/say", { text: "Is this one warm?", about: { kind: "part", name: "Main board" } }]);
    await user.click(screen.getByRole("button", { name: "Not about Main board" }));
    await user.type(screen.getByLabelText("Say something about the work"), "Go on{Enter}");
    expect(sent[1][1]).toEqual({ text: "Go on" });
    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(sent[2][0]).toBe("/v1/builds/b1/session/stop");
  });

  it("asks nobody to choose before they can speak: the first that is ready stands there and is told to begin", async () => {
    const sent = [];
    serve(sent);
    const user = userEvent.setup();
    render(<Talk id="b1" session={{ ...session, state: "none", who: null, choices: [{ id: "y", say: "Another", ready: false }, { id: "x", say: "An agent", ready: true }] }} look={async () => {}} />);
    expect(screen.getByRole("combobox")).toHaveValue("x");
    expect(screen.queryByRole("option", { name: "Choose" })).toBeNull();
    await user.type(screen.getByLabelText("Say something about the work"), "Make it lighter{Enter}");
    expect(sent.map(([to]) => to.split("/").at(-1))).toHaveLength(2);
    expect(sent[1]).toEqual(["/v1/builds/b1/session/say", { text: "Make it lighter" }]);
    expect(JSON.stringify(sent[0][1])).toContain('"x"');
  });

  it("keeps a sentence while HS tests what was kept, sends it afterwards, and says how the tests ended", async () => {
    const sent = []; const look = vi.fn(async () => {});
    serve(sent);
    const user = userEvent.setup();
    const kept = { ...session, state: "waiting", now: null, unkept: false, says: [{ n: 1, at: 1, by: "hs", kind: "state", text: "Kept. HS tests it now." }] };
    const { rerender } = render(<Talk id="b1" session={kept} look={look} testing />);
    expect(screen.getByRole("status")).toHaveTextContent("HS is testing what you kept");
    await user.type(screen.getByLabelText("Say something about the work"), "Yes, reword it{Enter}");
    expect(sent).toHaveLength(0);
    expect(screen.getByText(/Goes out when HS has tested it: “Yes, reword it”/)).toBeInTheDocument();
    rerender(<Talk id="b1" session={{ ...kept, says: [...kept.says, { n: 2, at: 2, by: "hs", kind: "state", text: "Kept and tested: HS's tests find no fault on the computer." }] }} look={look} />);
    await vi.waitFor(() => expect(sent).toEqual([["/v1/builds/b1/session/say", { text: "Yes, reword it" }]]));
    expect(look).toHaveBeenCalled();
    expect(screen.queryByText(/Goes out when/)).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Kept and tested");
  });

  it("is open while somebody is at work, and closes when the person closes it", async () => {
    serve([]);
    const user = userEvent.setup();
    const { rerender } = render(<Talk id="b1" session={session} look={async () => {}} />);
    expect(screen.getByRole("button", { name: "Hide what was said" })).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "Hide what was said" }));
    rerender(<Talk id="b1" session={{ ...session, now: "Draws" }} look={async () => {}} />);
    expect(screen.getByRole("button", { name: "What was said" })).toBeInTheDocument();
    cleanup();
    render(<Talk id="b1" session={{ ...session, state: "waiting" }} look={async () => {}} />);
    expect(screen.getByRole("button", { name: "What was said" })).toBeInTheDocument();
  });

  it("asks for go on or stop after the first answer, before anything is drawn", async () => {
    const sent = []; const stopped = vi.fn();
    serve(sent);
    const user = userEvent.setup();
    const { rerender } = render(<Talk id="b1" session={{ ...session, state: "waiting", first: "asked", unkept: true }} look={async () => {}} onStopped={stopped} />);
    expect(screen.getByRole("status")).toHaveTextContent("Salvage, buy or build?");
    expect(screen.queryByRole("button", { name: "Keep as a new version" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Go on with it" }));
    expect(sent[0]).toEqual(["/v1/builds/b1/session/say", { text: "Go on with what you propose." }]);
    await user.click(screen.getByRole("button", { name: "Stop here" }));
    expect(sent[1][0]).toBe("/v1/builds/b1/stop");
    expect(stopped).toHaveBeenCalled();
    rerender(<Talk id="b1" session={{ ...session, state: "waiting", first: "asked" }} answer="buy" look={async () => {}} />);
    await user.click(screen.getByRole("button", { name: "Build it anyway" })); // to "buy it" one does not say go on
    expect(sent[2]).toEqual(["/v1/builds/b1/session/say", { text: "Build it anyway: go on and design it." }]);
    rerender(<Talk id="b1" session={{ ...session, state: "waiting", first: "done" }} look={async () => {}} />);
    expect(screen.queryByRole("button", { name: "Go on with it" })).toBeNull();
  });

  it("keeps what was said apart from the many small changes", () => {
    const rows = gathered([{ n: 1, kind: "say", text: "a" }, { n: 2, kind: "change", text: "b" }, { n: 3, kind: "file", text: "c" }, { n: 4, kind: "check", text: "d" }]);
    expect(rows.map((r) => r.many?.length ?? r.text)).toEqual(["a", 2, "d"]);
  });

  it("is not there where the engine has no such work", () => {
    const { container } = render(<Talk id="b1" session={null} look={async () => {}} />);
    expect(container).toBeEmptyDOMElement();
  });
});
