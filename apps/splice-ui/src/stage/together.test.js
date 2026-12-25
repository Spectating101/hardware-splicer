import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { assembly, bodiesOf, groupsOf, times, wayAt } from "./together.js";

const body = (name, size, at) => { const m = new THREE.Mesh(new THREE.BoxGeometry(...size).translate(...at), new THREE.MeshStandardMaterial()); m.geometry.deleteAttribute("normal"); m.userData.name = `thing/${name}`; m.name = name.replace("/", ""); return m; };
const model = () => { const scene = new THREE.Group(); scene.add(body("base/wood", [300, 200, 10], [0, 0, 5]), body("wheel/plastic", [40, 40, 8], [100, 0, 14]), body("wheel/steel", [5, 5, 30], [100, 0, 20]), body("lamp/glass", [20, 20, 40], [-50, 50, 30])); return { scene }; };
const bodies = [{ label: "base", name: "Base", from: { kind: "make" } }, { label: "lamp", name: "Lamp", from: { kind: "buy" }, ntd: 40 }, { label: "wheel", name: "Wheel", from: { kind: "device", key: "d1" } }, { label: "cable", name: "Cable", from: { kind: "buy" } }];

describe("a whole and its parts", () => {
  it("reads the bodies by their label, in metres and upright, whatever they are made of", () => {
    const made = bodiesOf(model()); expect([...made.keys()]).toEqual(["base", "wheel", "lamp"]); expect(made.get("wheel")).toHaveLength(2);
    made.get("lamp")[0].geometry.computeBoundingBox(); const b = made.get("lamp")[0].geometry.boundingBox; expect(b.min.y).toBeCloseTo(0.01); expect(b.max.y).toBeCloseTo(0.05); expect(made.get("lamp")[0].geometry.attributes.normal).toBeDefined();
  });
  it("says where each part comes from, old things first, and does not hide what nobody has said", () => {
    expect(groupsOf([...bodies, { label: "x", name: "X" }]).map((g) => [g.id, g.bodies.length])).toEqual([["device d1", 1], ["make", 1], ["buy", 2], ["unsaid", 1]]);
  });
  it("lets every part arrive, and ends with all of them", () => {
    const t = times(5); expect(t[0][0]).toBe(0); expect(t.at(-1)[1]).toBeCloseTo(1); expect(t.every(([a, b]) => b > a)).toBe(true); expect(wayAt(t[2], 0)).toBe(0); expect(wayAt(t[2], 1)).toBe(1); expect(times(1)).toEqual([[0, 0.42]]);
  });
  it("puts it together and takes it apart by the same way", () => {
    const world = new THREE.Group(); const from = new THREE.Vector3(-4, 1, -3); const a = assembly(world, { made: bodiesOf(model()), bodies, starts: (g) => (g.kind === "device" ? from : new THREE.Vector3(2, 0, 2)), at: new THREE.Vector3(0, 0, 0), scale: 10 });
    const where = (l) => new THREE.Box3().setFromObject(a.parts.find((p) => p.b.label === l).hold).getCenter(new THREE.Vector3());
    expect(a.set(1)).toEqual([]); const home = where("wheel"); expect(home.x).toBeCloseTo(1); expect(where("base").y).toBeCloseTo(0.05);
    a.set(0); expect(where("wheel").distanceTo(from)).toBeLessThan(0.001); expect(where("lamp").distanceTo(where("base"))).toBeGreaterThan(0.3);
    expect(a.set(0.3).length).toBeGreaterThan(0); a.set(1); expect(where("wheel").distanceTo(home)).toBeLessThan(1e-6); expect(a.missing.map((b) => b.label)).toEqual(["cable"]);
  });
});
