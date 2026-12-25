import { describe, expect, it, vi } from "vitest";
import { loudness, pitch, sound } from "./sound.js";

describe("what one hears", () => {
  it("is higher the faster it goes, soft when it is held fast, and nothing when no current flows", () => {
    expect(pitch(1)).toBeGreaterThan(pitch(0.4)); expect(loudness(1, 0.13)).toBeGreaterThan(loudness(0, 0.5)); expect(loudness(0, 0.5)).toBeGreaterThan(0); expect(loudness(0, 0)).toBe(0);
  });
  it("makes no sound, and asks the browser for none, before somebody turns it on", () => {
    const Audio = vi.fn(); const s = sound(Audio); s.hear({ share: 1, amps: 0.2 }); s.knock(); expect(Audio).not.toHaveBeenCalled();
  });
});
