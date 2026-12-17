import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import FieldDeckScene, { EvidenceRows } from "./FieldDeckScene.jsx";
import {
  bracketPath, pairMovedFeatures, repelPins, changeSummary, cullIsolatedChains, dimmedColor, oldRevisionCaption, totalChainLength, chooseTier, classifyPart, closedEdgeLoops, convexHull, countClippedItems,
  cullCoincidentChains, DEFAULT_EXPLODE, diffAccentChains, DIFF_COLORS, dimensionLabel, evidenceCells,
  explodeGroupOffsets, FIELDDECK_NARROW, footprintDelta, formatEvidenceSource, formatEvidenceValue, ghostOutlineLoops,
  indexFielddeck, materialSpec, meshDeltaLabel, meshMeasures, nearestPoint, placeBesideEndpoint, placeCallouts,
  placeRoutingLabel, projectedFitScale, rowForNode, rowsForMode, selectedPartKeys, simplifyEdgeChain,
  toggleFielddeckSheet, weldEdgeChains,
  apertureFromSection, footprintDeltaPair, linearDimension, tightestSide,
  pointInPolygon, polygonArea, projectedSideDistances, sectionSegments, vertexCentroid, weldSectionLoops,
  apertureSizeLabel, coverDetail, coverHeadline, shortPartName, fanPinsAbovePill, perHalfCover, seamLabel, sideCoverLabel, standoffPairingLabel,
} from "./fielddeckLogic.js";

const stageMock = vi.hoisted(() => ({ load: vi.fn(), create: vi.fn() }));
const FIELDDECK = {
  projectId: "cyberdeck-real-trial-20261020",
  manifest: {
    schema: "hardware_splicer.scene_manifest.v1",
    project_id: "cyberdeck-real-trial-20261020",
    title: "Fielddeck display swap",
    subtitle: "7-inch → 5-inch",
    revisions: [
      { id: "7", label: "7-inch", glb: "7.glb", parts: "7.json" },
      { id: "5", label: "5-inch", glb: "5.glb", parts: "5.json" },
    ],
    compare: { base: "7", target: "5" },
    focus: { part_id: "display", label: "Display" },
    tour: [
      { label: "Display stack", select: "display", explode: 1 },
      { label: "Cable (DSI)", select: "display-ribbon", explode: 0.45 },
      { label: "Changed parts", select: null, revision: "compare", explode: 1, diff: "changed" },
    ],
  },
};
vi.mock("three", () => ({}));
vi.mock("./fielddeckStage.js", () => ({
  loadFielddeck: stageMock.load,
  createFielddeckStage: stageMock.create,
  disposeFielddeck: vi.fn(),
}));

function part(part_id, node_name, geometry_basis, extra = {}) {
  return {
    part_id, node_name, geometry_basis, label: part_id, bom_line: part_id,
    evidence: [], explode_vector_mm: [0, 0, 10], ...extra,
  };
}
const meshBounds = (value) => ({ field: "mesh_bounds_mm", state: "computed", value });
const sides = {
  "7": {
    parts: [
      part("display", "PANEL_7", "vendor_step", { label: "7-inch panel" }),
      part("tray", "Tray", "custom", {
        label: "Rear tray", explode_derived: true, evidence: [meshBounds([0, 0, 0, 40, 30, 5])],
      }),
    ],
    blockers: [{ part_id: "display", reason: "Check pilot hole engagement" }],
    interfaces: [{
      interface_id: "display-ribbon", label: "DSI FFC", from_part_id: "pi4-dsi", to_part_id: "display",
      open_checks: ["pin_mapping_unknown", "connector_retention_unknown"],
    }],
  },
  "5": {
    parts: [
      part("display", "Panel 5", "vendor_step", {
        label: "Touch Display 2, 5-inch · nominal only",
        evidence: [{ field: "physical_fit", state: "unknown", value: null }],
      }),
      part("pi4-dsi", "pi4_dsi", "envelope", { label: "Pi DSI port" }),
      part("tray", "Tray", "custom", {
        label: "Rear tray", explode_derived: true, evidence: [meshBounds([1, 0, 0, 39, 30, 6])],
      }),
    ],
    blockers: [
      { part_id: "display", reason: "Display lug thread/engagement nominal only" },
      { interface_id: "display-ribbon", reason: "pin_mapping_unknown" },
    ],
    interfaces: [{
      interface_id: "display-ribbon", label: "DSI FFC", from_part_id: "pi4-dsi", to_part_id: "display",
      open_checks: ["pin_mapping_unknown", "signal_voltage_unknown"],
    }],
    revision_diff: {
      status: "available",
      counts: { added: 1, changed: 1, removed: 1, unchanged: 1 },
      nodes: [
        { node_name: "PANEL_7", occurrence: 1, status: "removed" },
        { node_name: "Panel 5", occurrence: 1, status: "added" },
        { node_name: "pi4_dsi", occurrence: 1, status: "unchanged" },
        { node_name: "Tray", occurrence: 1, status: "changed" },
      ],
    },
  },
};

describe("Fielddeck state and mapping", () => {
  const index = indexFielddeck(sides);

  it("uses added teal only on the edges of a matte vendor part", () => {
    expect(materialSpec("vendor_step", "added")).toMatchObject({
      color: 0x9c9ea0, roughness: 0.86, metalness: 0, creaseColor: 0x1a1d22, edgeColor: 0x2dd4bf,
    });
    expect(materialSpec("vendor_step", "unchanged", true)).toMatchObject({ color: 0x8a8d90, creaseOpacity: 0.25 });
    expect(materialSpec("custom", "unchanged", true)).toMatchObject({ color: 0x9a9894 });
    expect(materialSpec("proxy", "unchanged", true).color).toBe(dimmedColor(0xa6a098));
    expect(materialSpec("custom", "changed")).toMatchObject({ color: 0xcec3b0, edgeColor: 0xa78bfa });
    expect(materialSpec("donor_cad", "added")).toEqual(materialSpec("vendor_step", "added"));
    expect(materialSpec("measured")).toMatchObject({ color: 0xe4e2dc, creaseOpacity: 1 });
    expect(materialSpec("proxy").hatch).toEqual({ angle: 45, spacing: 8, contrast: 0.1 });
    for (const basis of ["custom", "vendor_step", "envelope", "proxy", "unknown", "measured", "donor_cad"]) {
      for (const delta of Object.keys(DIFF_COLORS)) {
        const { color, creaseColor, edgeColor } = materialSpec(basis, delta);
        expect([color, creaseColor, edgeColor]).not.toContain(0xf59e0b);
        expect([color, creaseColor]).not.toContain(0x2dd4bf);
      }
    }
  });

  it("requires an instrument and date for the exact measured feature", () => {
    const feature = { geometry_basis: "measured", feature_id: "lip" };
    const record = { state: "measured", feature_id: "lip", instrument: "caliper", date: "2026-11-19" };
    expect(classifyPart({ ...feature, evidence: [record] }).basis).toBe("measured");
    expect(classifyPart({ ...feature, evidence: [{ ...record, feature_id: "foot" }] }).basis).toBe("unknown");
    expect(classifyPart({ geometry_basis: "custom", evidence: [record] }).basis).toBe("custom");
    expect(classifyPart({ geometry_basis: "donor_cad", node_name: "REFERENCE_ENVELOPE_DONOR" }).basis).toBe("envelope");
  });

  it("chooses one tier from the first 60 timings and uses a strict p90 threshold", () => {
    const times = Array(60).fill(14);
    times.fill(20, 0, 6);
    expect(chooseTier(times.slice(0, 59))).toBe("standard");
    expect(chooseTier([...times, ...Array(60).fill(99)])).toBe("standard");
    times[6] = 14.01;
    expect(chooseTier(times)).toBe("reduced");
    expect(chooseTier(times, "high")).toBe("standard");
    expect(chooseTier(times, "reduced")).toBe("reduced");
  });

  it("welds reversed and near endpoints into a continuous chain and retains its turn", () => {
    const [chain] = weldEdgeChains([0, 0, 0, 1.009, 0.02, 0, 2, 0, 0, 1.011, 0.02, 0, 2, 0, 0, 2, 2, 0]);
    expect(chain).toEqual([[0, 0, 0], [1.009, 0.02, 0], [2, 0, 0], [2, 2, 0]]);
    expect(simplifyEdgeChain(chain)).toEqual([[0, 0, 0], [2, 0, 0], [2, 2, 0]]);
  });

  it("culls coincident runs across tessellation splits and keeps small real changes", () => {
    const chain = [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]];
    const current = [
      0, 0, 0, 1, 0, 0, 2, 0, 0, 1, 0, 0,
      2, 0, 0, 2, 1.95, 0, 2, 2.04, 0, 0, 2.04, 0,
    ];
    expect(cullCoincidentChains([chain], current)).toEqual([chain.slice(1)]);
    expect(cullCoincidentChains([[[0, 0, 0], [2, 0, 0]]], [1, -1, 0, 1, 1, 0]))
      .toEqual([[[0, 0, 0], [2, 0, 0]]]);
    const bump = [[0, 0, 0], [1, 0.1, 0], [2, 0, 0]];
    expect(cullCoincidentChains([bump], current, { simplify: true })).toEqual([bump]);
  });

  it("reports only sidecar mesh evidence in a changed part's summary", () => {
    const compare = { base: "7", target: "5" };
    expect(changeSummary(index, index.byKey.get("5:part:tray"), compare)).toEqual({
      title: "Changed from 7-inch revision", bounds: "Bounds · dX −2.00 · dY 0.00 · dZ +1.00 mm", mesh: null,
    });
    expect(changeSummary(index, index.byKey.get("5:part:display"), compare)).toBeNull();
    expect(changeSummary(indexFielddeck({ "5": sides["5"] }), index.byKey.get("5:part:tray"), compare))
      .toEqual({ title: "Changed from 7-inch revision", bounds: null, mesh: null });
  });

  it("says outer bounds are unchanged and adds computed mesh deltas from both revisions", () => {
    const compare = { base: "7", target: "5" };
    const same = structuredClone(sides);
    same["5"].parts.find(({ part_id }) => part_id === "tray").evidence = [meshBounds([0, 0, 0, 40, 30, 5.004])];
    const sameIndex = indexFielddeck(same);
    const stats = new Map([
      ["7:part:tray", { volume: 12000, area: 3000 }], ["5:part:tray", { volume: 10750, area: 3012.5 }],
    ]);
    expect(changeSummary(sameIndex, sameIndex.byKey.get("5:part:tray"), compare, stats)).toEqual({
      title: "Changed from 7-inch revision", bounds: "Outer bounds unchanged · mesh differs",
      mesh: "ΔV −1.25 cm³ · ΔA +0.13 cm²",
    });
    expect(meshDeltaLabel({ volume: 5, area: 5 }, { volume: 5.001, area: 5 })).toBe("ΔV 0.00 cm³ · ΔA 0.00 cm²");
    expect(meshDeltaLabel(undefined, { volume: 1, area: 1 })).toBeNull();
  });

  it("measures a closed mesh by signed tetrahedra and triangle area", () => {
    // A 10 mm cube, outward-wound, indexed.
    const positions = [0, 0, 0, 10, 0, 0, 10, 10, 0, 0, 10, 0, 0, 0, 10, 10, 0, 10, 10, 10, 10, 0, 10, 10];
    const index = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6, 3, 0, 4, 3, 4, 7];
    const { volume, area } = meshMeasures(positions, index);
    expect(volume).toBeCloseTo(1000);
    expect(area).toBeCloseTo(600);
    const flat = index.flatMap((i) => positions.slice(i * 3, i * 3 + 3));
    expect(meshMeasures(flat).volume).toBeCloseTo(1000);
  });

  it("reduces a removed part's ghost to its outer loop and one inner loop", () => {
    const rect = (x0, y0, x1, y1, z) => [
      x0, y0, z, x1, y0, z, x1, y0, z, x1, y1, z, x1, y1, z, x0, y1, z, x0, y1, z, x0, y0, z,
    ];
    const positions = [
      ...rect(0, 0, 100, 60, 5), ...rect(0, 0, 100, 60, 4), // glass top and its stacked copy
      ...rect(5, 5, 95, 55, 2), // bezel or PCB loop
      ...rect(10, 10, 20, 20, 1), // a smaller inner loop beyond the cap
      ...rect(30, 30, 32, 32, 1), // 8 mm island
      0, 0, 0, 50, 0, 0, // an open tab edge
    ];
    expect(closedEdgeLoops(positions)).toHaveLength(5);
    const loops = ghostOutlineLoops(positions);
    expect(loops).toHaveLength(2);
    expect(loops[0]).toHaveLength(5);
    expect(loops[0].every(([, , z]) => z === 5)).toBe(true);
    expect(loops[1].every(([, , z]) => z === 2)).toBe(true);
    expect(ghostOutlineLoops(positions, { stacked: true }).map((loop) => loop[0][2])).toEqual([5, 4]);
    expect(ghostOutlineLoops(positions, { maxChains: 1 })).toHaveLength(1);
    expect(ghostOutlineLoops([0, 0, 0, 1, 0, 0])).toEqual([]);
  });

  it("keeps change colour on the outline and large loops and leaves slots, rims and short chains in ink", () => {
    const circle = Array.from({ length: 16 }, (_, i) => {
      const a = (i / 16) * Math.PI * 2;
      const b = ((i + 1) / 16) * Math.PI * 2;
      return [2 * Math.cos(a), 2 * Math.sin(a), 0, 2 * Math.cos(b), 2 * Math.sin(b), 0];
    }).flat();
    const rect = (x0, y0, x1, y1) => [x0, y0, 5, x1, y0, 5, x1, y0, 5, x1, y1, 5, x1, y1, 5, x0, y1, 5, x0, y1, 5, x0, y0, 5];
    const positions = [
      ...rect(0, 0, 100, 60), // outer boundary
      ...rect(10, 10, 60, 40), // large opening: 25% of the bounds
      ...rect(70, 10, 74, 30), // vent slot
      90, 80, 0, 90, 80, 6, // a short free-standing edge
      50, 50, 10, 55, 50, 10, // 5 mm chain
      ...circle,
    ];
    const kept = diffAccentChains(positions, [100, 60, 5]);
    expect(kept).toHaveLength(2);
    expect(kept.every((chain) => chain.length === 5)).toBe(true);
    expect(kept.map((chain) => Math.max(...chain.map(([x]) => x)))).toEqual(expect.arrayContaining([100, 60]));
  });

  it("drops isolated old-revision specks and names the old revision by what is drawn", () => {
    const speck = [[0, 0, 0], [1, 0, 0]];
    const joined = [[1, 0, 0], [1, 1, 0]];
    const arc = [[10, 0, 0], [20, 0, 0], [20, 15, 0]];
    expect(cullIsolatedChains([speck, joined, arc])).toEqual([speck, joined, arc]);
    expect(cullIsolatedChains([speck, arc])).toEqual([arc]);
    expect(totalChainLength([arc])).toBe(25);
    const before = { volume: 12000 };
    const after = { volume: 11450 };
    expect(oldRevisionCaption(25, before, after)).toBe("old revision dashed · ΔV −0.55 cm³ · computed");
    expect(oldRevisionCaption(12, before, after)).toBe("old revision coincident · ΔV −0.55 cm³ · computed");
    expect(oldRevisionCaption(0)).toBe("old revision coincident");
    expect(oldRevisionCaption(12, before, after, 4)).toBe("old outline coincides except standoffs · ΔV −0.55 cm³ · computed");
    expect(oldRevisionCaption(25, before, after, 4)).toBe("old revision dashed · ΔV −0.55 cm³ · computed");
  });

  it("dims bases without a listed value to a neutral grey at 0.72 of their luminance", () => {
    expect(dimmedColor(0xa6a098)).toBe(0x747474);
    expect(dimmedColor(0xffffff)).toBe(0xb8b8b8);
  });

  it("pairs a moved feature only when the nearest same-size match is unambiguous", () => {
    const old = [{ center: [85, 174.65, 52.54], size: 2.8 }, { center: [0, 0, 0], size: 2.8 }];
    const moved = { center: [103.15, 184.5, 47.08], size: 2.8 };
    const far = { center: [103.15, 235.5, 47.08], size: 2.8 };
    const other = { center: [85, 174.65, 52.54], size: 6 };
    expect(pairMovedFeatures(old, [moved, far, other])).toEqual([[old[0], moved]]);
    expect(pairMovedFeatures([old[0]], [moved, { center: [104, 186, 47], size: 2.8 }])).toEqual([]);
    // The lower rim of the same moved hole is the same feature, not a competing candidate.
    expect(pairMovedFeatures([old[0], { center: [85, 174.65, 49.54], size: 2.8 }],
      [moved, { center: [103.15, 184.5, 44.08], size: 2.8 }])).toEqual([[old[0], moved]]);
    expect(pairMovedFeatures([{ center: [0, 0, 0], size: 2.8 }], [{ center: [30, 0, 0], size: 2.8 }])).toEqual([]);
  });

  it("repels pins to 24 px apart and 12 px clear of the pill without moving fixed pins", () => {
    const pill = { left: 100, right: 200, top: 90, bottom: 110 };
    const [fixed, a, b] = repelPins([{ x: 50, y: 100, fixed: true }, { x: 52, y: 100 }, { x: 150, y: 100 }],
      { obstacles: [pill] });
    expect(fixed).toEqual({ x: 50, y: 100, fixed: true });
    expect(Math.hypot(a.x - fixed.x, a.y - fixed.y)).toBeGreaterThanOrEqual(24 - 1e-6);
    const outside = (p) => p.x <= pill.left - 24 || p.x >= pill.right + 24 || p.y <= pill.top - 24 || p.y >= pill.bottom + 24;
    expect(outside(b)).toBe(true);
    expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThanOrEqual(24 - 1e-6);
  });

  it("frames a tight bracket from projected points and anchors leaders on the hull", () => {
    const points = [{ x: 10, y: 20 }, { x: 50, y: 25 }, { x: 30, y: 60 }, { x: 30, y: 30 }];
    expect(bracketPath(points)).toBe("M12,12H2v10 M48,12H58v10 M48,68H58v-10 M12,68H2v-10");
    expect(bracketPath([])).toBe("");
    const hull = convexHull(points);
    expect(hull).toHaveLength(3);
    expect(hull).not.toContainEqual({ x: 30, y: 30 });
    expect(nearestPoint(hull, { x: 0, y: 0 })).toEqual({ x: 10, y: 20 });
  });

  it("puts Routing unknown beside endpoint B without overlapping pins or panels", () => {
    const viewport = { left: 0, right: 400, top: 0, bottom: 300 };
    expect(placeBesideEndpoint(viewport, [], { x: 100, y: 100 }, 80, 20)).toEqual({ x: 156, y: 100 });
    const right = { left: 110, right: 200, top: 80, bottom: 120 };
    expect(placeBesideEndpoint(viewport, [right], { x: 100, y: 100 }, 80, 20)).toEqual({ x: 44, y: 100 });
    expect(placeBesideEndpoint({ left: 0, right: 60, top: 0, bottom: 40 }, [], { x: 30, y: 20 }, 80, 20)).toBeNull();
  });

  it("counts clipped rows, including a row that is only partly visible", () => {
    const blockers = Array.from({ length: 13 }, (_, i) => ({ top: i * 20, bottom: (i + 1) * 20 }));
    expect(countClippedItems(blockers, { top: 0, bottom: 45 })).toBe(11);
    expect(countClippedItems(blockers, { top: 5, bottom: 45 })).toBe(12);
  });

  it("names the Face view revisions in dimensions computed from their bounds", () => {
    expect(dimensionLabel("7", { min: { x: 60.34 }, max: { x: 249.66 } }, "x"))
      .toBe("7-inch · 189.32 mm · computed");
    expect(dimensionLabel("5", { min: { x: 83.3 }, max: { x: 226.7 } }, "x"))
      .toBe("5-inch · 143.4 mm · computed");
  });

  it("places Routing unknown above, left, or below its pins with 12px clearance", () => {
    const viewport = { left: 0, right: 300, top: 0, bottom: 200 };
    const pins = [{ left: 120, right: 144, top: 76, bottom: 100 }, { left: 156, right: 180, top: 100, bottom: 124 }];
    const midpoint = { x: 150, y: 100 };
    const above = { left: 0, right: 300, top: 0, bottom: 76 };
    const left = { left: 0, right: 120, top: 76, bottom: 124 };
    expect(placeRoutingLabel(viewport, [], pins, midpoint, 100, 20)).toEqual({ x: 150, y: 54 });
    expect(placeRoutingLabel(viewport, [above], pins, midpoint, 100, 20)).toEqual({ x: 58, y: 100 });
    expect(placeRoutingLabel(viewport, [above, left], pins, midpoint, 100, 20)).toEqual({ x: 150, y: 146 });
  });

  it("keeps sidecar geometry basis separate from compare state", () => {
    expect(classifyPart(sides["5"].parts[0], "added", "5")).toEqual({
      basis: "vendor_step", diff: undefined, outline: false, dimmed: false,
    });
    expect(classifyPart(sides["5"].parts[1], "unchanged", "compare")).toEqual({
      basis: "envelope", diff: "unchanged", outline: true, dimmed: true,
    });
    expect(classifyPart({ geometry_basis: "unknown" }, "added", "compare")).toMatchObject({
      outline: true, dimmed: false,
    });
    expect(classifyPart(sides["7"].parts[0], "removed", "compare")).toMatchObject({ outline: true });
    expect(classifyPart(sides["5"].parts[2], "changed", "compare")).toMatchObject({ outline: false, diff: "changed" });
  });

  it("maps exact GLB names, differentiates the displays and resolves both interface endpoints", () => {
    expect(rowForNode(index, "5", "Panel_5")).toBeUndefined();
    const display = rowForNode(index, "5", "Panel 5");
    expect(index.byKey.get(display.key)).toBe(display);
    expect(display.delta).toBe("added");
    const removed = rowForNode(index, "7", "PANEL_7");
    expect(removed.key).not.toBe(display.key);
    expect(rowsForMode(index, "compare")).toContain(removed);
    const link = index.byKey.get("5:link:display-ribbon");
    expect(selectedPartKeys(index, link)).toEqual(["5:part:pi4-dsi", display.key]);
  });
});

describe("Fielddeck stage layout", () => {
  const rect = (left, top, right, bottom) => ({ left, top, right, bottom });
  const card = (x, y, width = 228, height = 115) => ({ width, height, anchor: { x, y } });
  const overlaps = (a, b) =>
    a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;

  it("fits off-centre projected bounds inside the stage margins", () => {
    const desktop = rect(200, 100, 696, 596);
    expect(projectedFitScale(rect(148, 248, 548, 448), desktop, 48)).toBeCloseTo(2 / 3);
    expect(projectedFitScale(rect(348, 148, 548, 548), desktop, 48)).toBe(1);
    expect(projectedFitScale(rect(348, 248, 548, 448), desktop, 48)).toBe(2);

    const phone = rect(0, 88, 390, 772);
    expect(projectedFitScale(rect(-33, 230, 309, 630), phone, 24)).toBe(0.75);
  });

  const layers = [
    { minZ: -6, maxZ: 0, gap: 0 },
    { minZ: 3, maxZ: 6, gap: 8 },
    { minZ: 0, maxZ: 80, gap: 8 },
    { minZ: 61, maxZ: 66, gap: 44 },
    { minZ: 47, maxZ: 52, gap: 19 },
    { minZ: 46, maxZ: 62, gap: 29 },
  ];

  it("computes signed footprint deltas from the display bounds", () => {
    const older = { min: { x: -4, y: 6 }, max: { x: 185.32, y: 126.24 } };
    const newer = { min: { x: 10, y: -5 }, max: { x: 153.4, y: 86.46 } };
    expect(footprintDelta(older, newer)).toBe("Width −45.92 mm · Height −28.78 mm");
    expect(footprintDelta(newer, older)).toBe("Width +45.92 mm · Height +28.78 mm");
  });

  it("keeps the presentation layers in height order with clear gaps at the default explode", () => {
    const offsets = explodeGroupOffsets(layers, 2, DEFAULT_EXPLODE);
    expect(offsets[2]).toBe(0);
    for (let i = 1; i < layers.length; i++) {
      const bottom = layers[i].minZ + offsets[i];
      const previousTop = layers[i - 1].maxZ + offsets[i - 1];
      expect(bottom - previousTop).toBeGreaterThanOrEqual(layers[i].gap);
    }
    expect(explodeGroupOffsets(layers, 2, 1)).toEqual(offsets.map((offset) => offset * (1 / DEFAULT_EXPLODE)));
  });

  it("returns zero offsets for every group in the assembled view", () => {
    expect(explodeGroupOffsets(layers, 2, 0)).toEqual([0, 0, 0, 0, 0, 0]);
  });

  it("places a drafting label beside the outline and falls back when its short leaders are blocked", () => {
    const viewport = rect(0, 0, 700, 400);
    const outline = rect(320, 150, 380, 250);
    const label = { ...card(350, 200, 100, 30), outline };
    const [placement] = placeCallouts(viewport, [rect(400, 0, 700, 400)], [label]);
    expect(placement).toEqual({
      rect: rect(208, 185, 308, 215),
      leader: [{ x: 308, y: 200 }, { x: 320, y: 200 }],
    });
    expect(placeCallouts(rect(290, 130, 410, 270), [], [label])).toEqual([null]);
  });

  it("keeps model labels on the anchor side with short leaders and vertical clearance", () => {
    const viewport = rect(0, 0, 800, 400);
    const model = rect(300, 80, 480, 330);
    const label = { ...card(440, 180, 100, 24), rightAnchor: { x: 470, y: 180 }, model };
    const panel = rect(650, 0, 800, 400);
    const [first, second] = placeCallouts(viewport, [panel], [label, label]);
    expect(first.rect.left - model.right).toBe(40);
    expect(Math.abs(first.rect.top - second.rect.top)).toBeGreaterThanOrEqual(32);
    for (const { leader } of [first, second]) {
      expect(leader).toHaveLength(3);
      expect(leader.at(-1)).toEqual(label.rightAnchor);
      expect(leader.slice(1).reduce((sum, p, i) =>
        sum + Math.hypot(p.x - leader[i].x, p.y - leader[i].y), 0)).toBeLessThanOrEqual(160);
    }
  });

  it("flips and stacks cards around the inspector, tree, header and controls", () => {
    const viewport = rect(0, 0, 1426, 900);
    const panels = [
      rect(0, 0, 1426, 58), rect(18, 58, 238, 502),
      rect(1146, 58, 1408, 508), rect(0, 818, 1426, 900),
    ];
    const inputs = [card(1060, 140), card(1060, 140), card(240, 485), card(260, 510)];
    const placements = placeCallouts(viewport, panels, inputs);
    expect(placements.every(Boolean)).toBe(true);
    expect(placements[0].rect.right).toBeLessThan(inputs[0].anchor.x);
    expect(placements[1].rect.right).toBeLessThan(inputs[1].anchor.x);
    expect(placements[1].rect.top).not.toBe(placements[0].rect.top);
    placements.forEach(({ rect: placed, leader }, i) => {
      expect(placed.left).toBeGreaterThanOrEqual(viewport.left);
      expect(placed.top).toBeGreaterThanOrEqual(viewport.top);
      expect(placed.right).toBeLessThanOrEqual(viewport.right);
      expect(placed.bottom).toBeLessThanOrEqual(viewport.bottom);
      expect(panels.some((panel) => overlaps(panel, placed))).toBe(false);
      expect(placements.slice(0, i).some((other) => overlaps(other.rect, placed))).toBe(false);
      expect(leader.at(-1)).toEqual(inputs[i].anchor);
    });
  });

  it("routes the leader around a panel between the card and its anchor", () => {
    const panel = rect(430, 75, 500, 300);
    const panels = [rect(0, 0, 195, 400), rect(195, 0, 405, 95), rect(195, 160, 405, 400), panel];
    const input = card(420, 110, 180, 160);
    const [placement] = placeCallouts(rect(0, 0, 700, 400), panels, [input]);
    expect(placement.rect.left).toBeGreaterThan(panel.right);
    expect(placement.leader.at(-1)).toEqual(input.anchor);
    expect(placement.leader.slice(1, -1).every(({ y }) => y < panel.top)).toBe(true);
    expect(placement.leader.length).toBeGreaterThan(2);
  });

  it("uses the visible viewport and folds cards without a free slot or a visible anchor", () => {
    const viewport = rect(50, 75, 350, 275);
    const panels = [rect(50, 75, 210, 275)];
    const inputs = [card(220, 160, 150, 50), card(80, 160, 80, 50), card(230, 60, 80, 50)];
    expect(placeCallouts(viewport, panels, inputs)).toEqual([null, null, null]);
    const [placement] = placeCallouts(viewport, panels, [card(220, 160, 140, 60)]);
    expect(placement.rect.left).toBe(210);
    expect(placement.rect.right).toBe(350);
  });

  it("switches directly between narrow-screen sheets and closes the active sheet", () => {
    const parts = toggleFielddeckSheet(null, "parts");
    const details = toggleFielddeckSheet(parts, "details");
    expect(parts).toBe("parts");
    expect(details).toBe("details");
    expect(toggleFielddeckSheet(details, "parts")).toBe("parts");
    expect(toggleFielddeckSheet(details, "details")).toBeNull();
  });
});

describe("Fielddeck Face view fit layer", () => {
  // Triangle soup for an axis-aligned box, 12 triangles, in mm.
  function box([x0, y0, z0], [x1, y1, z1]) {
    const c = (i) => [i & 1 ? x1 : x0, i & 2 ? y1 : y0, i & 4 ? z1 : z0];
    const faces = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]];
    return faces.flatMap(([a, b, cc, d]) => [...c(a), ...c(b), ...c(cc), ...c(a), ...c(cc), ...c(d)]);
  }
  // A faceplate split down the middle at x = 30 into two C-shaped parts around a 40 × 20 window.
  // The right part sits `seam` mm to the right, as two printed halves do.
  function faceplate(seam) {
    const z = [0, 3];
    const left = [
      [[0, 0], [10, 10]], [[0, 10], [10, 30]], [[0, 30], [10, 40]], [[10, 0], [30, 10]], [[10, 30], [30, 40]],
    ].flatMap(([[x0, y0], [x1, y1]]) => box([x0, y0, z[0]], [x1, y1, z[1]]));
    const right = [
      [[30, 0], [50, 10]], [[30, 30], [50, 40]], [[50, 0], [60, 10]], [[50, 10], [60, 30]], [[50, 30], [60, 40]],
    ].flatMap(([[x0, y0], [x1, y1]]) => box([x0 + seam, y0, z[0]], [x1 + seam, y1, z[1]]));
    return [
      { label: "Face Rear Left", segments: sectionSegments(left, 1.5) },
      { label: "Face Rear Right", segments: sectionSegments(right, 1.5) },
    ];
  }
  const rect = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];

  it("sections triangles into in-plane segments and skips triangles the plane misses", () => {
    const segments = sectionSegments(box([0, 0, 0], [10, 4, 2]), 1);
    expect(segments.length).toBe(8);
    for (const [a, b] of segments) {
      for (const [x, y] of [a, b]) expect(x === 0 || x === 10 || y === 0 || y === 4).toBe(true);
    }
    expect(sectionSegments(box([0, 0, 0], [10, 4, 2]), 5)).toEqual([]);
  });

  it("welds a two-part seam within 0.05 mm, cancels the shared seam edges and finds the window", () => {
    const parts = faceplate(0.03);
    const { loops, openChains } = weldSectionLoops(parts.flatMap(({ segments }) => segments), 0.05);
    expect(openChains).toBe(0);
    expect(loops.map((loop) => Math.round(Math.abs(polygonArea(loop))))).toEqual(expect.arrayContaining([2401, 801]));
    const { loop, reason } = apertureFromSection(parts, [30, 20]);
    expect(reason).toBeNull();
    expect(Math.abs(polygonArea(loop))).toBeCloseTo(40.03 * 20, 1);
    expect(pointInPolygon([30, 20], loop)).toBe(true);
    expect(pointInPolygon([5, 20], loop)).toBe(false);
  });

  it("reports the seam instead of drawing an aperture when the halves stay apart after the weld", () => {
    const { loop, reason } = apertureFromSection(faceplate(0.3), [30, 20]);
    expect(loop).toBeNull();
    expect(reason).toBe("section loop not closed after 0.05 mm weld · 0.30 mm seam between Face Rear Left and Face Rear Right");
    expect(apertureFromSection([{ label: "Face", segments: [] }], [0, 0]).reason).toBe("section plane misses the faceplate");
  });

  it("measures signed projected distances per side against one closed aperture loop", () => {
    const aperture = apertureFromSection(faceplate(0), [30, 20]).loop;
    const sides = projectedSideDistances(rect(12, 11, 48, 29.5), aperture, [30, 20]);
    expect(sides.left.value).toBeCloseTo(2, 6);
    expect(sides.right.value).toBeCloseTo(2, 6);
    expect(sides.bottom.value).toBeCloseTo(1, 6);
    expect(sides.top.value).toBeCloseTo(0.5, 6);
    expect(tightestSide(sides)).toEqual({ value: expect.closeTo(0.5, 6), side: "top", reason: null });
    expect(sideCoverLabel("left", sides.left)).toBe("clear 2.00");
    const covered = projectedSideDistances(rect(8, 11, 48, 29.5), aperture, [30, 20]);
    expect(sideCoverLabel("left", covered.left)).toBe("lip 2.00");
  });

  it("marks every side unknown, with its reason, when the aperture is not derivable", () => {
    const sides = projectedSideDistances(rect(12, 11, 48, 29.5), null, [30, 20]);
    expect(Object.values(sides).every(({ value }) => value === null)).toBe(true);
    expect(sideCoverLabel("top", sides.top)).toBe("T ? · aperture not derivable");
    expect(tightestSide(sides).value).toBeNull();
    expect(coverHeadline(sides)).toBe("Faceplate cover of glass edge · ? · not derivable");
  });

  // Two halves with a 0.3 mm seam at x 30–30.3; the right half's window edge at the top sits 1 mm
  // lower, so the top comes from Face Rear Right.
  function halves(seam = 0.3, rightTop = 29) {
    const prism = (rects, dx = 0) => rects.flatMap(([[x0, y0], [x1, y1]]) => box([x0 + dx, y0, 0], [x1 + dx, y1, 3]));
    const left = prism([[[0, 0], [10, 10]], [[0, 10], [10, 30]], [[0, 30], [10, 40]], [[10, 0], [30, 10]], [[10, 30], [30, 40]]]);
    const right = prism([[[30, 0], [50, 10]], [[30, rightTop], [50, 40]], [[50, 0], [60, 10]], [[50, 10], [60, rightTop]],
      [[50, rightTop], [60, 40]]], seam);
    return [
      { label: "Face Rear Left", side: "left", segments: sectionSegments(left, 1.5) },
      { label: "Face Rear Right", side: "right", segments: sectionSegments(right, 1.5) },
    ];
  }

  it("measures each side against its own half when a 0.3 mm seam keeps the loop open", () => {
    const centre = [30.15, 20];
    expect(apertureFromSection(halves(), centre).loop).toBeNull();
    const { sides, seam, inner, aperture } = perHalfCover(rect(12, 11, 48, 28.5), halves(), centre);
    expect(sides.left).toEqual({ value: expect.closeTo(2, 6), part: null, reason: null });
    expect(sides.right.value).toBeCloseTo(2.3, 6);
    expect(sides.top).toEqual({ value: expect.closeTo(0.5, 6), part: "Face Rear Right", reason: null });
    expect(sides.bottom).toEqual({ value: expect.closeTo(1, 6), part: "both halves", reason: null });
    expect(coverHeadline(sides)).toBe("Glass edge clear of faceplate on L/R/T/B · min clear 0.50 mm (T) · computed");
    expect(seam.gap).toBeCloseTo(0.3, 6);
    expect(seamLabel({ ...seam, at: [155.01, 250] })).toBe("Faceplate halves 0.30 mm apart at x 155 · computed");
    // The aperture is the bounds of the inner edges, seam included: 10 to 50.3 by 10 to 30.
    expect(aperture).toEqual({ left: 10, right: expect.closeTo(50.3, 6), bottom: 10, top: 30 });
    expect(apertureSizeLabel(aperture, { ...seam, at: [30.14, 10] }))
      .toBe("Aperture 40.30 × 20.00 mm across both halves, 0.30 mm seam at x 30.1 · computed");
    // Seam edges never count as aperture edges.
    expect(inner.every(([a, b]) => !(Math.abs(a[0] - 30) < 0.01 && Math.abs(b[0] - 30) < 0.01))).toBe(true);
  });

  it("calls a covered glass edge a lip, never interference, and names a side without an inner edge", () => {
    const centre = [30.15, 20];
    const { sides } = perHalfCover(rect(5, 5, 55, 35), halves(0.3, 30), centre);
    expect(sideCoverLabel("left", sides.left)).toBe("lip 5.00");
    expect(coverHeadline(sides)).toBe("Faceplate covers glass edge · min lip 4.70 mm (R) · computed");
    expect(coverDetail(sides)).toBe("Lip L 5.00 · R 4.70 · T 5.00 · B 5.00 mm · projected CAD, section Face Rear L+R");
    for (const text of [coverHeadline(sides), coverDetail(sides), sideCoverLabel("left", sides.left)]) {
      expect(text).not.toMatch(/gap|overlap|−/i);
    }
    const lonely = perHalfCover(rect(12, 11, 48, 28.5), halves().slice(0, 1), centre);
    expect(lonely.sides.right).toEqual({ value: null, part: null, reason: "no inner edge of either half faces the display" });
    expect(sideCoverLabel("right", lonely.sides.right)).toBe("R ? · no inner edge of either half faces the display");
    expect(lonely.aperture).toBeNull();
  });

  it("fans a phone interface's pins in one row above its pill, or below when the top is full", () => {
    const viewport = { left: 8, right: 382, top: 100, bottom: 560 };
    const row = fanPinsAbovePill({ left: 240, right: 350, top: 220, bottom: 244 }, 4, viewport);
    expect(row.map(({ y }) => y)).toEqual([198, 198, 198, 198]);
    expect(row.map(({ x }) => x)).toEqual([250, 280, 310, 340]);
    const clamped = fanPinsAbovePill({ left: 300, right: 380, top: 105, bottom: 129 }, 4, viewport);
    expect(clamped[0].y).toBe(151);
    expect(clamped.at(-1).x).toBe(370);
  });

  it("merges standoff pairs into one pairing label with the real distance range", () => {
    expect(standoffPairingLabel([21.364, 21.371])).toBe("2 standoffs · nearest-centre pairing · Δ 21.36–21.37 mm · computed");
    expect(standoffPairingLabel([5])).toBe("1 standoff · nearest-centre pairing · Δ 5.00 mm · computed");
    expect(standoffPairingLabel([])).toBeNull();
  });

  it("averages mesh vertices for spacer centroids and states the footprint delta as a pair", () => {
    expect(vertexCentroid([0, 0, 0, 2, 4, 6])).toEqual([1, 2, 3]);
    expect(vertexCentroid([])).toBeNull();
    const older = { min: { x: -4, y: 6 }, max: { x: 185.32, y: 126.24 } };
    const newer = { min: { x: 10, y: -5 }, max: { x: 153.4, y: 86.46 } };
    expect(footprintDeltaPair(older, newer)).toBe("−45.92 × −28.78 mm");
    expect(footprintDeltaPair(newer, older)).toBe("+45.92 × +28.78 mm");
  });

  it("draws ISO dimensions: offset extension lines, an unbroken line, 7 px 30° arrows, text 3 px above", () => {
    const dim = linearDimension([0, 0], [100, 0], [0, 1], 20);
    expect(dim.extensions).toBe("M0,3L0,24M100,3L100,24");
    expect(dim.line).toBe("M0,20L100,20");
    const heads = [...dim.arrows.matchAll(/M([\d.-]+),([\d.-]+)L([\d.-]+),([\d.-]+)L([\d.-]+),([\d.-]+)Z/g)]
      .map((match) => match.slice(1).map(Number));
    expect(heads).toHaveLength(2);
    const [tipX, tipY, ax, ay, bx, by] = heads[0];
    expect([tipX, tipY]).toEqual([0, 20]);
    expect(Math.hypot((ax + bx) / 2 - tipX, (ay + by) / 2 - tipY)).toBeCloseTo(7, 1);
    const included = Math.atan2(Math.abs(by - ay) / 2, 7) * 2 * 180 / Math.PI;
    expect(included).toBeCloseTo(30, 0);
    expect(dim.text).toEqual({ x: 50, y: 17, rotate: 0 });
    const vertical = linearDimension([0, 100], [0, 0], [-1, 0], 20);
    expect(vertical.text).toEqual({ x: -23, y: 50, rotate: -90 });
    expect(vertical.vertical).toBe(true);
  });
});

describe("Fielddeck evidence formatting", () => {
  it("rounds measurements without padding decimals and gives dimensions and power their units", () => {
    expect(formatEvidenceValue({ field: "landscape_glass_mm", value: [143.4, 91.46000003] }))
      .toBe("143.4 × 91.46 mm");
    expect(formatEvidenceValue({ field: "documented_power_w", value: 1.40000001 })).toBe("1.4 W");
    expect(formatEvidenceValue({ field: "nominal_volume_mm3", value: 7565.626 })).toBe("7565.63 mm³");
  });

  it("pairs bounds by axis and leaves the source values intact", () => {
    const value = [83.30000305175781, 164.27000427246094, 46.099998474121094, 226.7, 255.73, 62];
    expect(formatEvidenceValue({ field: "mesh_bounds_mm", value, state: "computed" }))
      .toBe("X 83.3→226.7 · Y 164.27→255.73 · Z 46.1→62 mm");
    expect(value[0]).toBe(83.30000305175781);
  });

  it("uses short source labels with complete destinations", () => {
    const url = "https://www.example.com/data/display.pdf?revision=2";
    expect(formatEvidenceSource(url)).toEqual({ label: "example.com", href: url });
    expect(formatEvidenceSource("docs/MODEL3D.md")).toEqual({
      label: "MODEL3D.md", href: "https://github.com/Spectating101/hardware-splicer/blob/main/docs/MODEL3D.md",
    });
    expect(formatEvidenceSource("digital_v1/design.json").href)
      .toMatch(/\/projects\/cyberdeck-real-trial-20261020\/digital_v1\/design\.json$/);
  });

  it("preserves unknown and the evidence state labels", () => {
    expect(evidenceCells({ field: "power_w", value: 4, state: "unknown", source: null }))
      .toEqual(["power_w", "unknown", "unknown", { label: "unknown" }]);
    expect(evidenceCells({ field: "power_w", value: 3, state: "assumed", source: null }))
      .toEqual(["power_w", "3 W", "assumed", { label: "unknown" }]);
  });
});

describe("Fielddeck evidence UI", () => {
  let narrow;
  let callbacks;
  const update = vi.fn();
  beforeEach(() => {
    narrow = false;
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("Scene manifest unavailable")));
    vi.stubGlobal("matchMedia", vi.fn((query) => ({
      matches: query === FIELDDECK_NARROW ? narrow : query === "(prefers-reduced-motion: reduce)",
      addEventListener: vi.fn(), removeEventListener: vi.fn(),
    })));
    stageMock.load.mockResolvedValue(Object.fromEntries(
      Object.entries(sides).map(([rev, sidecar]) => [rev, { sidecar, gltf: {} }]),
    ));
    stageMock.create.mockImplementation((_host, _assets, index, handlers) => {
      callbacks = handlers;
      handlers.onFrame();
      return {
        linked: new Set([...index.byKey.values()].filter(({ part }) => part).map(({ key }) => key)),
        meshStats: new Map([["7:part:tray", { volume: 12000, area: 3000 }], ["5:part:tray", { volume: 11450, area: 2990 }]]),
        ghostLengths: new Map([["7:part:tray", 42]]),
        faceFit: {
          sides: { left: { value: -14.7, part: null, reason: null }, right: { value: -14.7, part: null, reason: null },
            top: { value: -12.98, part: "both halves", reason: null }, bottom: { value: -12.98, part: "both halves", reason: null } },
          minimum: { value: -14.7, side: "left", reason: null }, spacers: 4, level: 62.5,
          seam: "Faceplate halves 0.30 mm apart at x 155 · computed",
          aperture: "Aperture 114.00 × 65.50 mm across both halves, 0.30 mm seam at x 155 · computed",
          footprint: "−45.92 × −28.78 mm",
        },
        update, dispose: vi.fn(),
      };
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("uses the scene manifest for the heading, tour and view availability", async () => {
    render(<FieldDeckScene projectId="cyberdeck-real-trial-20261020" manifest={{
      ...FIELDDECK.manifest,
      title: "Project scene title", subtitle: "Project scene subtitle", compare: null,
      tour: [{ label: "Inspect the tray", select: "tray", revision: "7", explode: 0.25 }],
    }} />);
    expect(await screen.findByRole("heading", { name: "Project scene title" })).toBeVisible();
    expect(screen.getByText("Project scene subtitle")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Compare" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Face view" })).toBeNull();
    expect(await screen.findByText("Inspect the tray")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Start tour" }));
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({
      mode: "7", explode: 0.25, selectedKey: "7:part:tray",
    }));
  });

  it("loads the given project's revisions and draws a single revision without any diff", async () => {
    const plotter = {
      parts: [
        part("adapter", "PenAdapter", "custom", { label: "Pen adapter" }),
        part("bed", "REFERENCE_ENVELOPE_bed", "envelope", { label: "Bed envelope" }),
      ],
      blockers: [], interfaces: [],
    };
    stageMock.load.mockResolvedValue({ v1: { sidecar: plotter, gltf: {} } });
    render(<FieldDeckScene projectId="ender3-penplotter-digital" manifest={{
      schema: "hardware_splicer.scene_manifest.v1", project_id: "ender3-penplotter-digital",
      title: "Virtual Ender-3 pen plotter", subtitle: "Digital engineering study",
      revisions: [{ id: "v1", label: "v1", glb: "plotter.glb", parts: "parts.json" }],
      compare: null, focus: null, tour: [],
    }} />);
    expect(stageMock.load).toHaveBeenCalledWith("ender3-penplotter-digital", ["v1"], expect.anything(), "Virtual Ender-3 pen plotter",
      { beforeParse: expect.any(Promise) });
    const tree = within(screen.getByRole("complementary", { name: "Part tree" }));
    expect(await tree.findByRole("button", { name: "Pen adapter" })).toBeVisible();
    expect(tree.getAllByRole("region").map((group) => group.getAttribute("aria-label"))).toEqual([
      "Custom CAD", "Envelope", "Interfaces", "Blockers",
    ]);
    expect(tree.queryByRole("region", { name: "Added" })).toBeNull();
    expect(tree.queryByRole("region", { name: "Unchanged" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Compare" })).toBeNull();
    expect(screen.queryByRole("group", { name: "Change" })).toBeNull();
    expect(screen.getByRole("group", { name: "Shape source" })).toBeVisible();
    fireEvent.click(tree.getByRole("button", { name: "Pen adapter" }));
    const inspector = within(screen.getByRole("complementary", { name: "Selection details" }));
    expect(inspector.queryByText(/change unknown|unchanged/i)).toBeNull();
  });

  it("names long-labelled parts by their id instead of a generic placeholder", () => {
    expect(shortPartName({ part_id: "reference-envelope-bed-235x235", label: "REFERENCE_ENVELOPE_bed_235x235" }, "v1"))
      .toBe("reference-envelope-bed-235x235");
    expect(shortPartName({ part_id: "x".repeat(40), label: "y".repeat(30) }, "v1")).toBe(`${"x".repeat(31)}…`);
    expect(shortPartName({ part_id: "pen-clamp", label: "pen_clamp" }, "v1")).toBe("pen_clamp");
  });

  it("renders unknown values and preserves known fields and sources", () => {
    render(<EvidenceRows evidence={[
      { field: "pin_mapping", value: false, state: "unknown", source: null },
      { field: "documented_power_w", value: 1.4, state: "datasheet", source: "brief.pdf" },
      { field: "geometry_reference", value: "vendor_step", state: "computed" },
    ]} />);
    const unknown = screen.getByText("Pin mapping").parentElement;
    expect(unknown).toHaveAttribute("title", "pin_mapping");
    expect(within(unknown).getByText("Unknown")).toHaveClass("fd-evidence-state");
    expect(screen.getByText("Vendor model")).toBeVisible();
    const power = screen.getByText("Documented power").parentElement;
    expect([...power.children].map((node) => node.textContent))
      .toEqual(["Documented power", "datasheet", "1.4 W", "brief.pdf"]);
    expect(within(power).getByRole("link", { name: "brief.pdf" })).toBeVisible();
  });

  it("lists donor and measured sources only in views with those linked geometries", async () => {
    const target = {
      ...sides["5"],
      parts: [...sides["5"].parts, part("donor", "Donor", "donor_cad"), part("lip", "Lip", "measured", {
        feature_id: "lip",
        evidence: [{ state: "measured", feature_id: "lip", instrument: "caliper", date: "2026-11-19" }],
      })],
    };
    stageMock.load.mockResolvedValue({ "7": { sidecar: sides["7"], gltf: {} }, "5": { sidecar: target, gltf: {} } });
    render(<FieldDeckScene {...FIELDDECK} />);
    const legend = within(screen.getByRole("group", { name: "Shape source" }));
    expect(await legend.findByText("Donor CAD (unverified)")).toBeVisible();
    expect(legend.getByText("Measured")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "7-inch" }));
    expect(legend.queryByText("Donor CAD (unverified)")).toBeNull();
    expect(legend.queryByText("Measured")).toBeNull();
  });

  it("accepts a host pick only for a drawable exact part key and clears it on request", async () => {
    const result=vi.fn(), changed=vi.fn();
    const {rerender}=render(<FieldDeckScene {...FIELDDECK} onSelectionChange={changed} onSelectionResult={result}/>);
    await screen.findByRole("button", {name:"Rear tray"});
    const req={key:"7:part:tray"};
    rerender(<FieldDeckScene {...FIELDDECK} onSelectionChange={changed} onSelectionResult={result} selectionRequest={req}/>);
    await waitFor(()=>expect(result).toHaveBeenCalledWith(req,true));
    await waitFor(()=>expect(changed).toHaveBeenLastCalledWith("7:part:tray",expect.objectContaining({revision:"7",part:expect.objectContaining({part_id:"tray"})})));
    const invalid={key:"7:part:unknown"};
    rerender(<FieldDeckScene {...FIELDDECK} onSelectionChange={changed} onSelectionResult={result} selectionRequest={invalid}/>);
    await waitFor(()=>expect(result).toHaveBeenCalledWith(invalid,false));
    expect(changed).toHaveBeenLastCalledWith("7:part:tray",expect.anything());
    const clear={key:null};
    rerender(<FieldDeckScene {...FIELDDECK} onSelectionChange={changed} onSelectionResult={result} selectionRequest={clear}/>);
    await waitFor(()=>expect(changed).toHaveBeenLastCalledWith(null,null));
  });

  it("groups revision changes and syncs picks with the tree and inspector", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    const panel = screen.getByRole("complementary", { name: "Part tree" });
    const tree = within(panel);
    expect(tree.getByRole("button", { name: "Assembly" })).toHaveAttribute("aria-expanded", "true");
    const tray = await tree.findByRole("button", { name: "Rear tray" });
    expect(tree.getAllByRole("region").map((group) => group.getAttribute("aria-label"))).toEqual([
      "Added", "Changed", "Removed", "Unchanged", "Interfaces", "Blockers",
    ]);
    expect(tree.getByRole("heading", { name: "Added 1" })).toBeVisible();
    expect(tree.getByRole("heading", { name: "Removed 1" })).toBeVisible();
    const unchanged = tree.getByRole("button", { name: /Unchanged \(1\)/ });
    expect(unchanged).toHaveAttribute("aria-expanded", "false");
    expect(tree.queryByRole("button", { name: "Pi DSI port" })).toBeNull();
    fireEvent.click(unchanged);
    expect(tree.getByRole("button", { name: "Pi DSI port" })).toBeVisible();

    const inspector = within(screen.getByRole("complementary", { name: "Selection details" }));
    act(() => callbacks.onPick("5:part:tray"));
    expect(tray).toHaveAttribute("aria-pressed", "true");
    expect(inspector.getByText("Custom CAD · changed")).toBeVisible();
    const evidence = inspector.getByLabelText("Evidence");
    expect([...evidence.firstElementChild.children].map((node) => node.textContent)).toEqual([
      "Changed from 7-inch revision", "computed", "Bounds · dX −2.00 · dY 0.00 · dZ +1.00 mm",
    ]);
    const shapeSource = within(screen.getByRole("group", { name: "Shape source" }));
    expect(shapeSource.queryByText("Donor CAD (unverified)")).toBeNull();
    expect(shapeSource.queryByText("Measured")).toBeNull();
    expect(inspector.queryByText(/^Presentation offset$/)).toBeNull();
    expect(inspector.queryByRole("heading", { name: "Open questions" })).toBeNull();
    expect(panel.querySelectorAll("[data-row][aria-pressed=true]")).toHaveLength(1);
    expect(screen.getByRole("slider", { name: "Explode" })).toHaveValue("0.6");
    expect(screen.getByTestId("fielddeck-scene")).not.toHaveTextContent(/\b(?:ready|verified|measured)\b/i);
  });

  it("shows the presentation offset only while exploded and keeps the slider name", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    const slider = await screen.findByRole("slider", { name: "Explode" });
    expect(screen.getByText("Presentation offset · 60%")).toBeVisible();
    fireEvent.change(slider, { target: { value: "0" } });
    expect(screen.queryByText(/Presentation offset ·/)).toBeNull();
    expect(screen.getByText("0%")).toBeVisible();
    fireEvent.change(slider, { target: { value: "0.27" } });
    expect(screen.getByText("Presentation offset · 27%")).toBeVisible();
    expect(slider).toHaveAccessibleName("Explode");
  });

  it("marks cable endpoints A and B in the tree and connects their callouts to the markers", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    fireEvent.click(await screen.findByRole("button", { name: "DSI FFC" }));
    const inspector = within(screen.getByRole("complementary", { name: "Selection details" }));
    expect(inspector.getByRole("heading", { name: "Endpoint components" })).toBeVisible();
    expect(inspector.getByText("Routing unknown")).toBeVisible();
    expect(inspector.getByText("A").parentElement).toHaveTextContent("Pi DSI port");
    expect(inspector.getByText("B").parentElement).toHaveTextContent("Touch Display 2, 5-inch · nominal only");
    expect(inspector.getByText("Signal voltage unknown")).toBeVisible();
    const annotations = screen.getByLabelText("Scene callouts");
    expect(within(annotations).getByLabelText("Endpoint A").parentElement)
      .toHaveAttribute("data-pin-anchor", "5:part:pi4-dsi");
    expect(within(annotations).getByLabelText("Endpoint B").parentElement)
      .toHaveAttribute("data-pin-anchor", "5:part:display");
    expect(annotations.querySelector('[data-endpoint-label="A"]')).toHaveTextContent("Pi DSI port");
    expect(annotations.querySelector('[data-endpoint-label="B"]')).toHaveTextContent("5-inch display");
    const label = annotations.querySelector("[data-route-label]");
    expect(label).toHaveTextContent("Routing unknown");
    expect(label.querySelector("path")).toBeNull();
    expect(annotations.querySelector("[data-route-leaders]")).toBeNull();
    expect(annotations.querySelector('[data-question-number="1"]').parentElement).toHaveAttribute("data-dimmed", "true");
    expect(annotations.querySelector('[data-question-number="2"]').parentElement).toHaveAttribute("data-dimmed", "false");
    const tree = screen.getByRole("complementary", { name: "Part tree" });
    expect(tree.querySelectorAll("[data-row][aria-pressed=true]")).toHaveLength(1);
    expect(tree.querySelector('[data-row="5:part:pi4-dsi"][data-endpoint-row="A"] .fd-endpoint')).toHaveTextContent(/^A$/);
    expect(tree.querySelector('[data-row="5:part:display"][data-endpoint-row="B"] .fd-endpoint')).toHaveTextContent(/^B$/);
    expect(tree.querySelector('[data-row="5:part:tray"]')).not.toHaveAttribute("data-endpoint-row");
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({
      selectedKeys: ["5:part:pi4-dsi", "5:part:display"],
    }));
  });

  it("holds the stage build while the embedding page asks, then builds it after a frame", async () => {
    const created = stageMock.create.mock.calls.length;
    const loaded = stageMock.load.mock.calls.length;
    const { rerender } = render(<FieldDeckScene {...FIELDDECK} embedded holdStage />);
    await waitFor(() => expect(stageMock.load.mock.calls.length).toBeGreaterThan(loaded));
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)); });
    expect(stageMock.create.mock.calls.length).toBe(created);
    expect(screen.getByTestId("fielddeck-scene")).toHaveAttribute("data-scene-status", "loading");
    rerender(<FieldDeckScene {...FIELDDECK} embedded holdStage={false} />);
    await waitFor(() => expect(stageMock.create.mock.calls.length).toBeGreaterThan(created));
  });

  it("starts the details dock folded under 1600 px, opens it on selection, and folds it on request", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    const toggle = await screen.findByRole("button", { name: "Details" });
    expect(window.innerWidth).toBeLessThan(1600);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(document.getElementById("fd-inspector-content")).not.toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "DSI FFC" }));
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(document.getElementById("fd-inspector-content")).toBeVisible();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("starts the details dock open on wide screens", async () => {
    const width = window.innerWidth;
    window.innerWidth = 1700;
    try {
      render(<FieldDeckScene {...FIELDDECK} />);
      expect(await screen.findByRole("button", { name: "Details" })).toHaveAttribute("aria-expanded", "true");
    } finally {
      window.innerWidth = width;
    }
  });

  it("numbers each question once across revisions and keeps the project total and names the count in the visible mode", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    fireEvent.click(await screen.findByRole("button", { name: "DSI FFC" }));
    const inspector = within(screen.getByRole("complementary", { name: "Selection details" }));
    const mapping = () => inspector.getByText("Pin mapping unknown").parentElement;
    expect(mapping()).toHaveTextContent(/^2 · DSI FFC\s*Pin mapping unknown$/);
    expect(inspector.getByText("Connector retention unknown")).toBeVisible();
    expect(screen.getByRole("button", { name: "Physical fit unknown · not tested · 5 tracked questions" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "7-inch" }));
    expect(mapping()).toHaveTextContent(/^2 · DSI FFC\s*Pin mapping unknown$/);
    expect(inspector.queryByText("Signal voltage unknown")).toBeNull();
    expect(inspector.getByText("A").parentElement).toHaveTextContent("pi4-dsi");
    expect(screen.getByRole("button", { name: "Physical fit unknown · not tested · 5 tracked · 3 in 7-inch view" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "5-inch" }));
    expect(mapping()).toHaveTextContent(/^2 · DSI FFC\s*Pin mapping unknown$/);
    expect(inspector.queryByText("Connector retention unknown")).toBeNull();
    expect(screen.getByRole("button", { name: "Physical fit unknown · not tested · 5 tracked · 3 in 5-inch view" })).toBeVisible();
  });

  it("toggles Face view and requests ghost geometry only for changed parts in Compare", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    fireEvent.click(await screen.findByRole("button", { name: "Face view" }));
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({ faceView: true, ghostDeltaKey: null }));
    // A covered glass edge is a bezel lip; the strip keeps physical fit primary and unknown.
    const strip = within(document.querySelector("[data-footprint]"));
    expect(strip.getByText("Physical fit · Unknown (stack-up and lug alignment unverified)")).toHaveClass("fd-fit-primary");
    expect(strip.getByText("Faceplate covers glass edge · min lip 12.98 mm (T/B) · computed")).toBeInTheDocument();
    expect(strip.getByText("Lip L 14.70 · R 14.70 · T 12.98 · B 12.98 mm · projected CAD, section Face Rear L+R")).toBeInTheDocument();
    expect(strip.getByText("Aperture 114.00 × 65.50 mm across both halves, 0.30 mm seam at x 155 · computed")).toBeInTheDocument();
    expect(strip.getByText("Active area exposure · unknown")).toBeInTheDocument();
    expect(strip.getByText("Rear pocket clearance · not derivable from the XY projection")).toBeInTheDocument();
    expect(document.querySelector("[data-footprint]").textContent).not.toMatch(/gap|overlap|interference/i);
    // The CAD footprint delta lives in the Compare inspector for the display, not in Face view.
    expect(strip.queryByText("−45.92 × −28.78 mm")).toBeNull();
    expect(within(screen.getByRole("complementary", { name: "Selection details" })).getByText("−45.92 × −28.78 mm")).toBeInTheDocument();
    const scene = screen.getByTestId("fielddeck-scene");
    expect(scene.querySelector('[data-question-number="1"]').parentElement).toHaveAttribute("data-pin-anchor", "5:part:display");
    expect(scene.querySelector('[title="Check pilot hole engagement"]').parentElement).toHaveAttribute("data-pin-anchor", "7:part:display");
    // In 5-inch mode the 7-inch footprint and its question leave the drawing.
    fireEvent.click(screen.getByRole("button", { name: "5-inch" }));
    expect(scene.querySelector('[title="Check pilot hole engagement"]')).toBeNull();
    expect(screen.queryByText("5-inch minus 7-inch · CAD footprint, computed")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Compare" }));
    fireEvent.click(screen.getByRole("button", { name: "Back to 3D" }));
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({ faceView: false }));
    fireEvent.click(screen.getByRole("button", { name: "Rear tray" }));
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({ ghostDeltaKey: "7:part:tray" }));
    expect(screen.getByText("old revision dashed · ΔV −0.55 cm³ · computed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "5-inch" }));
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({ ghostDeltaKey: null }));
    fireEvent.click(screen.getByRole("button", { name: "Compare" }));
    fireEvent.click(screen.getByRole("button", { name: /Unchanged \(1\)/ }));
    fireEvent.click(screen.getByRole("button", { name: "Pi DSI port" }));
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({ ghostDeltaKey: null }));
  });

  it("files the other revision's display question under a collapsed group outside Compare", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    fireEvent.click(await screen.findByRole("button", { name: "5-inch" }));
    fireEvent.click(screen.getAllByRole("button", { name: "5-inch display" })[0]);
    const inspector = within(screen.getByRole("complementary", { name: "Selection details" }));
    const group = inspector.getByText("Other revision (7-inch) · 1").closest("details");
    expect(group).not.toHaveAttribute("open");
    expect(within(group).getByText("Check pilot hole engagement")).toBeInTheDocument();
    expect(inspector.getByText("Display lug thread/engagement nominal only").closest("details")).toBeNull();
  });

  it("uses the same blocker number on the pin, tree and inspector and keeps the qualifier intact", async () => {
    render(<FieldDeckScene {...FIELDDECK} />);
    const filter = await screen.findByRole("button", { name: "Physical fit unknown · not tested · 5 tracked questions" });
    const scene = screen.getByTestId("fielddeck-scene");
    const pin = scene.querySelector('[data-question-number="1"]');
    expect(pin).toHaveTextContent(/^1$/);
    expect(pin.closest("[data-pin-anchor]")).toHaveAttribute("data-pin-anchor", "5:part:display");
    expect([...scene.querySelectorAll("[data-anchor]")].map((label) => label.textContent)).toEqual(["5-inch display"]);
    fireEvent.click(await screen.findByRole("button", { name: "Rear tray" }));
    expect([...scene.querySelectorAll("[data-anchor]")].map((label) => label.textContent)).toEqual([
      "Rear trayold revision dashed · ΔV −0.55 cm³ · computed",
    ]);
    expect(scene.querySelector("[data-anchor] .fd-label-detail")).toHaveTextContent(/^old revision dashed · ΔV/);
    expect(scene.querySelectorAll("[data-leader]")).toHaveLength(1);
    fireEvent.click(pin);
    const inspector = within(screen.getByRole("complementary", { name: "Selection details" }));
    expect(inspector.getByRole("heading", { name: "Touch Display 2, 5-inch · nominal only" })).toBeVisible();
    const name = inspector.getByRole("heading", { name: "Touch Display 2, 5-inch · nominal only" });
    const fit = inspector.getByText("Physical fit · Unknown");
    const metadata = inspector.getByText("Vendor model · added");
    expect(name.nextElementSibling).toBe(fit);
    expect(fit.nextElementSibling).toBe(metadata);
    expect(metadata.nextElementSibling).toHaveTextContent("Open questions");
    expect(inspector.getByText("Check pilot hole engagement").closest("li")).toHaveTextContent("7-inch revision");
    expect(inspector.getByRole("heading", { name: "Evidence" }).previousElementSibling).toBe(inspector.getByText("Check pilot hole engagement").closest("ul"));
    expect(inspector.queryByText(/^Physical fit$/)).toBeNull();
    expect(inspector.getByText("Display lug thread/engagement nominal only").previousElementSibling)
      .toHaveTextContent(/^1 · 5-inch display$/);
    fireEvent.click(filter);
    const tree = within(screen.getByRole("complementary", { name: "Part tree" }));
    expect(filter).toHaveAttribute("aria-pressed", "true");
    expect(tree.queryByRole("region", { name: "Added" })).toBeNull();
    expect(tree.getByRole("button", { name: "1 Display lug thread/engagement nominal only" }))
      .toHaveAttribute("data-linked", "true");
    fireEvent.click(screen.getByRole("button", { name: "7-inch" }));
    expect(scene.querySelector('[title="Check pilot hole engagement"]')).toBeInTheDocument();
  });

  it("switches between narrow sheets and keeps the current selection in the peek", async () => {
    narrow = true;
    render(<FieldDeckScene {...FIELDDECK} />);
    const more = await screen.findByRole("button", { name: "More" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("slider", { name: "Explode" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Fielddeck display swap" })).toBeVisible();
    expect(screen.queryByText("7-inch → 5-inch")).toBeNull();
    expect(screen.getByRole("button", { name: "Face view" })).toHaveClass("fd-face-pill");
    // The offset readout lives in the More sheet, not as loose text on the canvas.
    expect(document.querySelector(".fd-offset-caption")).toBeNull();
    fireEvent.click(more);
    expect(screen.getByRole("slider", { name: "Explode" })).toBeVisible();
    expect(within(document.getElementById("fd-options")).getByText("Presentation offset · 60%")).toBeVisible();
    expect(within(document.getElementById("fd-options")).getByRole("button", { name: "Face view" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Start tour" })).toBeVisible();
    const key = screen.getByRole("button", { name: "Key" });
    expect(key).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(key);
    expect(screen.getByRole("group", { name: "Shape source" })).toBeVisible();
    fireEvent.click(key);
    fireEvent.click(screen.getByRole("button", { name: "Next stop" }));
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(update).toHaveBeenLastCalledWith(expect.objectContaining({
      selectedKeys: ["5:part:pi4-dsi", "5:part:display"],
      cameraCue: { stopIndex: 1 },
    }));
    expect(screen.getByRole("button", { name: /^Physical fit unknown\s*5 tracked$/ })).toBeVisible();
    const panels = within(screen.getByRole("group", { name: "Scene panels" }));
    const parts = panels.getByRole("button", { name: "Parts" });
    const details = panels.getByRole("button", { name: "Inspector" });
    const blockers = panels.getByRole("button", { name: "Blockers" });
    expect(parts).toHaveAttribute("aria-expanded", "false");
    expect(details).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("complementary", { name: "Part tree" })).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Selection details" })).toBeNull();

    fireEvent.click(parts);
    const tree = within(screen.getByRole("complementary", { name: "Part tree" }));
    fireEvent.click(tree.getByRole("button", { name: "DSI FFC" }));
    expect(parts).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("fielddeck-scene").querySelector(".fd-peek"))
      .toHaveTextContent(/DSI FFC.*Physical fit · Unknown.*A.*Pi DSI port.*B.*Touch Display 2.*Pin mapping unknown/);
    const annotations = screen.getByLabelText("Scene callouts");
    expect(annotations.querySelector("[data-anchor]")).toBeNull();
    // The active interface keeps its own pins on a phone, repelled from the pill.
    expect(annotations.querySelectorAll("[data-interface-question]").length).toBeGreaterThan(0);
    // Below 640 px an interface selection hides the pins that are not part of it.
    expect(annotations.querySelector('[data-question-number="1"]')).toBeNull();
    expect(screen.getByTestId("fielddeck-scene").querySelector(".fd-peek")).toHaveTextContent("Signal voltage unknown");

    fireEvent.click(details);
    expect(parts).toHaveAttribute("aria-expanded", "false");
    expect(details).toHaveAttribute("aria-expanded", "true");
    expect(screen.queryByRole("complementary", { name: "Part tree" })).toBeNull();
    const inspector = within(screen.getByRole("complementary", { name: "Selection details" }));
    expect(inspector.getByText("Routing unknown")).toBeVisible();
    expect(inspector.getByText("Pin mapping unknown")).toBeVisible();

    fireEvent.click(blockers);
    expect(details).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("complementary", { name: "Selection details" })).toBeNull();
    expect(tree.getByRole("region", { name: "Blockers" })).toBeVisible();
    expect(tree.queryByRole("region", { name: "Added" })).toBeNull();
    fireEvent.click(blockers);
    expect(screen.queryByRole("complementary", { name: "Part tree" })).toBeNull();
  });
});
