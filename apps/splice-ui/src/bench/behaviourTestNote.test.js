import { describe, expect, it } from "vitest";
import { behaviourTestNote } from "./behaviourTestNote.js";

describe("behaviourTestNote", () => {
  it("names what will be run and what still needs a person", () => {
    const note = behaviourTestNote({ request_reading: { ran: true }, function_checks: { class: "liquid_tank", not_checked: [{}] } });
    expect(note).toContain("keeping a tank's level");
    expect(note).toContain("1 thing the request asks for has no test and needs a person");
  });

  it("never lets an unread request look like a tested one", () => {
    const note = behaviourTestNote({ request_reading: { ran: false, why: "no model answered" }, function_checks: null });
    expect(note).toContain("No behaviour test: the request could not be read (no model answered)");
    expect(behaviourTestNote({ function_checks: null })).toContain("no model read the request");
    expect(behaviourTestNote({ request_reading: { ran: true }, function_checks: { class: null } })).toContain("no test for this kind");
  });
});
