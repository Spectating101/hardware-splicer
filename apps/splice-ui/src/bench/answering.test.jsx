import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { answered, SILENT, useHeartbeat, useSilence } from "./answering.js";
import { getSession, listBuilds } from "./buildsApi.js";
import { getRepair } from "./repairApi.js";
import { Talk } from "./Talk.jsx";

const Shown = ({ on = true }) => { useHeartbeat(on); const at = useSilence(); return <p>{at ? "silent" : "there"}</p>; };
const down = () => { throw new TypeError("Failed to fetch"); };
let engine;
beforeEach(() => { vi.useFakeTimers(); engine = async () => ({ ok: true, status: 200, json: async () => ({ builds: [] }) }); vi.stubGlobal("fetch", vi.fn((...a) => engine(...a))); });
afterEach(() => { cleanup(); act(() => answered()); vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("whether HS answers", () => {
  it("is asked every few seconds, and is said again once it answers", async () => {
    render(<Shown />);
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByText("there")).toBeInTheDocument();
    engine = async () => down();
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByText("silent")).toBeInTheDocument();
    engine = async () => ({ ok: true, status: 200, json: async () => ({}) });
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByText("there")).toBeInTheDocument();
  });

  it("counts an engine that takes the question and says nothing as not answering", async () => {
    engine = (_url, { signal }) => new Promise((_, no) => { signal.addEventListener("abort", () => no(new DOMException("late", "AbortError"))); });
    render(<Shown />);
    await act(() => vi.advanceTimersByTimeAsync(10000));
    expect(screen.getByText("there")).toBeInTheDocument(); // late is not gone
    await act(() => vi.advanceTimersByTimeAsync(10000));
    expect(screen.getByText("silent")).toBeInTheDocument();
  });

  it("is known from any question that fails, and from no refusal", async () => {
    render(<Shown on={false} />);
    engine = async () => ({ ok: false, status: 404, json: async () => ({ detail: "No build with that id." }) });
    await act(async () => { await expect(getSession("b1")).rejects.toThrow("No build with that id."); });
    expect(screen.getByText("there")).toBeInTheDocument(); // it said no: it is there
    engine = async () => down();
    await act(async () => { await expect(getRepair("r1")).rejects.toThrow(SILENT); });
    expect(screen.getByText("silent")).toBeInTheDocument();
    engine = async () => { throw new DOMException("left", "AbortError"); };
    await act(async () => { answered(); await expect(listBuilds()).rejects.toThrow("left"); });
    expect(screen.getByText("there")).toBeInTheDocument(); // the page went elsewhere
  });

  it("takes back that somebody is thinking when the engine is gone", async () => {
    const session = { state: "working", now: "Thinking", who: { id: "x", say: "An agent" }, choices: [], says: [] };
    render(<Talk id="b1" session={session} look={async () => {}} />);
    expect(screen.getByRole("status")).toHaveTextContent("Thinking");
    engine = async () => down();
    await act(async () => { await getSession("b1").catch(() => {}); });
    expect(screen.queryByText("Thinking")).toBeNull();
    expect(screen.getByRole("alert")).toHaveTextContent(/HS stopped answering at \d\d:\d\d\./);
    expect(screen.getByText(/What was being done may have stopped with it/)).toBeInTheDocument();
    act(() => answered());
    expect(screen.getByRole("status")).toHaveTextContent("Thinking");
  });
});
