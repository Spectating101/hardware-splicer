"""First-order loss and junction temperature of a hard-switched power MOSFET from datasheet figures.

The question it answers: a designer swaps a converter's switch for a part with the right voltage, current and
on-resistance; is it still cool enough once the gate driver has to move that part's gate charge every cycle?

    drive current   I_g  = C_rated * V_swing / t_rated      (the driver's rated edge into its rated load), or as given
    edge time       t    = (Q_gd + Q_gs / 2) / I_g          (the charge moved while voltage and current overlap)
    transition loss P_sw = 1/2 * V_in * I * 2 t * f
    conduction loss P_c  = I^2 * R_ds(on) * duty            (room-temperature R_ds(on); duty 1 when V_out is not given)
    junction        T_j  = T_ambient + (P_sw + P_c) * R_th(j-a)

Boundary: linear edges and an average gate current; no diode recovery, no ringing, no gate resistor, no rise of
R_ds(on) with temperature, and R_th(j-a) as the datasheet's board, not this one. Treat the loss as right to within
about a factor of 1.5 either way. It is an estimate to decide whether a part needs a closer look, not a simulation.
"""
from __future__ import annotations

from typing import Any, Mapping

SCHEMA = "hardware_splicer.fet_switching_loss.v1"
MARGIN_C = 25.0
BOUNDARY = ("First-order estimate from datasheet figures (linear edges, average gate current, no diode recovery, "
            "room-temperature on-resistance, the datasheet's thermal resistance). Within about a factor of 1.5; not a simulation.")


def drive_current_a(driver: Mapping[str, Any]) -> float:
    if driver.get("drive_current_a"):
        return float(driver["drive_current_a"])
    return float(driver["rated_load_pf"]) * 1e-12 * float(driver["swing_v"]) / (float(driver["rated_time_ns"]) * 1e-9)


def estimate(fet: Mapping[str, Any], driver: Mapping[str, Any], *, vin_v: float, current_a: float, f_khz: float,
             vout_v: float | None = None, ambient_c: float = 40.0) -> dict[str, Any]:
    """``fet``: qgd_nc, rds_on_mohm, rth_ja_c_w, and optionally qgs_nc, ciss_pf, tj_max_c (150). ``driver``:
    drive_current_a, or rated_time_ns with rated_load_pf and swing_v."""
    i_g = drive_current_a(driver)
    qgs = fet.get("qgs_nc")
    q_sw = float(fet["qgd_nc"]) + (float(qgs) / 2 if qgs is not None else 0.0)
    edge_ns = q_sw / i_g
    p_sw = 0.5 * vin_v * current_a * 2 * edge_ns * 1e-9 * f_khz * 1e3
    duty = min(1.0, vout_v / vin_v) if vout_v else 1.0
    p_c = current_a ** 2 * float(fet["rds_on_mohm"]) * 1e-3 * duty
    rth = float(fet["rth_ja_c_w"])
    tj_max = float(fet.get("tj_max_c", 150.0))
    tj = ambient_c + (p_sw + p_c) * rth
    verdict = "over" if tj >= tj_max else "marginal" if tj >= tj_max - MARGIN_C else "ok"
    notes = []
    if qgs is None:
        notes.append("no gate-source charge given: the edge time counts the gate-drain charge only and is a lower bound")
    if fet.get("ciss_pf") and driver.get("rated_load_pf") and float(fet["ciss_pf"]) > 1.5 * float(driver["rated_load_pf"]):
        notes.append(f"the gate's input capacitance ({float(fet['ciss_pf']):g} pF) is {float(fet['ciss_pf']) / float(driver['rated_load_pf']):.1f} "
                     f"times the load the driver's edge time is rated into ({float(driver['rated_load_pf']):g} pF)")
    message = (f"about {p_sw + p_c:.2f} W ({p_sw:.2f} W in {edge_ns:.0f} ns edges at {f_khz:g} kHz, {p_c:.2f} W conduction) at "
               f"{vin_v:g} V and {current_a:g} A; junction about {tj:.0f} C in {ambient_c:g} C air against a {tj_max:g} C limit")
    return {"schema": SCHEMA, "verdict": verdict, "message": message, "drive_current_a": round(i_g, 3), "edge_ns": round(edge_ns, 1),
            "transition_w": round(p_sw, 3), "conduction_w": round(p_c, 3), "total_w": round(p_sw + p_c, 3),
            "junction_c": round(tj, 1), "junction_max_c": tj_max, "ambient_c": ambient_c, "duty": round(duty, 3),
            "notes": notes, "claim_boundary": BOUNDARY}


def check_design(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One estimate per entry of ``board.switching_fets`` in a design JSON: {"ref", "vin_v", "current_a", "f_khz",
    "vout_v"?, "ambient_c"?, "fet": {...}, "driver": {...}}. The datasheet figures are the designer's to state."""
    rows = []
    refs = {p.get("ref") for p in spec.get("parts", [])}
    for entry in (spec.get("board") or {}).get("switching_fets") or []:
        ref = entry.get("ref")
        if ref not in refs:
            rows.append({"ref": ref, "verdict": "error", "message": f"switching_fets names {ref!r}, which is not a part of the design"})
            continue
        try:
            row = estimate(entry["fet"], entry["driver"], vin_v=float(entry["vin_v"]), current_a=float(entry["current_a"]),
                           f_khz=float(entry["f_khz"]), vout_v=entry.get("vout_v"), ambient_c=float(entry.get("ambient_c", 40.0)))
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            rows.append({"ref": ref, "verdict": "error", "message": f"{ref}: switching_fets entry is missing or has a bad figure: {exc!r}"})
            continue
        rows.append({"ref": ref, **row, "message": f"{ref}: {row['message']}"})
    return rows
