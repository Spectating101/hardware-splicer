import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { outlineOf } from "./edge.js";
import { partsOf, plateOf } from "./plate.js";
import { joined, shapesAt } from "./shapes.js";

const box = () => { const g = new THREE.Group(); const m = new THREE.Mesh(new THREE.BoxGeometry(0.004, 0.002, 0.001)); m.position.set(0, 0.001, 0); g.add(m); return g; }; // 4 wide, 2 high, 1 deep, on its footprint
const how = { name: "A/b", offset: [0, 0, 0], rotate: [0, 0, 0], scale: [1, 1, 1] };
const boxOf = (o) => { const b = new THREE.Box3().setFromObject(o, true); return [...b.min.toArray(), ...b.max.toArray()].map((v) => Math.round(v * 1e5) / 100 + 0); };

describe("a board that the browser draws by itself", () => {
  it("puts the lines of an edge end to end, whichever way they were drawn, and tells the hole from the edge", () => {
    const { edge, holes: [hole] } = outlineOf([[[0, 0], [10, 0]], [[10, 5], [10, 0]], [[4, 1], [5, 1], [5, 2], [4, 2], [4, 1]], [[10, 5], [0, 5]], [[0, 5], [0, 0]]]);
    expect(edge).toHaveLength(4); expect(hole).toHaveLength(4); expect(hole).toContainEqual([5, 2]);
  });

  const box4 = (x, y, w, h) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]];
  it("does not draw an edge that is open, or a file with several boards in it, and says which", async () => {
    const open = [[[0, 0], [10, 0], [10, 5], [0, 5]]]; const two = [box4(0, 0, 40, 30), box4(50, 0, 20, 20)];
    expect(outlineOf(open).why).toMatch(/edge is not closed/); expect(outlineOf([...two, open[0]]).why).toMatch(/not closed/); expect(outlineOf([]).why).toMatch(/not closed/);
    expect(outlineOf(two).why).toMatch(/several pieces/);
    expect(outlineOf([box4(0, 0, 40, 30), box4(5, 5, 20, 20), box4(10, 10, 5, 5)]).why).toMatch(/several pieces/); // a board that lies in the cut-out of another
    expect(outlineOf([box4(0, 0, 40, 30), box4(30, 10, 20, 5)]).why).toMatch(/several pieces/); // a cut-out that runs over the edge
    expect(outlineOf([box4(0, 0, 40, 30), box4(5, 5, 5, 5), box4(20, 5, 5, 5)]).holes).toHaveLength(2);
    for (const edges of [open, two]) await expect(plateOf({ edges, bbox: { x: 0, y: 0, w: 70, h: 30 }, parts: [] })).rejects.toThrow(outlineOf(edges).why);
  });

  it("stands a part where KiCad stands it: moved, turned against the clock seen from above, and turned over under the board", async () => {
    const at = async (more, thickness) => boxOf((await partsOf({ thickness, parts: [{ ref: "U1", at: [20, 30], rotation: 0, layer: "F.Cu", shapes: [how], ...more }] }, async () => box()))[0]);
    expect(await at({})).toEqual([18, 0, 29.5, 22, 2, 30.5]);
    expect(await at({ rotation: 90 })).toEqual([19.5, 0, 28, 20.5, 2, 32]);
    expect(await at({ shapes: [{ ...how, offset: [5, 1, 0] }], rotation: 90 })).toEqual([18.5, 0, 23, 19.5, 2, 27]); // 5 to the right on the footprint is up the page once it is turned
    expect(await at({ layer: "B.Cu" })).toEqual([18, -3.6, 29.5, 22, -1.6, 30.5]);
    expect(await at({ layer: "B.Cu" }, 0.8)).toEqual([18, -2.8, 29.5, 22, -0.8, 30.5]); // under a thinner board it stands higher
  });

  it("leaves a part without a shape to be drawn as a block, and one that cannot be fetched too", async () => {
    const parts = [{ ref: "A", at: [0, 0], rotation: 0, layer: "F.Cu", shapes: [] }, { ref: "B", at: [0, 0], rotation: 0, layer: "F.Cu", shapes: [how] }];
    expect(await partsOf({ parts }, async () => { throw new Error("gone"); })).toEqual([]);
  });

  it("knows when no shapes were prepared at all", async () => {
    const at = (answer) => shapesAt("x/", async () => answer);
    expect(await at({ ok: true, json: async () => ({}) }).none()).toBe(true); expect(await at({ ok: false }).none()).toBe(true); expect(await at({ ok: true, json: async () => ({ "A/b": 5 }) }).none()).toBe(false);
  });

  it("makes one piece of all that has one colour, without moving it", () => {
    const red = new THREE.MeshStandardMaterial({ color: 0xff0000 }); const scene = new THREE.Group();
    for (const [x, m] of [[0, red], [1, red.clone()], [2, new THREE.MeshStandardMaterial({ color: 0x00ff00 })]]) { const o = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, 0.1), m); o.position.x = x; scene.add(o); }
    const was = boxOf(scene); const got = joined(scene);
    expect(got.children).toHaveLength(2); expect(boxOf(got)).toEqual(was);
  });
});
