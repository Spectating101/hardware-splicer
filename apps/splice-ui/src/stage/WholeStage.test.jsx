import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const got = vi.hoisted(() => ({ splice: null, playback: null, props: null }));
vi.mock("../bench/buildsApi.js", () => ({ getSplice: vi.fn(async () => { if (got.splice instanceof Error) throw got.splice; return got.splice; }), getPlayback: vi.fn(async () => got.playback), stageUrl: (id) => `/stage/${id}`, drawnUrl: (id, kind) => `/drawn/${id}.${kind}` }));
vi.mock("../bench/Sheets.jsx", () => ({ useMaps: (ids) => Object.fromEntries(ids.filter(Boolean).map((id) => [id, { id, modules: [{ id: "plate" }], ...(id === "oven" ? { drawn: { glb: "1" } } : {}) }])) }));
vi.mock("./GlassStage.jsx", () => ({ default: (p) => { got.props = p; return <div data-testid="stage" />; } }));
const { default: WholeStage } = await import("./WholeStage.jsx"); const { bodiesFrom, drawnForStage, linesOf } = await import("./made.js");
const made = { files: [{ path: "design/design/machine.json" }, { path: "design/design/stage.glb", size: 5 }] };
beforeEach(() => { got.props = null; got.playback = { ran: true, runs: [], rules: [], signals: {} }; got.splice = { devices: [{ name: "a dead oven", map: "oven" }, { name: "an old charger", map: "charger" }], bodies: [{ label: "glass_plate", name: "Glass plate", from: { kind: "device", key: "a dead oven", part: "plate" }, ntd: 0 }, { label: "tape" }] }; });

describe("how a finished design came together", () => {
  it("brings the things on stage that somebody has drawn, names the others, and says of every body what the record says", async () => {
    render(<WholeStage build={{ id: "abc", title: "Turntable" }} made={made} />); await screen.findByTestId("stage");
    expect(got.props.devices.map((d) => [d.key, d.model])).toEqual([["a dead oven", "/drawn/oven.glb"]]); expect(got.props.made).toMatchObject({ name: "Turntable", url: "/stage/abc", things: { "an old charger": "an old charger" } }); expect(got.props.begin).toBe(true);
    expect(got.props.made.bodies).toEqual([{ label: "glass_plate", name: "Glass plate", from: { kind: "device", key: "a dead oven", part: "plate" }, ntd: 0 }, { label: "tape", name: "tape", from: { kind: "unsaid" }, ntd: null }]);
  });
  it("says it when the record cannot be read, and guesses nothing", async () => { got.splice = new Error("HS answered 500."); render(<WholeStage build={{ id: "abc", title: "T" }} made={made} />); await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("HS answered 500.")); expect(got.props).toBeNull(); });
  it("is offered only where the design was drawn for the stage", () => { expect(drawnForStage(made).size).toBe(5); expect(drawnForStage({ files: [{ path: "cad/backstage.glb" }] })).toBeNull(); expect(drawnForStage(null)).toBeNull(); expect(bodiesFrom({})).toEqual([]); });
  it("names the price of a line once, however many bodies stand on it", () => {
    const bodies = bodiesFrom({ bodies: [{ label: "wheel_1", name: "Wheels", ntd: 60, number: 4 }, { label: "wheel_2", name: "Wheels", ntd: 60, number: 4 }, { label: "plate", name: "Plate", ntd: 0, number: 1 }, { label: "motor", name: "Motor", ntd: 71, number: 5 }, { label: "tape" }] }); expect(linesOf(bodies).map((b) => [b.label, b.ntd])).toEqual([["wheel_1", 60], ["plate", 0], ["motor", 71], ["tape", null]]);
  });
  it("tells bodies on one line apart by their own names, and what the record puts in no line from what it says nothing of", () => {
    const got = bodiesFrom({ drawn: { phone_on_it: "-", tape_under_a: "-" }, bodies: [{ label: "tape_under_a", name: "Four screws", number: "S", from: { kind: "buy" } }, { label: "felt_dots", name: "Four screws", number: "S", from: { kind: "buy" } }, { label: "motor", name: "Motor 35", number: "M", from: { kind: "buy" } }, { label: "phone_on_it", name: "phone on it" }, { label: "lead", name: "lead" }] });
    expect(got.map((b) => b.alone ?? b.name)).toEqual(["tape under a", "felt dots", "Motor 35", "phone on it", "lead"]); expect(got.map((b) => b.from.kind)).toEqual(["buy", "buy", "buy", "none", "unsaid"]);
  });
});
