import { describe, expect, it } from "vitest";
import { drawnBySoftware } from "./studio.js";

describe("a machine without a graphics card", () => {
  it("is known by the name of what draws", () => {
    for (const name of ["ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)", "llvmpipe (LLVM 19.1.7, 256 bits)", "Microsoft Basic Render Driver"]) expect(drawnBySoftware(name)).toBe(true);
    for (const name of ["ANGLE (Intel, Mesa Intel(R) UHD Graphics 630 (CFL GT2), OpenGL ES 3.2)", "Adreno (TM) 642L", "Apple GPU", ""]) expect(drawnBySoftware(name)).toBe(false);
  });
});
