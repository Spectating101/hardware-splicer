import * as THREE from "three";

const TOKENS = {
  bg: ["--b-scene", "#0f1114"],
  paper: ["--b-paper", "#fbfbfa"],
  floor: ["--b-scene-floor", "#15181c"],
  grid: ["--b-scene-grid", "#252a31"],
  grid2: ["--b-scene-grid-2", "#1d2127"],
  hemiSky: ["--b-scene-sky", "#dfe5ec"],
  edge: ["--b-scene-edge", "#090b0e"],
  accent: ["--b-chosen", "#e0a800"],
  failed: ["--b-failed", "#f0645c"],
  power: ["--b-unknown", "#e0a43e"],
  part: ["--b-scene-part", "#c9c3b7"],
  servo: ["--b-scene-servo", "#2b2f35"],
  ring: ["--b-text-3", "#98a1ac"],
  flowData: ["--b-flow-data", "#3ebd86"],
  flowPower: ["--b-flow-power", "#e0a43e"],
  flowUsb: ["--b-flow-usb", "#7fd6d1"],
};

export function sceneTheme(el) {
  const target = el?.closest?.(".hs-bench") ?? el;
  const style = target && typeof getComputedStyle === "function" ? getComputedStyle(target) : null;
  const read = (prop, fallback) => {
    const raw = style?.getPropertyValue(prop) ?? "";
    const value = raw.trim() || fallback;
    return new THREE.Color(value.trim());
  };

  return {
    bg: read(TOKENS.bg[0], TOKENS.bg[1]),
    paper: read(TOKENS.paper[0], TOKENS.paper[1]),
    floor: read(TOKENS.floor[0], TOKENS.floor[1]),
    grid: read(TOKENS.grid[0], TOKENS.grid[1]),
    grid2: read(TOKENS.grid2[0], TOKENS.grid2[1]),
    hemiSky: read(TOKENS.hemiSky[0], TOKENS.hemiSky[1]),
    edge: read(TOKENS.edge[0], TOKENS.edge[1]),
    accent: read(TOKENS.accent[0], TOKENS.accent[1]),
    failed: read(TOKENS.failed[0], TOKENS.failed[1]),
    power: read(TOKENS.power[0], TOKENS.power[1]),
    part: read(TOKENS.part[0], TOKENS.part[1]),
    servo: read(TOKENS.servo[0], TOKENS.servo[1]),
    ring: read(TOKENS.ring[0], TOKENS.ring[1]),
    flowData: read(TOKENS.flowData[0], TOKENS.flowData[1]),
    flowPower: read(TOKENS.flowPower[0], TOKENS.flowPower[1]),
    flowUsb: read(TOKENS.flowUsb[0], TOKENS.flowUsb[1]),
  };
}
