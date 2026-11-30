import * as THREE from "three";

const TOKENS = {
  bg: ["--b-scene", "#0f1114"],
  floor: ["--b-scene-floor", "#15181c"],
  grid: ["--b-scene-grid", "#252a31"],
  grid2: ["--b-scene-grid-2", "#1d2127"],
  hemiSky: ["--b-scene-sky", "#dfe5ec"],
  edge: ["--b-scene-edge", "#090b0e"],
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
    floor: read(TOKENS.floor[0], TOKENS.floor[1]),
    grid: read(TOKENS.grid[0], TOKENS.grid[1]),
    grid2: read(TOKENS.grid2[0], TOKENS.grid2[1]),
    hemiSky: read(TOKENS.hemiSky[0], TOKENS.hemiSky[1]),
    edge: read(TOKENS.edge[0], TOKENS.edge[1]),
  };
}
