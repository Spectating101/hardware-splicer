import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Bench from "./Bench.jsx";

const IDEA = { understood: "A motor from your printer opens the curtain.", verdict: "as_asked", verdict_why: "", later: [], questions: [],
  lines: [{ id: "a1", says: "Open the curtains.", from: "said" }, { id: "a2", says: "At 07:00 it opens.", from: "assumed", why: "people want light" }, { id: "a3", says: "It beeps when it jams.", from: "assumed", why: "so you hear it" }] };
const B = { id: "w1", title: "Curtain opener", started_at: 1, finished_at: null, error: null, turns: [], result: null, idea: IDEA, tests: null,
  request: { goal: "make my old printer open the curtains", have: [{ name: "printer", condition: "" }], budget_ntd: null } };
const EMPTY = { files: [], parts: { rows: [] }, failures: [], gate_problems: [], not_tested: [], tested: [], measure_first: [] };

let answers;
let sent;
beforeEach(() => {
  sent = [];
  answers = { "GET /v1/builds": { designers: [{ id: "h:a", label: "Gemini Helium (main)", ready: false, left: 1, until: 9e9 }, { id: "n:b", label: "Gemini Neon (b)", ready: true, left: 97 }, { id: "n:a", label: "Gemini Neon (a)", ready: true, left: 40 }], can_start_at: null, builds: [] },
    "GET /v1/bench/jobs": { jobs: [], heldout_jobs: [] }, "GET /v1/bench/design-boards": { boards: [] }, "GET /v1/builds/w1/made": EMPTY };
  vi.stubGlobal("fetch", vi.fn(async (url, init = {}) => {
    const key = `${init.method || "GET"} ${String(url).replace(/^\/api/, "").split("?")[0]}`;
    if (init.body) sent.push([key, JSON.parse(init.body)]);
    const body = typeof answers[key] === "function" ? answers[key]() : answers[key];
    return { ok: Boolean(body) && !body.fail, status: body?.fail || (body ? 200 : 404), json: async () => body ?? {} };
  }));
  window.localStorage.clear();
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const open = async (build) => { answers["GET /v1/builds/w1"] = { ...B, ...build }; window.history.replaceState({}, "", "/?build=w1"); render(<Bench />); await screen.findByRole("heading", { name: "Curtain opener" }); return userEvent.setup(); };
const last = (key) => sent.filter(([k]) => k === key).pop()?.[1];

describe("a request on its way to a design", () => {
  it("asks its questions with an answer ready, and sends the answers and the changed assumptions together", async () => {
    const user = await open({ state: "waiting", stage: "question", status: { kind: "asking", says: "HS needs an answer before it starts.", next: "Answer.", do: ["answer", "accept", "stop"] },
      idea: { ...IDEA, questions: [{ id: "q1", ask: "Do children sleep there?", why: "A cord can hurt a child.", suggest: "No", options: ["Yes"] }] } });
    expect(screen.getByRole("radio", { name: /^No HS suggests this/ })).toBeChecked();
    await user.type(screen.getByLabelText("Your own answer: Do children sleep there?"), "Only on Sundays");
    await user.click(screen.getByRole("button", { name: "Change: At 07:00 it opens." }));
    const box = screen.getByRole("textbox", { name: "Change: At 07:00 it opens." });
    await user.clear(box);
    await user.type(box, "At 08:00 it opens.");
    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.getByText("Yours now")).toBeInTheDocument();
    answers["POST /v1/builds/w1/answer"] = B;
    answers["GET /v1/builds/w1"] = { ...B, state: "running", stage: "reading", status: { kind: "working", says: "HS is reading.", next: null, do: ["stop"] } };
    await user.click(screen.getByRole("button", { name: "Start with my answers" }));
    expect(last("POST /v1/builds/w1/answer")).toEqual({ answers: { q1: "Only on Sundays" }, lines: { a2: "At 08:00 it opens." } });
    expect(await screen.findByRole("button", { name: "Stop designing" })).toBeInTheDocument();
  });

  it("says why it waits in the engine's words, and starts a new version from a changed line", async () => {
    const user = await open({ state: "waiting", stage: "allowance", status: { kind: "waiting", says: "Waiting: the first designer is back at 14:00.", next: "Nothing to do.", do: ["now", "own_agent", "stop"] } });
    expect(screen.getByText("Waiting: the first designer is back at 14:00.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Change: It beeps when it jams." }));
    await user.click(screen.getByRole("button", { name: "Leave it out" }));
    answers["POST /v1/builds/w1/change"] = { ...B, id: "w2" };
    await user.click(screen.getByRole("button", { name: "Start again with 1 change" }));
    expect(last("POST /v1/builds/w1/change")).toEqual({ lines: { a3: "" } });
    await waitFor(() => expect(window.location.search).toContain("build=w2"));
  });

  it("gives the line for the person's own agent, and keeps the reason in view when a step is refused", async () => {
    const user = await open({ state: "error", stage: "designing", error: "OSError", status: { kind: "failed", says: "The disk is full.", next: "Make room.", do: ["now", "own_agent", "again"] } });
    answers["POST /v1/builds/w1/now"] = { fail: 409, detail: "This one is already going." };
    await user.click(screen.getByRole("button", { name: "Go on with this one" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    answers["POST /v1/builds/w1/own-agent"] = { folder: "~/handoff/w1", paste: "cd ~/handoff/w1 && claude \"Read START.md and do what it says.\"" };
    await user.click(screen.getByRole("button", { name: "Hand it to my own agent" }));
    expect(await screen.findByText(/cd ~\/handoff\/w1 && claude/)).toBeInTheDocument();
  });

  it("says no to what it does not make, and offers nothing but another request", async () => {
    await open({ state: "done", stage: "refused", idea: { ...IDEA, verdict: "no", lines: [] }, status: { kind: "refused", says: "HS does not make this.", next: null, do: ["again"] } });
    expect(within(screen.getByTestId("project")).getAllByRole("button").map((b) => b.textContent)).toEqual(["Ask for something else"]);
  });
});

describe("the question on the project screen", () => {
  it("starts from two letters, and says when no designer has anything left", async () => {
    answers["GET /v1/builds"] = { ...answers["GET /v1/builds"], can_start_at: 9e9 };
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    expect(await screen.findByText(/Every designer is used up\. Your request is kept and starts by itself on/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("What it should do"), "风扇");
    expect(screen.getByRole("button", { name: "Design it" })).toBeEnabled();
  });

  it("offers each designer once, with what it has left, and Claude only as the person's own choice", async () => {
    answers["GET /v1/builds/designers/claude"] = { on: false, can: true, why: null, explain: "It uses your plan." };
    answers["POST /v1/builds/designers/claude"] = { on: true, can: true, why: null, explain: "It uses your plan." };
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    await user.click(await screen.findByRole("button", { name: "Who designs it" }));
    expect(within(screen.getByRole("group", { name: "Who designs it" })).getAllByRole("radio").map((r) => r.parentElement.textContent)).toEqual(["HS picksThe best one that has something left", expect.stringMatching(/^Gemini HeliumUsed up, back on/), "Gemini Neon97% of the week left"]);
    const claude = await screen.findByRole("checkbox", { name: "Let Claude Code design too, on my own plan" });
    expect(claude).not.toBeChecked();
    await user.click(claude);
    expect(last("POST /v1/builds/designers/claude")).toEqual({ on: true });
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("group", { name: "Who designs it" })).toBeNull();
  });

  it("shows how much of the Claude plan stays the person's own, and lets them change it", async () => {
    answers["GET /v1/builds/designers/claude"] = { on: true, can: true, why: null, explain: "It uses your plan.", floor: 25, left: 62, week: 58, rests: null };
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    const user = userEvent.setup();
    await user.click(await screen.findByText("Budget, and how it is worked on"));
    await user.click(await screen.findByRole("radio", { name: "HS designs it alone" }));
    await user.click(await screen.findByRole("button", { name: "Who designs it" }));
    expect(await screen.findByText("62% is left now, 58% of the week.")).toBeVisible();
    const box = screen.getByRole("spinbutton", { name: "Per cent of my five hours that stay mine" });
    expect(box).toHaveValue(25);
    answers["POST /v1/builds/designers/claude"] = { on: true, can: true, explain: "It uses your plan.", floor: 70, left: 62, week: 58, rests: "Claude's five hours are under the floor you set: 62% left, and HS stops at 70%." };
    await user.clear(box);
    await user.type(box, "70{Enter}");
    expect(last("POST /v1/builds/designers/claude")).toEqual({ floor: 70 });
    expect(await screen.findByText(/under the floor you set/)).toBeVisible();
  });

  it("says what a design took of the Claude plan", async () => {
    await open({ state: "running", stage: "designing", claude_says: "Claude was asked 3 times for this: 412,000 tokens read.", status: { kind: "working", says: "x", do: ["stop"], line: null } });
    expect(screen.getByText(/Claude was asked 3 times/)).toBeVisible();
  });

  it("lets a person's own agent design from the start, so that nobody waits for a designer they will not use", async () => {
    answers["POST /v1/builds"] = { id: "w1" };
    window.history.replaceState({}, "", "/?view=new");
    render(<Bench />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("What it should do"), "water for my cat");
    await user.click(screen.getByRole("radio", { name: "My own agent does" }));
    expect(screen.getByText(/You get one line to paste/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Who designs it" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Write the job" }));
    expect(last("POST /v1/builds")).toMatchObject({ goal: "water for my cat", designer: "own" });
  });

  it("hands a design that is being made to the person's own agent with one click", async () => {
    const user = await open({ state: "running", stage: "designing", status: { kind: "working", says: "x", do: ["own_agent", "stop"], line: null } });
    answers["POST /v1/builds/w1/own-agent"] = { pending: true, says: "HS stops here, and your own agent takes over as soon as the step it is on has ended." };
    await user.click(screen.getByRole("button", { name: "Stop HS and hand it to my own agent" }));
    expect(await screen.findByText(/your own agent takes over/)).toBeVisible();
  });

  it("shows the line to paste without another click", async () => {
    await open({ state: "waiting", stage: "own_agent", handed: { folder: "~/handoff/w1", paste: "cd ~/handoff/w1 && claude" }, status: { kind: "waiting", says: "Handed to your own agent.", next: "Paste the line.", do: ["hand_back", "now", "stop"] } });
    expect(screen.getByText("cd ~/handoff/w1 && claude")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Show the line to paste" })).toBeNull();
  });

  it("says where a request stands in line, and that a plain draft is only that", async () => {
    await open({ state: "running", stage: "understanding", idea: { ...IDEA, plain: true }, status: { kind: "working", says: "x", do: ["stop"], line: "Standing in line for a reader: 2 calls ahead, about 3 minutes." } });
    expect(screen.getByText("Standing in line for a reader: 2 calls ahead, about 3 minutes.")).toBeVisible();
    expect(screen.getByText(/only|plain draft/)).toBeVisible();
  });

  it("shows for a line out of a device map where it comes from, with the page", async () => {
    await open({ state: "running", stage: "designing", status: { kind: "working", says: "Designing.", next: null, do: ["stop"] },
      idea: { ...IDEA, lines: [...IDEA.lines, { id: "own-1-d2", says: "A resistor of 2 to 14 kohm sits at the identity contact.", from: "assumed", inside: "own-1", why: "HS's map: from the maker's own firmware", pages: ["https://example.org/fw"] }] } });
    const line = (await screen.findAllByText(/A resistor of 2 to 14 kohm/))[0].closest("li");
    expect(line).toHaveTextContent("from the maker's own firmware");
    expect(within(line).getByRole("link", { name: "Open the page" })).toHaveAttribute("href", "https://example.org/fw");
  });
});
