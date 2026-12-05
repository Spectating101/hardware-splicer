import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MeasuresView } from "./views.jsx";

const MEASURES = {
  checkers: { record: "r1.json", question: "Q", cases: 2, captured: "2026-11-27", rows: [{ name: "KiCad ERC", caught: 1 }] },
  routers: { record: "r2.json", question: "Q", rows: [] },
};

const link = (name) => screen.getByRole("link", { name });
const place = (id, top) => vi.spyOn(document.getElementById(id), "getBoundingClientRect").mockReturnValue({ top });
const scrollTo = (y) => act(() => {
  window.scrollY = y;
  window.dispatchEvent(new Event("scroll"));
});

describe("MeasuresView section index", () => {
  beforeEach(() => {
    // Run the frame at once; return 0 as no frame is left pending.
    vi.stubGlobal("requestAnimationFrame", (cb) => { cb(); return 0; });
    Object.defineProperty(document.documentElement, "scrollHeight", { configurable: true, value: 5000 });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    window.scrollY = 0;
  });

  it("starts on the first section", () => {
    render(<MeasuresView measures={MEASURES} />);
    expect(link("Schematic checkers on held-out bugs")).toHaveAttribute("aria-current", "location");
  });

  it("follows the section whose top has passed the reading line", () => {
    render(<MeasuresView measures={MEASURES} />);
    // jsdom's window is 768 px tall, so the reading line is at 307 px. A sliver of checkers stays visible above routers.
    place("measure-checkers", -445);
    place("measure-routers", 124);
    scrollTo(600);
    expect(link("Routers on designers' boards")).toHaveAttribute("aria-current", "location");
    expect(link("Schematic checkers on held-out bugs")).not.toHaveAttribute("aria-current");

    place("measure-checkers", 124);
    place("measure-routers", 690);
    scrollTo(100);
    expect(link("Schematic checkers on held-out bugs")).toHaveAttribute("aria-current", "location");
  });

  it("marks the last section once the page is scrolled to the bottom", () => {
    render(<MeasuresView measures={MEASURES} />);
    place("measure-checkers", -900);
    place("measure-routers", 500);
    scrollTo(5000 - 768);
    expect(link("Routers on designers' boards")).toHaveAttribute("aria-current", "location");
  });
});
