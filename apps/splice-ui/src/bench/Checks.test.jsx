import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { meaning, outcome } from "./buildWords.js";
import { Checks } from "./Checks.jsx";
import { KnownSoFar } from "./Joins.jsx";
import { BuyInstead } from "./Reading.jsx";
import { faultsOf, spliceOf } from "./splice.js";

const nothing = () => {};
const show = (check, fit = { what: "Fit", state: "clear", says: "no two of the 58 solids in the model run into each other", faults: [] }, made = {}) =>
  render(<Checks faults={[]} rows={[]} made={{ tested: [], ...made }} check={check} judged={{ checks: [fit] }} onPanel={nothing} onStep={nothing} onPick={nothing} />);
const row = (name) => screen.getByText(name, { selector: "strong" }).closest("button");
const mark = (name) => row(name).querySelector(".dk-mark").dataset.state;
const found = (more) => ({ read_by: "a fresh Claude", wrong: [{ by: "Claude", title: "The two live heatsinks will touch", harm: "danger", ...more }] });

describe("the tick of a check", () => {
  it("stands where nobody says otherwise", () => { show({ read_by: "a fresh Claude", wrong: [] }); expect(mark("Fit")).toBe("fits"); });
  it("goes where the reader before buying found that it does not hold", () => {
    show(found({ against: "fit" }));
    expect(mark("Fit")).toBe("open");
    expect(row("Fit")).toHaveTextContent("The reader before buying says otherwise: The two live heatsinks will touch");
  });
  it("goes for a serious finding that does not say what it speaks against", () => { show(found({})); expect(mark("Fit")).toBe("open"); });
  it("stays for a finding about something else", () => { show(found({ against: "wiring" })); expect(mark("Fit")).toBe("fits"); });
  it("is not given where sizes are assumed", () => {
    show(null, { what: "Fit", state: "not_known", says: "clear in the model; the sizes of 9 parts are assumed", faults: [] });
    expect(mark("Fit")).toBe("open");
    expect(row("Fit")).toHaveTextContent("the sizes of 9 parts are assumed");
  });
});

describe("the line of the tests", () => {
  const at = (faults, tested) => { render(<Checks faults={faults} rows={[]} made={{ tested }} judged={{ checks: [] }} onPanel={nothing} onStep={nothing} onPick={nothing} />); return mark("Tests"); };
  const ran = [{ says: "One press starts it", runs: 1, passed: 1 }];
  it("is red for a test that found a fault, and not for a thing somebody still has to measure", () => {
    expect(at([{ key: "a", says: "Nothing shows that the socket fits the plug", by: "Settle before you buy", stops: true, step: "tests", on: [] }], ran)).toBe("open");
  });
  it("is red where one of HS's tests failed", () => { expect(at([{ key: "a", says: "too heavy", by: "HS's tests", stops: true, step: "tests", on: [] }], ran)).toBe("refused"); });
});

describe("a check of HS that broke", () => {
  const says = "HS's own check of the wiring broke, so nobody looked. That is a fault in HS, not in the design";
  it("is red and in plain words, and never not known", () => {
    show(null, { what: "Wiring", state: "broke", says, faults: [says] });
    expect(mark("Wiring")).toBe("refused");
    expect(row("Wiring")).toHaveTextContent("so nobody looked");
  });
  it("counts among what is to settle", () => {
    const build = { request: { have: [] } }; const made = { files: [], parts: { rows: [] } };
    const got = faultsOf({ build, made, model: spliceOf({ build, made }), judged: { checks: [{ what: "Wiring", state: "broke", says, faults: [says] }] } });
    expect(got).toEqual([expect.objectContaining({ says, stops: true })]);
    expect(faultsOf({ build, made, model: spliceOf({ build, made }), wiring: { broke: says, rows: [] } })[0]).toMatchObject({ says, stops: true });
  });
});

describe("buying it finished", () => {
  it("says so when nobody looked", () => { show(null, undefined, { buy_instead: { state: "not_asked", found: [] } }); expect(row("Buy it finished")).toHaveTextContent("nobody has looked"); });
  it("shows the product with its page, its price and what it lacks", () => {
    render(<BuyInstead answer={{ state: "answered", found: [{ item: "Bench supply 30 V 5 A", link: "https://shop.example/1", ntd: 1290, does: "part", lacks: "no plug for the phone.", seen: true }] }} />);
    expect(screen.getByRole("link", { name: "Bench supply 30 V 5 A" })).toHaveAttribute("href", "https://shop.example/1");
    expect(screen.getByTestId("buy-instead")).toHaveTextContent("NT$1,290. Does a part of the job. It lacks: no plug for the phone.");
  });
  it("sets the finished product, with delivery, beside a rough sum of building", () => {
    render(<BuyInstead answer={{ answer: "buy", need: "Water the plants while away", says: "It costs less.", build_ntd: 860, build_counts: "9 parts, 3 sellers.", found: [{ item: "Watering timer", link: "https://shop.example/2", ntd: 580, delivery_ntd: 50, does: "all", lacks: "one outlet, not two", seen: true }] }} />);
    const said = screen.getByTestId("buy-instead");
    expect(said).toHaveTextContent("The designer would buy one finished");
    expect(said).toHaveTextContent("What it is for: Water the plants while away");
    expect(said).toHaveTextContent("NT$630 with delivery. Does the job. It lacks: one outlet, not two.");
    expect(said).toHaveTextContent("Building it: about NT$860, a rough count (9 parts, 3 sellers).");
  });
  it("stands in the middle of the screen while nothing is drawn", () => {
    const { rerender } = render(<KnownSoFar goal="Water my plants" rows={[]} bought={{ answer: "buy", says: "It costs less.", found: [] }} />);
    expect(screen.getByTestId("buy-instead")).toHaveTextContent("It costs less.");
    rerender(<KnownSoFar goal="Water my plants" rows={[]} bought={{ state: "not_asked", found: [] }} />);
    expect(screen.getByText("Water my plants")).toBeInTheDocument();
  });
});

it("never shows a design as better because a paper about it is gone", () => {
  const kept = { kept: true, state: "done", standing: { state: "reviewed", says: "Reviewed, not built" } };
  const gone = [{ kind: "papers", blocks: true, says: "the design itself cannot be found", next: "Bring its folder back." }];
  expect(outcome(kept).tone).toBe("reviewed");
  expect(outcome({ ...kept, open_points: gone })).toMatchObject({ tone: "problems", label: "Papers cannot be found" });
  const done = { state: "done", stage: "finished", ok: true, tested: true, known_faults: null };
  expect(outcome(done).tone).toBe("ok");
  expect(outcome({ ...done, lost: true })).toMatchObject({ tone: "problems", label: "Papers cannot be found" }); // as a card of the list has it
  expect(outcome({ ...done, state: "running", lost: true }).label).toBe("Working on it");
  const read = { ...done, tests: { class: "behaviour" }, result: { ok: true }, reading: { readings: 0, tried: true, known: null, lost: true } };
  expect(meaning(read, { rules: [{ result: "passed" }] })).toContain("those readings cannot be found");
  expect(meaning(read, { rules: [{ result: "passed" }] })).not.toContain("Nobody has read");
});

it("says that it is the person's turn on a desk nobody works at", () => {
  expect(outcome({ state: "waiting", stage: "session" }).label).toBe("Your turn");
  expect(outcome({ state: "waiting", stage: "allowance" }).label).toBe("Waiting");
});
