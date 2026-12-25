import { describe, expect, it } from "vitest";
import { reviewInWords } from "./reviewWords.js";

const SAID = { review: "00c8", blocking: 1, summary: "It can be built as it is", earlier: [{ id: "R7-1", closed: true, why: "Both leave 2 mm" }, { id: "R7-2", closed: false, why: "Nothing was changed." }],
  findings: [{ blocking: false, where: "design/assembly.md line 95", claim: "The tape stands 22 degrees past", would_mend: "Say 30 degrees less the play" }, { blocking: true, claim: "The fuse is too large." }] };
const WORDS = `It can be built as it is.

The reader found 1 point that stops it.

## Has to be mended first

- **The fuse is too large.**

## Smaller points

- **The tape stands 22 degrees past.** What would mend it: Say 30 degrees less the play. It stands in design/assembly.md line 95.

## What became of the points found before

- Settled. Both leave 2 mm.
- Still open. Nothing was changed.`;

describe("a second reader's answer", () => {
  it("is put into sentences, whether the fields stand alone or in a text", () => {
    expect(reviewInWords(JSON.stringify(SAID, null, 1))).toBe(WORDS);
    expect(reviewInWords(`(Shortened.)\n\`\`\`json\n${JSON.stringify(SAID, null, 1)}\n\`\`\``)).toBe(WORDS);
  });

  it("stays as it is where it is written in words, and is never shown as code", () => {
    expect(reviewInWords("Blocking: 2\n\n1. The relay sticks.")).toBe("The reader found 2 points that stop it.\n\n1. The relay sticks.");
    expect(reviewInWords("Blocking: 0. Fine.")).toBe("The reader found nothing that stops it. Fine.");
    expect(reviewInWords('{"review": "00c8", "find')).not.toMatch(/[{}]/);
  });
});
