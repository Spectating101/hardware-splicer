import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./ModelViewer3D.jsx", () => ({ default: ({ url, tools }) => <div data-testid="model" data-url={url} data-tools={tools ? "yes" : "no"} /> }));
const api = vi.hoisted(() => ({ makeShape: vi.fn(), sizeShape: vi.fn() }));
vi.mock("./repairApi.js", async (real) => ({ ...(await real()), ...api }));
const { RepairShape } = await import("./RepairShape.jsx");

const repair = { id: "r-1", known: { name: "Game pad" }, pictures: [{ n: 1 }, { n: 2 }], shape: null, going: false };
const shaper = { ready: true, goes_to: "a Google computer on your own Colab account" };
const act = (call) => call();

describe("a shape out of a photograph", () => {
  it("says where the photograph goes before it goes, and sends the one that was picked", () => {
    render(<RepairShape repair={repair} shaper={shaper} act={act} />);
    fireEvent.click(screen.getByRole("button", { name: "Photograph 2" }));
    expect(screen.getByText(/Photograph 2 goes to a Google computer on your own Colab account/)).toBeInTheDocument();
    expect(api.makeShape).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Make the shape" }));
    expect(api.makeShape).toHaveBeenCalledWith("r-1", 2);
  });

  it("gives no sizes until somebody has measured one, and names the guess as a guess", async () => {
    const shape = { picture: 1, at: 5.2, seen: 0.36, sides: [1, 0.7, 0.4], longest_mm: null };
    const { rerender } = render(<RepairShape repair={{ ...repair, shape }} shaper={shaper} act={act} />);
    expect(await screen.findByTestId("model")).toBeInTheDocument();
    expect(screen.getByText(/36 % of the surface. Grey: a guess/)).toBeInTheDocument(); expect(screen.queryByText(/About/)).toBeNull();
    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "152" } }); fireEvent.click(screen.getByRole("button", { name: "Set" }));
    expect(api.sizeShape).toHaveBeenCalledWith("r-1", 152);
    rerender(<RepairShape repair={{ ...repair, shape: { ...shape, longest_mm: 152 } }} shaper={shaper} act={act} />);
    expect(screen.getByText("About 150 × 105 × 61 mm")).toBeInTheDocument();
  });
});
