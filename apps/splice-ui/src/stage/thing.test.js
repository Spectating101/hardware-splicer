import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { roughBox, roughMachine } from "./rough.fixture.js";
import { contactOf, leadEnd, outside, pinsOf, readThing, runsNow, turnTo, wayOut } from "./thing.js";

describe("a device read from its file", () => {
  const thing = readThing(roughMachine());
  it("puts bodies together by the word of the map, not by what they hang on", () => {
    expect([...thing.parts.keys()].sort()).toEqual(["head", "lamp", "slide", "supply"]);
    expect(thing.parts.get("slide").meshes.map((m) => m.name)).toEqual(["Rod", "Slide", "Motor"]);
    expect(thing.parts.get("head").tops.map((o) => o.name)).toEqual(["Head"]);
    expect(thing.covers.map((c) => c.mesh.name)).toEqual(["Shell"]);
  });
  it("finds the contact a need stands at by the map's own words", () => {
    expect(contactOf(thing.parts.get("slide"), "Two motor wires", true)?.by).toBe("two motor wires");
    expect(contactOf(thing.parts.get("slide"), "two motor wires", false)).toBeNull();
    expect(contactOf(readThing(roughBox()).parts.get("adapter"), "said otherwise", false)?.by).toBe("round plug"); // the only one there is
    expect(contactOf(undefined, "x", true)).toBeNull();
  });
  it("runs a part in its device while what feeds it is there, and outside only when something feeds it", () => {
    expect(runsNow(thing, "slide")).toBe(true);
    expect(runsNow(thing, "slide", { out: new Set(["supply"]) })).toBe(false);
    expect(runsNow(thing, "slide", { out: new Set(["slide"]) })).toBe(false);
    expect(runsNow(thing, "slide", { out: new Set(["slide"]), fed: new Set(["slide"]) })).toBe(true);
    expect(runsNow(thing, "lamp", { still: true })).toBe(false);
  });
  it("lets the rest run on with a plug out only where HS says that it works", () => {
    const pulled = new Set(["lamp"]); expect(runsNow(thing, "slide", { pulled, rest: "works" })).toBe(true); expect(runsNow(thing, "lamp", { pulled, rest: "works" })).toBe(false);
    for (const rest of ["works less well", "stops", "not known", "depends on the model", ""]) expect(runsNow(thing, "slide", { pulled, rest })).toBe(false);
  });
  it("puts the probes where the file draws the places, one of them on the ground, and nowhere else", () => {
    const box = readThing(roughBox()).parts.get("adapter"); expect(pinsOf(box, "Round plug", false).pins.map((p) => p.name)).toEqual(["12 V, inside", "ground, outside"]);
    expect(pinsOf(box, "said otherwise", false)).toBeNull(); expect(pinsOf(thing.parts.get("slide"), "two motor wires", true)).toBeNull(); expect(pinsOf(undefined, "x", true)).toBeNull();
  });
  it("takes the free end of a part's own lead where the map names no contact", () => {
    const lead = { is: "motor", part: "slide", to: "slide", from: "board", node: new THREE.Object3D(), frame: new THREE.Matrix4(), d: 0.002, at: [[0.4, 0, 0.3], [0.2, 0.05, 0.1], [-0.18, 0.06, 0.02]].map((p) => new THREE.Vector3(...p)) };
    const end = leadEnd(thing.parts.get("slide"), [lead]); expect(end.at.toArray()).toEqual([0.4, 0, 0.3]); expect(end.dir.x).toBeGreaterThan(0); expect(leadEnd(thing.parts.get("lamp"), [lead])).toBeNull();
  });
  it("draws only the outer faces of a clear wall, and keeps the whole body for a cut", () => {
    const g = new THREE.BoxGeometry(); const green = new Float32Array(g.attributes.position.count * 3); for (let i = 0; i < 4; i += 1) green[i * 3 + 1] = 1; g.setAttribute("color", new THREE.BufferAttribute(green, 3)); // one side of the box
    const seen = outside(g); expect(seen.index.count).toBe(30); expect(seen.userData.whole).toBe(g); expect(g.index.count).toBe(36); const plain = new THREE.BoxGeometry(); expect(outside(plain)).toBe(plain);
  });
  it("never draws what must not be opened, and offers it to nobody", () => {
    const file = roughMachine(); file.parser.json.asset.extras.danger = { modules: ["supply"], says: "High voltage inside" }; const t = readThing(file);
    expect(t.danger.says).toBe("High voltage inside"); expect(t.parts.get("supply")?.meshes ?? []).toEqual([]); expect(t.runs.some((r) => r.part === "supply")).toBe(false); const seen = []; t.root.traverse((o) => { if (o.name === "Supply") seen.push(o.visible); }); expect(seen).toEqual([false]);
  });
  it("turns each body about its own axle, as often as its own size asks", () => {
    const node = () => new THREE.Object3D(); const y = new THREE.Vector3(0, 1, 0);
    const plate = { node: node(), axis: y, ratio: 1, rest: new THREE.Quaternion() }; const ring = { node: node(), axis: y, ratio: 0.5, rest: new THREE.Quaternion() }; turnTo([plate, ring], 0.25);
    expect(plate.node.quaternion.angleTo(new THREE.Quaternion())).toBeCloseTo(Math.PI / 2); expect(ring.node.quaternion.angleTo(new THREE.Quaternion())).toBeCloseTo(Math.PI / 4); turnTo([plate, ring], 1); expect(plate.node.quaternion.angleTo(new THREE.Quaternion())).toBeCloseTo(0); expect(ring.node.quaternion.angleTo(new THREE.Quaternion())).toBeCloseTo(Math.PI);
  });
  it("knows which clip and which light belong to which part", () => {
    expect(thing.clips.map((c) => c.part)).toEqual(["slide"]);
    expect(thing.lit).toHaveLength(1);
    expect(thing.lit[0].clip).toBe("slide");
  });
  it("never plays a clip that is only the way of a part, and keeps it to look places up", () => { expect(thing.clips.map((c) => c.clip.name)).toEqual(["slide"]); expect(thing.rails.get("slide").name).toBe("slide/way"); });
  it("takes a part along the way the file gives, else up and out to the front", () => {
    const size = new THREE.Vector3(0.4, 0.2, 0.3);
    expect(wayOut(thing.parts.get("slide"), size)).toHaveLength(3);
    const own = wayOut(thing.parts.get("head"), size); expect(own.at(-1).y).toBeGreaterThan(size.y); expect(own.at(-1).z).toBeGreaterThan(0);
  });
  it("turns places given in the device's metres into the frame of a body that carries a scale", () => {
    const f = roughBox(); const o = f.scene.children[2]; o.scale.setScalar(0.001); o.geometry.scale(1000, 1000, 1000);
    const c = readThing(f).parts.get("adapter").contacts[0]; const back = c.at.clone().applyMatrix4(c.node.matrixWorld);
    expect(back.distanceTo(new THREE.Vector3(0.17, 0.02, 0.06))).toBeLessThan(1e-6);
    expect(c.dir.clone().transformDirection(c.node.matrixWorld).z).toBeCloseTo(1);
  });
});
