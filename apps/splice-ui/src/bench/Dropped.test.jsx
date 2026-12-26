import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const begin = vi.hoisted(() => vi.fn(async () => ({ id: "r-1", failed: [] })));
vi.mock("./repairApi.js", async (real) => ({ ...(await real()), begin }));
const { useDropped } = await import("./Dropped.jsx");

function Page({ live = true, onOpened }) { const d = useDropped(live, onOpened); return <div><p>page</p>{d.veil}</div>; }
const file = (name, type = "") => new File(["x"], name, { type });
const drop = (files) => fireEvent.drop(window, { dataTransfer: { types: ["Files"], files } });

describe("a file that is let go anywhere on HS", () => {
  beforeEach(() => begin.mockClear());
  it("opens at once under its own name, and nobody is given it", async () => {
    const onOpened = vi.fn(); render(<Page onOpened={onOpened} />);
    fireEvent.dragEnter(window, { dataTransfer: { types: ["Files"] } }); expect(screen.getByText("Let go to open it")).toBeInTheDocument();
    await act(async () => { drop([file("motor_driver-v2.kicad_pcb")]); });
    await waitFor(() => expect(onOpened).toHaveBeenCalledWith("r-1", []));
    expect(begin.mock.calls[0][0]).toMatchObject({ want: "understand", name: "motor driver v2", agent: "" }); expect(screen.queryByRole("status")).toBeNull();
  });

  it("says what it opens when it is given something else, and leaves other drags alone", async () => {
    render(<Page onOpened={vi.fn()} />);
    await act(async () => { drop([file("song.mp3", "audio/mpeg")]); });
    expect(screen.getByRole("alert")).toHaveTextContent("HS opens KiCad boards and circuits, and photographs."); expect(begin).not.toHaveBeenCalled();
    fireEvent.dragEnter(window, { dataTransfer: { types: ["text/plain"] } }); expect(screen.queryByText("Let go to open it")).toBeNull();
  });
});
