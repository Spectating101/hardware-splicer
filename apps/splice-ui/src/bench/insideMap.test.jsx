import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InsideMap } from "./InsideMap.jsx";
import { boardsOf, linksOf, pathOf, signOf } from "./insideMap.js";

const part = (id, to = [], gives = [], name = id) => ({ id, name, gives, function: `does ${id}`, joined: { to } });
const PRINTER = [part("board", [], ["computer"], "Main board: runs it"), part("motor", ["board"], ["motor"], "Carriage: rod and motor"), part("strip", ["motor"], ["position sensor"]), part("lamp", ["board"], ["light"]), part("supply", ["board"], ["power supply"]), part("alone")];
const ROUTER = [part("brain", ["plug"], ["computer"]), part("plug", [], ["power supply"], "Adapter: 12 V")];
const over = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

describe("a device drawn from the inside", () => {
  it("puts what most hangs on in the middle, and what hangs on a part under that part", () => {
    expect(linksOf(PRINTER).hub).toBe("board");
    const [b] = boardsOf([{ key: "d0", modules: PRINTER }]);
    expect(b.at.strip.x).toBe(b.at.motor.x);
    expect(b.at.strip.y).toBeGreaterThan(b.at.motor.y);
    expect(b.traces.map((t) => `${t.a}/${t.b}`).sort()).toEqual(["board/lamp", "board/motor", "board/supply", "motor/strip"]);
  });
  it("draws every part of every map HS has once, and none over another, at any width and with any needs", () => {
    const at = resolve(process.cwd(), "../../src/hardware_splicer/data");
    const files = readdirSync(at, { recursive: true }).filter((f) => /splice_maps?[\\/].*\.json$/.test(String(f)));
    const maps = files.map((f) => JSON.parse(readFileSync(resolve(at, String(f)), "utf8"))).filter((m) => m.modules);
    expect(maps.length).toBeGreaterThan(4);
    for (const width of [560, 700, 1100]) for (const n of [0, 3]) for (const m of maps) {
      const boards = boardsOf([{ key: "a", modules: m.modules }, { key: "b", modules: ROUTER }], { width, needs: () => n });
      const all = boards.flatMap((b) => Object.values(b.at));
      expect(all).toHaveLength(m.modules.length + ROUTER.length);
      for (let i = 0; i < all.length; i += 1) { expect(all[i].x).toBeGreaterThanOrEqual(0); expect(all[i].x + all[i].w).toBeLessThanOrEqual(width); for (let j = i + 1; j < all.length; j += 1) expect(over(all[i], all[j])).toBe(false); }
      for (const b of boards) for (const t of b.traces) expect(pathOf(t)).not.toMatch(/NaN|undefined/);
    }
  });
  it("has a sign for every kind of thing, and never a chip for what is none", () => {
    expect([signOf(["motor"]), signOf(["computer", "wifi"]), signOf(["gearbox"]), signOf(["something new"]), signOf()]).toEqual(["motor", "chip", "gear", "case", "case"]);
  });
  it("lights what is taken, says what it needs, and leads to what feeds it out of another device", async () => {
    const devices = [{ key: "d0", name: "printer", letter: "A", colour: "#111", modules: PRINTER }, { key: "d1", name: "router", letter: "B", colour: "#222", modules: ROUTER }];
    const parts = devices.flatMap((d) => d.modules.map((m) => ({ key: `${d.key}/${m.id}`, device: d.key, module: m.id, name: m.name.split(":")[0], fate: m.id === "motor" ? "used" : "unsaid" })));
    const need = (key, what, figures, join) => ({ key, title: key, state: join ? "not_known" : "open", need: { device: "printer", module: "motor", what, figures, sources: [] }, join });
    const [take, pick, join] = [vi.fn(), vi.fn(), vi.fn()];
    const { container } = render(<InsideMap devices={devices} parts={parts} rows={[need("n1", "power", { v: [12, 24], a_max: 1 }, { a: "Adapter of router" }), need("n2", "signal", {}, null)]} chosen={null} onTake={take} onPick={pick} onJoin={join} />);
    expect(screen.getByText("from Adapter (B)")).toBeInTheDocument();
    expect(container.querySelectorAll(".im-lead")).toHaveLength(1);
    expect(container.querySelector("[data-gives]")).toHaveTextContent("Adapter");
    const printer = within(screen.getByRole("region", { name: "Inside printer" }));
    await userEvent.click(printer.getByRole("button", { name: "Put the Carriage back" }));
    expect(take).toHaveBeenCalledWith(parts[1], false);
    await userEvent.click(printer.getByRole("button", { name: "a signal" }));
    expect(join).toHaveBeenCalledWith("n2");
    expect(container.querySelector('[data-hub="board"]')).toHaveTextContent("Main board");
  });
});
