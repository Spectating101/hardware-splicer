import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ begin: vi.fn(async () => ({ id: "r-1", failed: [] })), openFile: vi.fn(async () => ({ id: "r-2", board: true })) }));
vi.mock("./repairApi.js", async (real) => ({ ...(await real()), ...api }));
const { useDropped } = await import("./Dropped.jsx");

function Page({ live = true, onOpened, off }) { const d = useDropped(live, onOpened, off); return <div><p>page</p>{d.veil}</div>; }
const file = (name, type = "") => new File(["x"], name, { type });
const drop = (files) => fireEvent.drop(window, { dataTransfer: { types: ["Files"], files } });

describe("a file that is let go anywhere on HS", () => {
  beforeEach(() => { api.begin.mockClear(); api.openFile.mockClear(); });
  it("opens at once under its own name, and nobody is given it", async () => {
    const onOpened = vi.fn(); render(<Page onOpened={onOpened} />);
    fireEvent.dragEnter(window, { dataTransfer: { types: ["Files"] } }); expect(screen.getByText("Let go to open it")).toBeInTheDocument();
    await act(async () => { drop([file("motor_driver-v2.kicad_pcb")]); });
    await waitFor(() => expect(onOpened).toHaveBeenCalledWith("r-2", [], { id: "r-2", board: true }));
    expect(api.openFile.mock.calls[0][0].name).toBe("motor_driver-v2.kicad_pcb"); expect(api.openFile.mock.calls[0][1]).toBe("motor driver v2"); expect(screen.queryByRole("status")).toBeNull();
    await act(async () => { drop([file("a.jpg", "image/jpeg"), file("b.jpg", "image/jpeg")]); });
    await waitFor(() => expect(onOpened).toHaveBeenCalledWith("r-1", []));
    expect(api.begin.mock.calls[0][0]).toMatchObject({ want: "understand", files: [{ name: "a.jpg" }, { name: "b.jpg" }] }); expect("agent" in api.begin.mock.calls[0][0]).toBe(false); // nobody was asked who may see it, so nothing is said about it
  });

  it("is kept until HS answers, and says so; where HS does not run that is said", async () => {
    const onOpened = vi.fn(); const { rerender } = render(<Page live={false} onOpened={onOpened} />);
    await act(async () => { drop([file("hub.kicad_pcb")]); });
    expect(screen.getByRole("status")).toHaveTextContent("HS is starting, then it opens"); expect(api.openFile).not.toHaveBeenCalled();
    await act(async () => { rerender(<Page live onOpened={onOpened} />); });
    await waitFor(() => expect(onOpened).toHaveBeenCalledTimes(1)); expect(api.openFile).toHaveBeenCalledTimes(1);
    await act(async () => { rerender(<Page live={false} off="HS is not running." onOpened={onOpened} />); });
    await act(async () => { drop([file("hub.kicad_pcb")]); });
    expect(screen.getByRole("alert")).toHaveTextContent("HS is not running."); expect(api.openFile).toHaveBeenCalledTimes(1);
  });

  it("says what it opens when it is given something else, and leaves other drags alone", async () => {
    render(<Page onOpened={vi.fn()} />);
    await act(async () => { drop([file("song.mp3", "audio/mpeg")]); });
    expect(screen.getByRole("alert")).toHaveTextContent("HS opens KiCad boards and circuits, and photographs."); expect(api.openFile).not.toHaveBeenCalled();
    fireEvent.dragEnter(window, { dataTransfer: { types: ["text/plain"] } }); expect(screen.queryByText("Let go to open it")).toBeNull();
  });
});
