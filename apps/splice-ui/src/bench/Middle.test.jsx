import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { Card } from "./Examples.jsx";
import { Middle } from "./Middle.jsx";

const seen = vi.hoisted(() => ({ paint: null, play: { ran: false }, ran: null }));
vi.mock("../running/Running.jsx", () => ({ default: (p) => { seen.ran = p; return <button type="button" onClick={p.onClose}>it runs</button>; } }));
vi.mock("./buildsApi.js", async (real) => ({ ...await real(), getPlayback: async () => seen.play }));
vi.mock("./ModelViewer3D.jsx", () => ({ default: ({ paint }) => { seen.paint = paint; return <p>the model</p>; } }));
beforeEach(() => { seen.paint = null; seen.play = { ran: false }; seen.ran = null; });

const paint = { colourOf: () => "#4a8f89", chosen: new Set() };
const made = { files: [{ path: "design/cad/assembly.step", shows: true }], best_model: "design/cad/assembly.step" };
const show = (source) => render(<Middle build={{ id: "1", title: "A light" }} made={made} pictures={[]} paint={paint} source={source} />);
const on = (name) => screen.getByRole("button", { name }).getAttribute("aria-pressed");

it("shows a thing as it will look, unless most of what is seen comes out of old devices", async () => {
  const { unmount } = show({ share: 0.43, knows: true });
  await screen.findByText("the model");
  expect(on("As it looks")).toBe("true");
  expect(seen.paint.colourOf).toBeNull();
  unmount();
  show({ share: 0.98, knows: true });
  await screen.findByText("the model");
  expect(on("By source")).toBe("true");
  expect(seen.paint.colourOf).toBe(paint.colourOf);
});

it("keeps the coloured view one click away, and says so when nothing is known", async () => {
  show({ share: 0, knows: false });
  await screen.findByText("the model");
  expect(screen.queryByText(/HS does not know yet/)).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "By source" }));
  expect(screen.getByText(/HS does not know yet which part comes from where/)).toBeInTheDocument();
});

it("does not call a design unknown that was read and uses nothing old in what is drawn", async () => {
  show({ share: 0, knows: true });
  await screen.findByText("the model");
  await userEvent.click(screen.getByRole("button", { name: "By source" }));
  expect(screen.getByText(/Nothing in it is known to come out of an old device/)).toBeInTheDocument();
});

it("stays with what the person chose", async () => {
  const { rerender } = show({ share: 0.98, knows: true });
  await screen.findByText("the model");
  await userEvent.click(screen.getByRole("button", { name: "As it looks" }));
  rerender(<Middle build={{ id: "1", title: "A light" }} made={made} pictures={[]} paint={paint} source={{ share: 1, knows: true }} />);
  expect(on("As it looks")).toBe("true");
});

const withModel = (name) => ({ ...made, files: [...made.files, { path: `design/cad/${name}`, shows: true }] });
const middle = (m) => render(<Middle build={{ id: "1", title: "A light" }} made={m} pictures={[]} paint={paint} source={{ share: 0, knows: true }} />);

it("offers Running only where HS holds a run of it, or the scene acts by itself", async () => {
  const { unmount } = middle(withModel("box_running.glb"));
  await screen.findByText("the model");
  expect(screen.queryByRole("button", { name: "Running" })).toBeNull();
  unmount();
  middle(withModel("deck_live.glb"));
  await userEvent.click(await screen.findByRole("button", { name: "Running" }));
  await screen.findByText("it runs");
  expect(seen.ran.url).toContain("deck_live.glb");
  expect(seen.ran.play).toBeNull();
});

it("runs what HS simulated on the model made for it, lists that model nowhere, and comes back", async () => {
  seen.play = { ran: true, runs: [{}] };
  middle(withModel("box_running.glb"));
  await userEvent.click(await screen.findByRole("button", { name: "Running" }));
  await userEvent.click(await screen.findByText("it runs"));
  expect(seen.ran.url).toContain("box_running.glb");
  expect(seen.ran.play).toBe(seen.play);
  await waitFor(() => expect(screen.queryByText("it runs")).toBeNull());
  expect(screen.queryByRole("combobox", { name: "Show another part of it" })).toBeNull();
});

const point = (card) => fireEvent(card, Object.assign(new MouseEvent("pointerover", { bubbles: true }), { pointerType: "mouse" })); // jsdom knows no pointer events of its own
it("moves on its card only while one points at it, and never for who wants less motion", () => {
  const { container, unmount } = render(<Card picture="/still.png" moving="/moving.webp" title="Box" onOpen={() => {}} />);
  const card = screen.getByRole("button");
  const moves = () => container.querySelector('img[src="/moving.webp"]');
  expect(moves()).toBeNull();
  point(card);
  expect(moves()).not.toBeNull();
  fireEvent.pointerLeave(card);
  expect(moves()).toBeNull();
  unmount();
  const real = window.matchMedia;
  window.matchMedia = (q) => ({ matches: q.includes("reduce") });
  const less = render(<Card picture="/still.png" moving="/moving.webp" title="Box" onOpen={() => {}} />);
  point(screen.getByRole("button"));
  expect(less.container.querySelector('img[src="/moving.webp"]')).toBeNull();
  window.matchMedia = real;
});
