import { describe, expect, it } from "vitest";
import { parseMarkdown } from "./markdown.jsx";
import { flat, readMeasured, splitVerdict } from "./JobsView.jsx";

describe("kit markdown", () => {
  it("reads headings, rules, lists that run on over indented lines, tables and code", () => {
    const blocks = parseMarkdown("# Wiring\n\nMains feed.\n---\n- **Q0** (`BREAKER_3P_40A`)\n  rated 40 A\n- Q1\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nSET P 3.0\n```");
    expect(blocks.map((b) => b.type)).toEqual(["heading", "para", "rule", "list", "table", "code"]);
    expect(blocks[3].items).toEqual(["**Q0** (`BREAKER_3P_40A`) rated 40 A", "Q1"]);
    expect(blocks[4]).toEqual({ type: "table", head: ["a", "b"], rows: [["1", "2"]] });
  });
});

describe("job report helpers", () => {
  it("splits a suite's verdict from what it measured, and flattens measured values", () => {
    expect(splitVerdict("pass {'max_temp': 73.2}")).toEqual(["pass", "{'max_temp': 73.2}"]);
    expect(splitVerdict("FAIL")).toEqual(["FAIL", ""]);
    expect(flat({ critical_speed: { rpm: 900, margin: 0.4 } })).toBe("critical speed rpm 900 · margin 0.4");
    expect(readMeasured("{'max_temp': 70.1, 'level': [49.5, 53.7], 'delivered_share': [], 'ok': True}"))
      .toBe("max temp 70.1 · level 49.5, 53.7 · ok true");
    expect(readMeasured("not a dict")).toBe("not a dict");
  });
});
