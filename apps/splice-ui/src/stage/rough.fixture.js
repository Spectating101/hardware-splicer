/** Two rough devices out of plain bodies, in the form the stage reads: for tests, and to try the stage while a real model is being drawn. Never shown to a person. */
import * as THREE from "three";

const body = (name, size, at, colour, extras = {}, material = "grey") => {
  const m = new THREE.Mesh(new THREE.BoxGeometry(...size), new THREE.MeshStandardMaterial({ color: colour, roughness: 0.4, metalness: 0.3 })); m.material.name = material; m.name = name; m.position.set(...at); m.userData = extras; return m;
};
const file = (scene, animations, extras) => { for (const c of animations) c.userData = c.userData ?? {}; return { scene, animations, parser: { json: { asset: { extras } } } }; };

/** A thing with a slide that runs on a rod, a head that rides on it but is another part, a lamp, a supply inside, a shell. */
export function roughMachine() {
  const s = new THREE.Group();
  s.add(body("Shell", [0.44, 0.16, 0.3], [0, 0.08, 0], 0xcccccc, { cover: true }, "glass shell"), body("Base", [0.42, 0.01, 0.28], [0, 0.005, 0], 0x333333));
  const rod = body("Rod", [0.38, 0.008, 0.008], [0, 0.09, 0.02], 0xdddddd, { module: "slide", out: [[0, 0.14, 0], [0, 0.18, 0.25]] });
  const slide = body("Slide", [0.05, 0.03, 0.05], [0, 0.09, 0.02], 0x3366aa, { module: "slide" }); slide.add(body("Head", [0.03, 0.03, 0.04], [0, -0.02, 0], 0xaa3333, { module: "head" }));
  const motor = body("Motor", [0.03, 0.03, 0.04], [-0.18, 0.06, 0.02], 0x999999, { module: "slide", contacts: [{ by: "two motor wires", is: "needs", at: [-0.18, 0.05, 0.05], dir: [0, 0, 1] }] });
  const supply = body("Supply", [0.07, 0.04, 0.12], [0.15, 0.03, -0.06], 0x222222, { module: "supply", runs: [{ is: "supply", from: "supply", to: "slide", at: [[0.12, 0.05, -0.02], [0, 0.03, 0.05], [-0.16, 0.05, 0.05]], d: 0.004 }], contacts: [{ by: "output plug", is: "offers", at: [0.12, 0.05, 0.01], dir: [0, 0, 1] }] });
  const lamp = body("Lamp", [0.2, 0.006, 0.01], [0, 0.13, -0.05], 0x88ffcc, { module: "lamp", glow: { colour: "#8fffd0", power: 1, with: "slide" } });
  s.add(rod, slide, motor, supply, lamp);
  const clip = new THREE.AnimationClip("slide", 2, [new THREE.VectorKeyframeTrack("Slide.position", [0, 1, 2], [-0.14, 0.09, 0.02, 0.14, 0.09, 0.02, -0.14, 0.09, 0.02])]); clip.userData = { module: "slide" };
  const way = new THREE.AnimationClip("slide/way", 1, [new THREE.VectorKeyframeTrack("Slide.position", [0, 1], [-0.14, 0.09, 0.02, 0.14, 0.09, 0.02])]); way.userData = { module: "slide", by: "way", mm: 280 };
  return file(s, [clip, way], { device: "machine", feeds: "supply", says: "A rough machine", assumed: ["everything"] });
}

/** A small box with its adapter beside it, which offers a supply at its plug. */
export function roughBox() {
  const s = new THREE.Group(); s.add(body("Case", [0.2, 0.04, 0.14], [0, 0.02, 0], 0xcccccc, { cover: true }, "glass shell"), body("Board", [0.17, 0.004, 0.11], [0, 0.012, 0], 0x1d5c3a, { module: "board" }));
  s.add(body("Adapter", [0.05, 0.04, 0.07], [0.17, 0.02, 0.02], 0x111111, { module: "adapter", contacts: [{ by: "round plug", is: "offers", at: [0.17, 0.02, 0.06], dir: [0, 0, 1], pins: [["ground, outside", [0.17, 0.02, 0.062]], ["12 V, inside", [0.17, 0.02, 0.06]]] }] }));
  return file(s, [], { device: "box", feeds: "adapter", says: "A rough box", assumed: ["everything"] });
}
