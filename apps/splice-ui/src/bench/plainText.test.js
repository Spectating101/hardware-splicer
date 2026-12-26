import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { plainText } from "./tools3d.js";

describe("a name out of a stranger's file", () => {
  it("is written as text into the drawing over a model, whatever it holds", () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const name of ["<image href=x onerror=alert(1)>", "</text><svg onload=alert(1)>", "R1 & \"C2\" 'x'"]) {
      svg.innerHTML = `<text>${plainText(name)}</text>`;
      expect(svg.querySelectorAll("*")).toHaveLength(1); expect(svg.textContent).toBe(name);
    }
  });

  it("goes through it in the one place that writes a drawing as text", () => {
    const code = readFileSync("src/bench/ModelViewer3D.jsx", "utf8");
    expect(code.match(/<text [^`]*`/g)).toHaveLength(1); expect(code).toContain("${plainText(text)}</text>`");
  });
});
