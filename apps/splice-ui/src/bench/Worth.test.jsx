import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { money, Worth, WorthLine } from "./Worth.jsx";

const PAGE = "https://shop.example.tw/turner";
const find = (more) => ({ item: "A turner", ntd: 544, door_ntd: 604, delivery_ntd: 60, delivery_said: false, link: PAGE, on: "2026-12-26", basis: "seen", condition: "new", price_is: "asked", does: "all", lacks: "", more: "", variant: "", sold: 0, counts: true, with: [], ...more });
const answer = (more) => ({
  kind: "make", for: "both", not_opened: 0, rate_ntd_h: null, broken: "", from_version: null, moves: null, mend: null, left_out: [], claim_boundary: "Not a promise.",
  verdict: { is: "buy", title: "Buy it finished", says: "It costs less than making one.", next: null, because: [
    { what: "A finished one, at the door", adds: "", ntd: [604, 604], basis: "seen", from: [find()] }, { what: "Making one with delivery", adds: "5 to 9 hours of work", ntd: [1114, 1114], basis: "estimate", from: [] }] },
  cost: { parts: [664, 734], delivery: [415, 415], tools: [0, 0], one: [1079, 1149], point: 1114, listed: { ntd: 1114, delivery: true }, besides: 0, from: [], each_of_ten: [700, 800], delivery_estimated: false, delivery_open: "", unpriced: [], again_unknown: ["a dead oven"], at_least: false, estimated_ntd: 140, once: [], own: [{ thing: "a dead oven", brings: null, from: [], listed: null }], basis: "estimate" },
  hours: { first: [5, 9], again: [3, 4], each_of_ten: [3.2, 4.5], by: "the designer", untimed: [] },
  price: { ntd: [544, 544], at_most: true, sold: 0, rows: [find()], part: [] }, demand: { level: "none", says: "No sign that anybody wants it was found", signs: [], looked: ["a board"] },
  left: { one: { ntd: [-605, -535], an_hour: null, pays: "no" }, ten: { ntd: [-256, -156], an_hour: null, pays: "no" }, one_is_for: "sale", at_most: true, needs_ntd: 1400 },
  yardstick: { ntd: 196, says: "the minimum wage in Taiwan", link: "https://www.mol.gov.tw/", on: "2026-12-26" }, fee: { share: null }, way: { ask: [{ is: "always", ask: "Who answers if it hurts somebody?", whom: "A maker answers.", link: null }], unsaid: ["radio"] }, ...more });
let sent;
const serve = (reply) => { sent = []; global.fetch = vi.fn((url, init) => { sent.push([String(url), init?.method ?? "GET", init?.body]); return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(reply) }); }); };
beforeEach(() => serve(answer()));
afterEach(() => { vi.useRealTimers(); });

describe("what a project is worth", () => {
  it("puts the answer and its two figures first, each with where it comes from", async () => {
    render(<Worth id="a" onParts={() => {}} />);
    expect(await screen.findByRole("heading", { name: "Buy it finished" })).toBeInTheDocument();
    expect(screen.getByText("NT$604", { selector: ".wo-rest .wo-money" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Page, 26 Dec" })[0]).toHaveAttribute("href", PAGE);
  });
  it("lets an estimate look like one", async () => {
    render(<Worth id="a" onParts={() => {}} />);
    const rough = await screen.findByText("about NT$1,114", { selector: ".wo-rest .wo-money" });
    expect(rough).toHaveClass("is-rough");
    expect(screen.getByRole("button", { name: "From the parts list, some of it guessed" })).toBeInTheDocument();
  });
  it("shows the sum that the parts page shows, and says what the range round it comes from", async () => {
    render(<Worth id="a" onParts={() => {}} />);
    expect(await screen.findByText(/HS reckons with NT\$1,079 to 1,149/)).toHaveTextContent("a guess can be a quarter off");
    expect(screen.queryByText(/not in the sum under Parts and cost/)).toBeNull();
  });
  it("says so where the list's own sum leaves out delivery", async () => {
    const a = answer(); serve({ ...a, cost: { ...a.cost, listed: { ntd: 699, delivery: false } } });
    render(<Worth id="a" onParts={() => {}} />);
    expect(await screen.findByText("not in the sum under Parts and cost, NT$699")).toBeInTheDocument();
  });
  it("never shows an asking price as more than the most one could get", async () => {
    render(<Worth id="a" onParts={() => {}} />);
    expect(await screen.findByText("at most −NT$535")).toBeInTheDocument();
    expect(screen.getByText(/Nobody was seen paying these prices/)).toHaveTextContent("nine more of a dead oven");
  });
  it("says that HS cannot tell where the page's own name leaves it open", async () => {
    serve(answer({ price: { ntd: [544, 544], at_most: true, sold: 0, rows: [find({ basis: "told", doubt: true, page_name: "電動轉盤" })], part: [] } }));
    render(<Worth id="a" onParts={() => {}} />);
    expect(await screen.findByText(/HS saw the price, not that it is this/)).toBeInTheDocument();
    expect(screen.getByText(/Its page calls it/)).toHaveTextContent("電動轉盤");
  });
  it("offers to have it looked up only where something is missing and somebody can", async () => {
    const ask = vi.fn(() => Promise.resolve());
    serve(answer({ price: { ntd: null, at_most: true, sold: 0, rows: [], part: [] } }));
    const { unmount } = render(<Worth id="a" onParts={() => {}} onAsk={ask} />);
    fireEvent.click(await screen.findByRole("button", { name: "Have it looked up" }));
    await waitFor(() => expect(ask).toHaveBeenCalledWith(expect.stringContaining("worth.json")));
    unmount();
    render(<Worth id="a" onParts={() => {}} />);
    await screen.findByRole("heading", { name: "Buy it finished" });
    expect(screen.queryByRole("button", { name: "Have it looked up" })).toBeNull();
  });
  it("keeps what an hour counts, and an empty field takes it away", async () => {
    serve(answer({ rate_ntd_h: 250 }));
    render(<Worth id="a" onParts={() => {}} />);
    const field = await screen.findByLabelText(/An hour of your work/);
    fireEvent.change(field, { target: { value: "" } });
    await act(async () => { fireEvent.submit(field.closest("form")); });
    expect(sent.find(([, how]) => how === "PUT")).toEqual([expect.stringContaining("/v1/builds/worth/hour"), "PUT", JSON.stringify({ rate_ntd_h: null })]);
  });
  it("writes money as a price is written", () => {
    expect([money([1200, 1200]), money([-97, 53]), money([10, 1500]), money(null)]).toEqual(["NT$1,200", "−NT$97 to 53", "NT$10 to 1,500", "not known"]);
  });
});

it("says one line of a wish, and nothing where nothing is asked", async () => {
  vi.useFakeTimers();
  serve({ says: "What it is worth is not known yet." });
  const { rerender } = render(<WorthLine goal="" have={[]} live />);
  await act(async () => { vi.advanceTimersByTime(1000); });
  expect(sent).toHaveLength(0);
  rerender(<WorthLine goal="Make me a small lamp" have={[]} live />);
  await act(async () => { vi.advanceTimersByTime(1000); });
  expect(screen.getByTestId("worth-line")).toHaveTextContent("not known yet");
});
