import { afterEach, describe, expect, it } from "vitest";
import * as THREE from "three";
import { sceneTheme } from "./sceneTheme.js";

afterEach(() => {
  document.body.innerHTML = "";
});

describe("sceneTheme", () => {
  it("returns default THREE.Color instances when no CSS custom properties are set", () => {
    const bench = document.createElement("div");
    bench.className = "hs-bench";
    const host = document.createElement("div");
    bench.appendChild(host);
    document.body.appendChild(bench);

    const theme = sceneTheme(host);

    for (const color of Object.values(theme)) {
      expect(color).toBeInstanceOf(THREE.Color);
    }
    expect(theme.bg.getHex()).toBe(0x0f1114);
    expect(theme.floor.getHex()).toBe(0x15181c);
    expect(theme.grid.getHex()).toBe(0x252a31);
    expect(theme.grid2.getHex()).toBe(0x1d2127);
    expect(theme.hemiSky.getHex()).toBe(0xdfe5ec);
    expect(theme.edge.getHex()).toBe(0x090b0e);
    expect(theme.accent.getHex()).toBe(0x3ebd86);
    expect(theme.failed.getHex()).toBe(0xf0645c);
    expect(theme.power.getHex()).toBe(0xe0a43e);
    expect(theme.part.getHex()).toBe(0xc9c3b7);
    expect(theme.servo.getHex()).toBe(0x2b2f35);
    expect(theme.ring.getHex()).toBe(0x98a1ac);
    expect(theme.flowData.getHex()).toBe(0x3ebd86);
    expect(theme.flowPower.getHex()).toBe(0xe0a43e);
    expect(theme.flowUsb.getHex()).toBe(0x7fd6d1);
  });

  it("reads --b-scene and semantic tokens from the enclosing .hs-bench element", () => {
    const bench = document.createElement("div");
    bench.className = "hs-bench";
    bench.style.setProperty("--b-scene", "#ffffff");
    bench.style.setProperty("--b-accent", "#2550f5");
    bench.style.setProperty("--b-failed", "#cf2f35");
    bench.style.setProperty("--b-unknown", "#9a6200");
    bench.style.setProperty("--b-scene-part", "#b4ada0");
    bench.style.setProperty("--b-scene-servo", "#2b2f35");
    bench.style.setProperty("--b-text-3", "#5f6670");
    bench.style.setProperty("--b-flow-data", "#2550f5");
    bench.style.setProperty("--b-flow-power", "#c27c00");
    bench.style.setProperty("--b-flow-usb", "#0e7490");
    const host = document.createElement("div");
    bench.appendChild(host);
    document.body.appendChild(bench);

    const theme = sceneTheme(host);

    expect(theme.bg).toBeInstanceOf(THREE.Color);
    expect(theme.bg.getHex()).toBe(0xffffff);
    expect(theme.floor.getHex()).toBe(0x15181c);
    expect(theme.edge.getHex()).toBe(0x090b0e);
    expect(theme.accent.getHex()).toBe(0x2550f5);
    expect(theme.failed.getHex()).toBe(0xcf2f35);
    expect(theme.power.getHex()).toBe(0x9a6200);
    expect(theme.part.getHex()).toBe(0xb4ada0);
    expect(theme.servo.getHex()).toBe(0x2b2f35);
    expect(theme.ring.getHex()).toBe(0x5f6670);
    expect(theme.flowData.getHex()).toBe(0x2550f5);
    expect(theme.flowPower.getHex()).toBe(0xc27c00);
    expect(theme.flowUsb.getHex()).toBe(0x0e7490);
  });

  it("falls back to reading from the element itself when not inside .hs-bench", () => {
    const host = document.createElement("div");
    host.style.setProperty("--b-scene-floor", "#112233");
    document.body.appendChild(host);

    const theme = sceneTheme(host);

    expect(theme.floor.getHex()).toBe(0x112233);
    expect(theme.bg.getHex()).toBe(0x0f1114);
  });
});
