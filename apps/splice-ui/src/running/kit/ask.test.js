import { describe, expect, it } from "vitest";
import { contactOf } from "./ask.js";

const at = { goal: "run it without its battery", device: "Phone", by: "battery connector", amps: 3 };
const read = (sources) => async (goal, have) => ({ joins: { needs: [{ what: "cooling" }, { what: "power", by: "battery connector", say: "one cell", figures: { v: [3.7, 4.4], limit_v: 4.45, boot_min_v: 3.6, a_peak: 3 }, sources: sources(have[1].name) }] } });

describe("asking HS about a contact", () => {
  it("shows HS's own figures and its answer for the voltage asked", async () => {
    const c = await contactOf(read((name) => [{ device: "Phone", state: "refused", why: "itself" }, { device: name, state: name.startsWith("4 V") ? "fits" : "refused", why: name }]), at);
    expect(c.contact).toMatchObject({ from_v: 3.7, to_v: 4.4, limit_v: 4.45, amps: 3 });
    expect(await c.offer(4)).toEqual({ state: "fits", why: "4 V 3 A adapter", missing: null });
    expect((await c.offer(12)).state).toBe("refused");
  });
  it("says so instead of guessing when HS has no answer", async () => {
    await expect(contactOf(read(() => []), at)).rejects.toThrow("no answer");
    await expect(contactOf(async () => ({}), at)).rejects.toThrow("no answer");
  });
});
