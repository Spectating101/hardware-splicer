/**
 * The staging of a design nobody has staged yet: its own model with clear covers, and HS's simulation as light on the bodies it is about.
 * A lamp, relay or socket the program has switched on shines; a sensor or button is marked while it says something. What HS did not simulate stays as it is.
 */
import * as THREE from "three";
import { coversOf } from "../../bench/parts3d.js";
import { flow, want, ways } from "../kit/light.js";
import { acrylic } from "../kit/acrylic.js";
import { spot } from "../kit/stage.js";
import { line, step } from "../kit/story.js";

const KIND = { output: 0xffb14a, report: 0xffd23a, event: 0xb07bff, quantity: 0x3f9bff };
/** "When cat near: pump is on" is the run "Cat near": what is tried tells the runs apart, not what is asked each time. */
export const titleOf = (says) => { const w = says.split(":")[0].replace(/^when /i, "").trim(); return `${w[0]?.toUpperCase() ?? ""}${w.slice(1, 34)}`; };
export const about = {
  runs: (play) => play.runs.map((r) => { const rule = play.rules?.find((x) => x.id === r.rule); return { name: titleOf(rule?.says ?? r.rule), kind: r.faults?.length ? "cut" : "power", says: rule?.says ?? "" }; }),
  views: [["whole", "Whole"], ["front", "Front"], ["side", "Side"], ["top", "Top"]], start: 0,
  key: [["#ffb14a", "switched on by the program"], ["#b07bff", "a hand or a sensor"], ["#3f9bff", "a measured value"], ["#ff2a1c", "a rule broken"]],
  honest: "Computed by HS from the design's program in a simulated controller. The world round it is what the design declares, not measured. What does not shine was not simulated. Nothing is built.",
};

export function build(ctx) {
  const { stage, world, bodies, play } = ctx; const { soft, lamp } = stage;
  const units = [...bodies.values()].filter((b) => b.meshes.length).map((b) => { const box = new THREE.Box3(); b.meshes.forEach((m) => box.expandByObject(m)); return { key: b.name, box: { min: box.min.toArray(), max: box.max.toArray() }, cover: b.extras?.cover ?? null, size: box }; });
  const all = units.reduce((b, u) => b.union(u.size), new THREE.Box3()); const span = all.getSize(new THREE.Vector3()).length();
  const glass = [...coversOf(units, span)].flatMap((k) => bodies.get(k).meshes).map((m) => acrylic(m, lamp, soft));
  const wires = ways(bodies, world, { power: 0xff8a1c, charge: 0x2ee67f, low: 0xffd23a, data: 0x3f9bff, signal: 0xb07bff, ground: 0x5f86ad }, soft);
  stage.mat(); stage.dust();
  // a signal's bodies, by the label the model gives them
  const label = (name) => { const parts = name.split("/"); return (parts.length > 2 ? parts[1] : parts[0]).replace(/[-.]\d+$/, ""); };
  const lights = Object.entries(play.signals ?? {}).map(([name, s]) => {
    const wanted = new Set((s.paths?.flatMap((p) => (s.body === "acts" ? p.to.bodies : p.from.bodies)) ?? []).concat(s.bodies ?? []).map((b) => play.bodies?.[b]?.label ?? b));
    const mine = [...bodies.values()].filter((b) => wanted.has(label(b.name))); const box = new THREE.Box3(); mine.forEach((b) => b.meshes.forEach((m) => box.expandByObject(m)));
    if (!mine.length) return { name, s, mine, at: 0 };
    const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: spot(), color: new THREE.Color(KIND[s.kind] ?? KIND.report).multiplyScalar(1.4), blending: THREE.AdditiveBlending, transparent: true, opacity: 0, depthWrite: false, depthTest: false }));
    box.getCenter(glow.position); glow.userData.size = Math.max(0.16, box.getSize(new THREE.Vector3()).length() * 0.8); glow.scale.setScalar(glow.userData.size); glow.renderOrder = 30; stage.scene.add(glow);
    return { name, s, mine, glow, box, at: 0 };
  });
  if (soft) stage.plain(world, new Set(glass));
  const c = all.getCenter(new THREE.Vector3()); const k = span * 1.28; const from = (x, y, z) => { const d = new THREE.Vector3(x, y, z).normalize().multiplyScalar(k); return [[c.x + d.x, c.y + d.y, c.z + d.z], c.toArray()]; };
  const VIEWS = { whole: from(-0.32, 0.5, 1), front: from(0, 0.12, 1), side: from(1, 0.2, 0.05), top: from(0, 1, 0.12) };
  let broke = false;
  return {
    apply(t) {
      const run = ctx.run(); let big = ""; let small = "";
      for (const l of lights) {
        l.on = l.s.kind === "quantity" ? 0 : step(run, l.name, t);
        if (l.s.kind === "quantity" && run.tracks[l.name]?.line?.length > 1) { const v = line(run, l.name, t); big ||= `${v.toFixed(Math.abs(v) < 10 ? 2 : 1)} ${l.s.unit === "percent" ? "%" : l.s.unit ?? ""}`.trim(); small ||= l.s.says; }
      }
      if (!big) { const act = lights.filter((l) => l.s.kind === "output"); const on = act.find((l) => l.on); big = act.length ? (on ? "On" : "Off") : ""; small = (on ?? act[0])?.s.says ?? ""; }
      const fault = (run.faults ?? []).find((f) => f.t != null && t >= f.t); stage.redden(Boolean(fault) && !broke, Boolean(fault)); broke = Boolean(fault);
      for (const l of lights) { l.bad = Boolean(fault?.signals?.includes(l.name)); }
      want(wires, 0, 0);
      return { big, small: fault ? fault.says : small, over: Boolean(fault) };
    },
    frame(dt, pace) {
      flow(wires, dt, pace);
      for (const l of lights) { if (!l.glow) continue; const to = l.bad ? 1 : l.on ? 0.85 : 0; l.at += (to - l.at) * (1 - Math.exp(-dt * 9)); l.glow.material.opacity = l.at * (l.bad ? 0.7 + 0.3 * Math.sin(stage.clock.value * 7) : 1); l.glow.material.color.set(l.bad ? 0xff2a1c : KIND[l.s.kind] ?? KIND.report).multiplyScalar(1.4); l.mine.forEach((b) => b.meshes.forEach((m) => { if (glass.includes(m) || !m.material.emissive) return; m.material.emissive.set(l.bad ? 0xff2a1c : KIND[l.s.kind] ?? KIND.report); m.material.emissiveIntensity = Math.max(m.userData.lit === stage.clock.value ? m.material.emissiveIntensity : 0, l.at * 0.9); m.userData.lit = stage.clock.value; })); }
    },
    eye: () => "whole", view: (name) => VIEWS[name], begin() { broke = false; stage.redden(false, false); }, casing: (on) => glass.forEach((m) => { m.visible = on; }),
    names: lights.filter((l) => l.glow).map((l) => [l.s.says, new THREE.Vector3(l.glow.position.x, l.box.max.y, l.glow.position.z)]),
  };
}
