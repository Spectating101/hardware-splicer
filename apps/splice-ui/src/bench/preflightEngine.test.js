import { describe, expect, it } from "vitest";
import { notACircuit, PREFLIGHT_SAMPLES, runBrowserPreflight } from "./preflightEngine.js";

// the shape of the owner's test box, which HS once called wrong sixteen times: its own supply, models and run in one file
const DECK = `* Test box: 12 V path
VAD  ad 0 DC 12.0 PULSE(0 12.0 1m 2m 1m 1 2)
RAD  ad jk 0.10
MQ1  jk g v12 v12 PQ
RG   g 0 10k
DZ   g v12 ZEN15
S1   v12 out ctl 0 RELAY
VCTL ctl 0 PULSE(0 1 30m 0.1m 0.1m 1 2)
IEL  v12 0 PULSE(0 0.06 20m 1m 1m 1 2)
RL   out 0 12
.model PQ PMOS(LEVEL=1 VTO=-1.9)
.model ZEN15 D(IS=1e-14 BV=15 IBV=5m)
.model RELAY SW(VT=0.5 VH=0.1 RON=0.05)
.tran 20u 120m UIC
.measure tran vout_min MIN v(out) FROM=40m TO=120m
.end`;

describe("a simulation file", () => {
  it("is not held to the rules of a panel netlist", () => {
    const got = runBrowserPreflight(DECK, "power_path.cir");
    expect(got.findings).toEqual([]);
    expect(got.summary.format_label).toBe("Simulation file (SPICE)");
    expect(got.claim_boundary).toMatch(/It did not run it/);
  });
  it("still shows what would keep it from running", () => {
    const got = runBrowserPreflight(DECK.replace(".model ZEN15 D(IS=1e-14 BV=15 IBV=5m)\n", "").replace("RL   out 0", "RL   ouy 0"), "power_path.cir");
    expect(got.findings.map((f) => f.rule).sort()).toEqual(["spice_loose_end", "spice_unknown_model"]);
  });
  it("leaves the check of a panel netlist as it was", () => {
    const sample = PREFLIGHT_SAMPLES.find((s) => s.id === "spice-sandbox-cheat");
    expect(runBrowserPreflight(sample.content, sample.filename).counts.error).toBeGreaterThan(2);
    expect(runBrowserPreflight(`${sample.content}\n.tran 1u 1m`, sample.filename).counts.error).toBeGreaterThan(2);
  });
});

it("refuses what is no circuit in a plain sentence", () => {
  expect(notACircuit("wiring.png", "\uFFFDPNG\u0000")).toMatch(/^wiring.png is a picture, and HS cannot read a circuit from that/);
  expect(notACircuit("frame.dxf", "0\nSECTION")).toMatch(/a drawing of a shape/);
  expect(notACircuit("noname", "a\u0000b")).toMatch(/is not a text file/);
  expect(notACircuit("machine.json", '{"bom": []}')).toMatch(/holds no circuit/);
  for (const s of PREFLIGHT_SAMPLES) expect(notACircuit(s.filename, s.content)).toBe("");
  expect(notACircuit("a.cir", DECK)).toBe("");
});
