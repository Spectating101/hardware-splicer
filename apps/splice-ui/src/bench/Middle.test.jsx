import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { Middle } from "./Middle.jsx";

const seen = vi.hoisted(() => ({ paint: null, drawn: null }));
vi.mock("./ModelViewer3D.jsx", () => ({ default: ({ paint, drawn }) => { seen.paint = paint; seen.drawn = drawn; return <p>the model</p>; } }));
beforeEach(() => { seen.paint = null; });

const paint = { colourOf: () => "#4a8f89", chosen: new Set() };
const made = { files: [{ path: "design/cad/assembly.step", shows: true }], best_model: "design/cad/assembly.step" };
const show = (source) => render(<Middle build={{ id: "1", title: "A light" }} made={made} pictures={[]} paint={paint} source={source} />);
const on = (name) => screen.getByRole("button", { name }).getAttribute("aria-pressed");

it("shows a thing as an outlined drawing in its own colours, unless most of what is seen comes out of old devices", async () => {
  const { unmount } = show({ share: 0.43, knows: true });
  await screen.findByText("the model");
  expect(on("Outlined")).toBe("true");
  expect(seen.paint.colourOf).toBeNull();
  expect(seen.drawn).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "As it looks" }));
  expect(seen.drawn).toBe(false);
  expect(seen.paint.colourOf).toBeNull();
  unmount();
  show({ share: 0.98, knows: true });
  await screen.findByText("the model");
  expect(on("By source")).toBe("true");
  expect(seen.paint.colourOf).toBe(paint.colourOf);
  expect(seen.drawn).toBe(true);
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
  expect(screen.getByText(/Nothing in it is known to come out of what you have/)).toBeInTheDocument();
});

it("stays with what the person chose", async () => {
  const { rerender } = show({ share: 0.98, knows: true });
  await screen.findByText("the model");
  await userEvent.click(screen.getByRole("button", { name: "As it looks" }));
  rerender(<Middle build={{ id: "1", title: "A light" }} made={made} pictures={[]} paint={paint} source={{ share: 1, knows: true }} />);
  expect(on("As it looks")).toBe("true");
});

it("opens the joins at what comes from where, and leaves the person's own choice alone", async () => {
  const at = (joins) => <Middle build={{ id: "1", title: "A light" }} made={made} pictures={[]} paint={paint} source={{ share: 0.2, knows: true }} joins={joins} />;
  const { rerender } = render(at(false));
  await screen.findByText("the model");
  expect(on("Outlined")).toBe("true");
  rerender(at(true));
  expect(on("By source")).toBe("true");
  await userEvent.click(screen.getByRole("button", { name: "As it looks" }));
  expect(on("As it looks")).toBe("true");
  rerender(at(false));
  expect(on("As it looks")).toBe("true");
});
