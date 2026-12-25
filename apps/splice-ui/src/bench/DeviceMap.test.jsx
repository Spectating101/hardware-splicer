import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Bench from "./Bench.jsx";
import { HaveItLookedUp, StartingFrom } from "./DeviceMap.jsx";
import { addressOf, readAddress } from "./address.js";

// the invented map of the engine's own tests
const PHONE = JSON.parse(readFileSync(resolve(process.cwd(), "../../tests/fixtures/splice_map/phone-android-cracked.json"), "utf8"));

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url) => {
    const { pathname } = new URL(String(url).replace(/^\/api/, ""), "http://x");
    const body = { "/v1/builds": { designers: [], builds: [] }, "/v1/bench/jobs": { jobs: [], heldout_jobs: [] }, "/v1/bench/design-boards": { boards: [] }, "/v1/splice-maps/phone-android-cracked": { ...PHONE, start: { name: "Android phone", kind: "phone" } },
      "/v1/splice-maps": { maps: [{ id: "phone-android-cracked", name: "Used Android phone (cracked)", gives: ["screen", "wifi"], splices: 2, open: 1 }] } }[pathname];
    return { ok: Boolean(body), status: body ? 200 : 404, json: async () => body ?? {} };
  }));
});
afterEach(() => { window.localStorage.clear(); cleanup(); vi.unstubAllGlobals(); window.history.replaceState({}, "", "/"); });
const open = (id) => { window.history.replaceState({}, "", `/?map=${id}`); return render(<Bench />); };

describe("a device from the inside", () => {
  it("has an address of its own", () => {
    expect(readAddress("?map=laptop")).toEqual({ at: "map", id: "laptop" });
    expect(addressOf({ at: "map", id: "laptop" })).toBe("/?map=laptop");
  });

  it("stands in the list of a new project also when that page is opened by its address", async () => {
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    expect(await screen.findByRole("link", { name: /Used Android phone/ })).toHaveAttribute("href", "/?map=phone-android-cracked");
  });

  it("shows for a module what it needs, what happens without it, on which model, and what to find out", async () => {
    open("phone-android-cracked");
    const battery = await screen.findByTestId("module-battery");
    await userEvent.click(within(battery).getByText("holds the charge"));
    expect(within(battery).getByText("Not outside the device")).toBeInTheDocument();
    expect(within(battery).getByText("It stops.").closest("li")).toHaveTextContent("Restarts over and over on the socket alone. Model A");
    expect(within(battery).getByText("It works less well.").closest("li")).toHaveTextContent("Model B");
    expect(within(battery).getByText(/Does it stay on without its battery/)).toBeInTheDocument();
  });

  it("says when nobody did a splice before, when a claim is only reasoned, and that HS tried nothing", async () => {
    open("phone-android-cracked");
    await screen.findByTestId("device-map");
    expect(screen.getByText("Nobody found who did it")).toBeInTheDocument();
    expect(screen.getAllByText(/Reasoned, not shown/).length).toBeGreaterThan(0);
    expect(screen.getByText(/HS has tried none of this itself/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Open the page", hidden: true })[0]).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("is listed on the start page and in Help", async () => {
    window.history.replaceState({}, "", "/");
    render(<Bench />);
    const list = await screen.findByRole("region", { name: "Devices HS knows from the inside" });
    expect(within(list).getByRole("link", { name: /Used Android phone/ })).toHaveAttribute("href", "/?map=phone-android-cracked");
    cleanup();
    window.history.replaceState({}, "", "/?view=help");
    render(<Bench />);
    expect(await screen.findByRole("link", { name: /Used Android phone/ })).toBeInTheDocument();
  });

  it("starts a design from the device, and from one of the things it can become", async () => {
    open("phone-android-cracked");
    const starts = await screen.findAllByRole("button", { name: "Start from this", hidden: true });
    expect(starts).toHaveLength(1 + PHONE.splices.length);
    await userEvent.click(starts[1]);
    expect(await screen.findByLabelText("Thing 1")).toHaveValue("Android phone");
    expect(screen.getByLabelText("What it should do").value).toContain(PHONE.splices[0].function);
    expect(JSON.parse(window.localStorage.getItem("hs.build.draft.v1")).have[0].kind).toBe("phone");
  });

  it("says plainly when there is no map", async () => {
    open("toaster");
    expect(await screen.findByRole("alert")).toHaveTextContent("HS has no map of that device.");
  });

  it("is reached from the thing a project starts from, and only where there is a map", () => {
    render(<StartingFrom have={[{ name: "old phone" }, { name: "biscuit tin" }]} maps={["phone-android-cracked", null]} />);
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "what is inside" })).toHaveAttribute("href", "/?map=phone-android-cracked");
  });

  it("has a device looked up only when asked, says how far it is, and marks what comes out", async () => {
    let at = { name: "Casio XJ-1", going: null, made: null, failed: null, claude: null };
    const asked = [];
    vi.stubGlobal("fetch", vi.fn(async (url, init = {}) => { asked.push([init.method ?? "GET", String(url)]); if (init.method === "POST") at = { ...at, going: { since: 1, does: "opens every page again" } }; return { ok: true, status: 200, json: async () => at }; }));
    const { unmount } = render(<HaveItLookedUp name="Casio XJ-1" />);
    const go = await screen.findByRole("button", { name: "Have it looked up" });
    expect(asked.every(([m]) => m === "GET")).toBe(true);
    await userEvent.click(go);
    expect(await screen.findByRole("status")).toHaveTextContent("opens every page again");
    unmount();
    at = { ...at, going: null, made: { id: "casio-xj-1", made_by: "made by HS on 25 Dec 2026, not checked by a person" } };
    render(<HaveItLookedUp name="Casio XJ-1" />);
    expect(await screen.findByRole("link", { name: "what is inside" })).toHaveAttribute("href", "/?map=casio-xj-1");
    expect(screen.getByText(/not checked by a person/)).toBeInTheDocument();
  });
});
