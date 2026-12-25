import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { Markdown, parseMarkdown } from "./markdown.jsx";
import { flat, readMeasured, splitVerdict } from "./JobsView.jsx";

describe("kit markdown", () => {
  it("reads headings, rules, lists that run on over indented lines, tables and code", () => {
    const blocks = parseMarkdown("# Wiring\n\nMains feed.\n---\n- **Q0** (`BREAKER_3P_40A`)\n  rated 40 A\n- Q1\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nSET P 3.0\n```");
    expect(blocks.map((b) => b.type)).toEqual(["heading", "para", "rule", "list", "table", "code"]);
    expect(blocks[3].items).toEqual(["**Q0** (`BREAKER_3P_40A`) rated 40 A", "Q1"]);
    expect(blocks[4]).toEqual({ type: "table", head: ["a", "b"], rows: [["1", "2"]] });
  });
});

describe("what a document says, on the page", () => {
  it("keeps a list inside its numbered step, and the numbers after it", () => {
    render(<Markdown text={"1. Mark the cut\n   - left half\n   - right half\n2. Cut it\n\n3. Sand it"} />);
    const [first, , second] = screen.getAllByRole("list");
    expect([...first.children].map((li) => li.firstChild.textContent)).toEqual(["Mark the cut", "Cut it"]);
    expect(within(first).getAllByRole("listitem")).toHaveLength(4);
    expect(second).toHaveAttribute("start", "3");
  });

  it("opens web links apart, asks for the others, and leaves words alone that only look like marks", () => {
    const { container } = render(<Markdown text={"See [the shop](https://shop.example/a_(b)) and [the rules](rules.md) or `look.png`; 2 * 3 * 4 is *not* slanted at 5*6."}
      links={(href) => (href === "rules.md" ? { href: "#rules" } : href.startsWith("http") ? { href } : null)} />);
    expect(screen.getByRole("link", { name: "the shop" })).toHaveAttribute("href", "https://shop.example/a_(b)");
    expect(screen.getByRole("link", { name: "the rules" })).toHaveAttribute("href", "#rules");
    expect(screen.queryByRole("link", { name: "look.png" })).toBeNull();
    expect([...container.querySelectorAll("em")].map((e) => e.textContent)).toEqual(["not"]);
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

it("does not show the marks a design puts round its figures, but leaves a program's text alone", () => {
  const { container } = render(<Markdown text={"Bore <!--=ring.bore-->12.4<!--/=--> mm wide.\n\n```\n<!-- kept -->\n```"} />);
  expect(container.querySelector("p").textContent).toBe("Bore 12.4 mm wide.");
  expect(container.querySelector("pre").textContent).toContain("<!-- kept -->");
  expect(container.textContent).not.toContain("ring.bore");
});
