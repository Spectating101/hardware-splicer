"""What a motor taken out of an old device really does on the supply it is joined to: whether it moves, which way, where it stops, and the current in it.

Worked out from the figures of the device's map, each with its source, and from nothing else. A brushed motor on a bare supply runs one way, meets the end of its
travel and stands there with volts divided by its coil in it. To and fro takes a driver board, knowing where it is takes its position sensor. A stepper or a
brushless motor on a bare supply does not run at all. Where the map does not say which kind of motor it is, HS does not say what it does.

``runs(devices, needs, joins, sources)`` gives a row for every moving part in use. A 3D view plays its ``tracks`` and adds nothing. A speed that nobody measured is
drawn at ``DRAWN_MM_S`` and stands under ``assumed``. Nothing here was measured on the person's own parts, and nothing here says that a join is safe: that stays
with the join's own verdict, and a refused one never moves.
"""
from __future__ import annotations

from typing import Any

SCHEMA = "hs.bench_run.v1"
KEPT = frozenset({"used", "stays"})
DRAWN_MM_S, DRAWN_AT_V = 250.0, 12.0  # nobody measured the carriage's speed on a bench supply; with other volts it goes faster or slower in proportion
DRAWN_TURNS_S = 1.0  # what turns is drawn slowly enough to be seen turning
RISE_S = 0.12       # from standstill to that speed, and the current from its first jump to its running value: drawn, not known
REST_S = 1.4        # how long the end is held in view
START_S, JUMP_S, TURN_S = 0.02, 0.05, 0.15  # the first current, its rise when an end is met, and the wait at an end before it turns: drawn, not known
RUNNING = 0.25      # share of the standstill current while it runs free; not measured either


def _pair(value: Any) -> list[float] | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return [float(value)] * 2
    return [float(min(value)), float(max(value))] if isinstance(value, list) and value and all(isinstance(x, (int, float)) for x in value) else None


def _said(pair: list[float], unit: str) -> str:
    a, b = (f"{x:.2f}".rstrip("0").rstrip(".") for x in pair)
    return f"{a} {unit}" if a == b else f"{a} to {b} {unit}"


def standstill(volts: list[float], figures: dict[str, Any]) -> list[float] | None:
    """The current while the motor is held or has not begun to turn: volts over the coil's ohms, or the maker's stall current at its own volts, scaled."""
    if ohm := _pair(figures.get("coil_ohm")):
        return [volts[0] / ohm[1], volts[1] / ohm[0]]
    stall, at = _pair(figures.get("a_stall")), _pair(figures.get("v_by_model") or figures.get("v"))
    if stall and at:
        ohms = sorted((at[0] / stall[0], at[1] / stall[1]))
        return [volts[0] / ohms[1], volts[1] / ohms[0]]
    return None


def law_of(figures: dict[str, Any], travel: float) -> dict[str, Any] | None:
    """By what the axis moves at any volts: its coil, the volts it begins to move at, those the map allows, and the one speed that is drawn."""
    ohm, volts = _pair(figures.get("coil_ohm")), _pair(figures.get("v"))
    if not ohm or not volts:
        return None
    start = _pair(figures.get("start_v"))
    return {"ohm": ohm, "start_v": start[1] if start else 0.0, "most_v": volts[1], "mm_s": DRAWN_MM_S, "at_v": DRAWN_AT_V, "share_free": RUNNING, "rise_s": RISE_S, "start_s": START_S, "jump_s": JUMP_S, "turn_s": TURN_S, "travel_mm": travel}


def at(law: dict[str, Any], volts: float, held: bool = False) -> dict[str, Any]:
    """What the axis does at these volts. Below zero: the two wires swapped. ``held``: by a hand, or by the end of its way."""
    size = abs(volts)
    if size > law["most_v"] * 1.0001:
        return {"state": "refused", "mm_s": 0.0, "amps": [0.0, 0.0], "says": f"{size:g} V is more than the {law['most_v']:g} V the map allows."}
    amps = [size / law["ohm"][1], size / law["ohm"][0]]
    if size <= law["start_v"] or not size:
        return {"state": "still", "mm_s": 0.0, "amps": amps, "says": f"Below about {law['start_v']:g} V it does not begin to move." if size else "No volts, no motion."}
    if held:
        return {"state": "held", "mm_s": 0.0, "amps": amps, "says": f"Held fast it takes {_said(amps, 'A')}."}
    speed = law["mm_s"] * (size - law["start_v"]) / (law["at_v"] - law["start_v"])
    return {"state": "runs", "mm_s": speed if volts > 0 else -speed, "amps": [a * law["share_free"] for a in amps], "says": ""}


def _way_time(travel: float, speed: float) -> float:
    """Getting up to speed covers half the way that the same time at full speed would."""
    return travel / speed + RISE_S / 2


def _sweep(travel: float, back: bool, speed: float) -> list[list[float]]:
    """Places over time: once along and staying there, or along and back."""
    run = _way_time(travel, speed)
    there = [[0.0, 0.0], [RISE_S, speed * RISE_S / 2], [run, travel]]
    if not back:
        return [[round(t, 3), round(x, 1)] for t, x in [*there, [run + REST_S, travel]]]
    again = run + TURN_S
    return [[round(t, 3), round(x, 1)] for t, x in [*there, [again, travel], *([again + t, travel - x] for t, x in there[1:]), [again + run + TURN_S, 0.0]]]


def _currents(travel: float, amps: float, back: bool, blind: bool, speed: float) -> list[list[float]]:
    """Free while it runs; at an end the whole standstill current, unless somebody knows where the end is and stops before it."""
    run, free = _way_time(travel, speed), amps * RUNNING
    start = [[0.0, 0.0], [START_S, amps], [RISE_S, free]]
    if not back:
        return [[round(t, 3), round(a, 3)] for t, a in [*start, [run, free], [run + JUMP_S, amps], [run + REST_S, amps]]]
    half = [*start, *([[run, free], [run + JUMP_S, amps], [run + TURN_S - 0.02, amps]] if blind else [[run - JUMP_S, free], [run, 0.0]])]
    again = run + TURN_S
    return [[round(t, 3), round(a, 3)] for t, a in [*half, *([again + t, a] for t, a in half), [again + run + TURN_S, 0.0]]]


def _counts(neighbours: list[dict[str, Any]], fate: dict[str, str] | None) -> tuple[dict[str, Any], dict[str, Any], list[float]] | None:
    """The position sensor that stays with the motor: the part, what it sends, and its counts to the inch. Without ``fate``: the one that could."""
    for m in neighbours:
        for o in m.get("offers") or []:
            if o["what"] == "data" and (fate is None or fate.get(m["id"]) in KEPT) and (cpi := _pair((o.get("figures") or {}).get("cpi"))):
                return m, o, cpi
    return None


STALL = "Never leave it stalled at an end: {watts} of heat in a small motor. Cut the power there."


def _watts(pair: list[float]) -> str:
    return f"{pair[0]:.0f} to {pair[1]:.0f} W"


def runs(devices: list[dict[str, Any]], needs: list[dict[str, Any]], joins: list[dict[str, Any]], sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``devices``: [{name, map: the whole map, modules: [{module, state}]}]; ``needs``, ``joins`` and ``sources`` as ``splice_joins`` has them."""
    by_need = {j.get("need"): j for j in joins if j.get("need")}
    out = []
    for d in devices:
        whole = d.get("map") or {}
        fate = {x.get("module"): x.get("state") for x in d.get("modules") or []}
        for m in whole.get("modules") or []:
            motion = next((o for o in m.get("offers") or [] if o["what"] == "motion" and o.get("moves")), None)
            if not motion or fate.get(m["id"]) != "used":
                continue
            asks = {i: n for i, n in enumerate(m["needs"])}
            power = next(((i, n) for i, n in asks.items() if n["what"] == "power"), None)
            board = next(((i, n) for i, n in asks.items() if n["what"] == "its own board"), None)
            key = lambda i: f"{d['name']}/{m['id']}/{i}"  # noqa: E731 - as splice_joins names a need
            part = m["name"].split(":")[0]
            figures = {**((board[1].get("figures") or {}) if board and motion["moves"] == "brushed" else {}), **((power[1].get("figures") or {}) if power else {})}
            row: dict[str, Any] = {"device": d["name"], "module": m["id"], "part": part, "moves": motion["moves"], "state": "still", "says": "", "figures": {}, "tracks": {}, "loops": False, "assumed": [], "care": [], "next": None,
                                   "evidence": sorted({e for n in (*(x[1] for x in (power, board) if x), motion) for e in n.get("evidence") or []})}
            out.append(row)
            join = by_need.get(key(power[0])) if power else None
            if not join:
                row["says"] = f"{part} is fed by nothing: it stands still."
                continue
            row["by"] = join.get("a")
            if join.get("state") == "refused":
                row.update(state="refused", says=f"HS does not let {join.get('a')} feed it: {join.get('says') or 'it does not fit'}.")
                continue
            driven = bool(board and by_need.get(key(board[0]), {}).get("state") not in (None, "refused", "missing"))
            driver = None if driven or not board else {"need": key(board[0]), "piece": {"name": "Motor driver board and a small controller", "kind": "driver", "says": board[1]["say"], "figures": {k: v for k, v in (board[1].get("figures") or {}).items() if k != "price_ntd"}}, "says": board[1]["say"]}
            row["next"] = driver
            if motion["moves"] != "brushed":
                row["state"] = "not_known" if motion["moves"] == "either" or driven else "still"
                row["says"] = {"either": f"{part}: some models have a brushed motor here and some a stepper. Count its wires first; until then HS cannot say what it does.",
                               "stepper": f"{part} is a stepper: on a bare supply it only holds still and gets warm. It turns when a stepper driver switches its coils.",
                               "brushless": f"{part} is a brushless motor: on a bare supply it does not turn. It needs its own control board."}[motion["moves"]] if not driven else f"{part} has a driver. HS has no figures yet to say how fast it runs."
                continue
            source = next((s for s in sources if s["name"] == join.get("a")), None)
            volts, most = (_pair((source or {}).get("figures", {}).get(k)) for k in ("v", "a"))
            most = most or _pair(((source or {}).get("figures") or {}).get("a_max"))
            held = standstill(volts, figures) if volts else None
            if not held:
                row.update(state="not_known", says=f"HS has no figures to work out what {part} does on {join.get('a')}.")
                continue
            heat = [volts[0] * held[0], volts[1] * held[1]]
            limit = _pair(figures.get("a_max"))
            row["care"] = ["Read the supply's label first: direct current, and which pole is inside the plug. Then measure both.",
                           f"Put a fuse or a current limit of about {limit[1]:.1g} A in the way." if limit else "Put a fuse or a current limit in the way.",
                           "Take the supply off before you touch or swap the wires."]
            row["care_at_v"] = volts  # the watts in ``care`` are for these volts and no others
            row["figures"] = {"v": volts, "standstill_w": [round(x, 1) for x in heat], "standstill_a": [round(x, 2) for x in held], **({"gives_a": most} if most else {})}
            if most and most[1] < held[0]:
                row["says"] = f"{part} asks {_said(held, 'A')} to begin to turn at {_said(volts, 'V')}, and {join.get('a')} gives {_said(most, 'A')} at most: it does not start."
                continue
            tight = f" That is more than {join.get('a')} surely gives ({_said(most, 'A')}): with some motors its voltage will sag or it switches off." if most and held[1] > most[0] else ""
            travel = _pair((motion.get("figures") or {}).get("travel_mm"))
            if not travel:
                rpm = _pair((motion.get("figures") or {}).get("rpm"))
                row["tracks"] = {"turns": [[0.0, 0.0], [1.0, DRAWN_TURNS_S]]}
                row["loops"] = True
                row["assumed"] = [f"its speed is drawn at {DRAWN_TURNS_S:g} turn a second; " + (f"without load it makes {_said(rpm, 'turns a minute')} at its own voltage" if rpm else "nobody measured it")]
                row.update(state="turns", says=f"{part} turns one way for as long as it is fed. Held fast it takes {_said(held, 'A')} at {_said(volts, 'V')}.{tight}", figures={**row["figures"], **({"rpm": rpm} if rpm else {})})
                continue
            way, amps = travel[0], sum(held) / 2
            near = [x for x in whole["modules"] if x["id"] in (m["joined"]["to"]) or m["id"] in x["joined"]["to"]]
            sensor = _counts(near, fate)
            eye = next(((i, n) for i, n in enumerate(sensor[0]["needs"]) if n["what"] == "power"), None) if sensor else None
            lit = not eye or by_need.get(f"{d['name']}/{sensor[0]['id']}/{eye[0]}", {}).get("state") not in (None, "refused", "missing")
            row["figures"]["travel_mm"] = travel
            row["law"] = law = law_of(figures, way)
            moves = at(law, sum(volts) / 2) if law else {"state": "runs", "mm_s": DRAWN_MM_S}
            if moves["state"] != "runs":
                row.update(state="still" if moves["state"] == "still" else "refused", says=f"{part}: {moves['says']}")
                continue
            row["tracks"] = {"position_mm": _sweep(way, driven, moves["mm_s"]), "current_a": _currents(way, amps, driven, not (sensor and lit), moves["mm_s"])}
            row["loops"] = driven
            row["assumed"] = [f"its speed, drawn at {DRAWN_MM_S:.0f} mm a second at {DRAWN_AT_V:g} V and in proportion at others: nobody measured it", "the current while it runs free, drawn at a quarter of the standstill current"]
            if not driven:
                row["care"].insert(0, STALL.format(watts=_watts(heat)))
                row.update(state="one_way", says=f"{part} runs one way, meets the end after {way:.0f} mm and is stalled there: {_said(held, 'A')}, all of it heat. Switch it off at once. With the two wires swapped it runs back. To and fro takes a driver board and a controller, or a changeover relay with a switch at each end.{tight}")
            elif sensor and not lit:
                row["care"].insert(0, STALL.format(watts=_watts(heat)))
                row.update(state="blind", next={"need": f"{d['name']}/{sensor[0]['id']}/{eye[0]}", "module": sensor[0]["id"], "piece": None, "says": eye[1]["say"]}, says=f"{part} runs to and fro, but nobody counts it yet: its position reader is not fed.{tight}")
            elif not sensor:
                could = _counts(near, None)
                asks_it = next((i for i, n in enumerate(could[0]["needs"]) if n["what"] == "power"), None) if could else None
                if could:
                    row["next"] = {"need": f"{d['name']}/{could[0]['id']}/{asks_it}" if asks_it is not None else None, "module": could[0]["id"], "piece": None, "says": could[0]["say"]}
                row["care"].insert(0, STALL.format(watts=_watts(heat)))
                row.update(state="blind", says=f"{part} runs to and fro, by time only: without its position strip nobody knows where it stands, and it is stalled for a moment at both ends.{tight}")
            else:
                strips = [{"per_inch": round(c), "counts": round(way / 25.4 * c)} for c in dict.fromkeys(sensor[2])]
                row["figures"]["strips"] = strips
                row["evidence"] = sorted({*row["evidence"], *(sensor[1].get("evidence") or [])})
                each = " or ".join(f"{x['counts']} counts with a strip of {x['per_inch']} to the inch" for x in strips)
                row.update(state="counted", says=f"{part} runs to and fro and is counted: {each}, over {way:.0f} mm. The strip only counts from where it stands: after every start the controller first goes slowly to one end and calls that zero.{tight}")
    return out


PROOF = {"maker": "the maker's own papers", "measured": "somebody measured it", "inferred": "HS worked it out", "reported": "somebody reported it", "teardown": "seen in a teardown"}


def _who(papers: dict[str, Any], row: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"who": PROOF.get(e.get("kind"), str(e.get("kind"))), "model": e.get("model"), "url": e.get("url")} for i in row.get("evidence") or [] if (e := papers.get(i))]


def meter(whole: dict[str, Any], module: str) -> list[dict[str, Any]] | None:
    """What two probes should show at every contact of a part: what it is given there and what it gives, with who says so. No figure, no reading: HS does not know.
    ``mains``: nobody puts a probe there. ``reads``: what a reading there means, where the map says it."""
    m = next((x for x in whole.get("modules") or [] if x["id"] == module), None)
    if m is None:
        return None
    if m.get("stays"):  # nobody puts a probe there
        return []
    papers, out = whole.get("evidence") or {}, []
    for side in ("needs", "offers"):
        for n in m.get(side) or []:
            if n["what"] not in ("power", "signal", "data") or not n.get("by"):
                continue
            f = n.get("figures") or {}
            # ``v`` of a signal can be what the part gives elsewhere, two thresholds, or a pack's volts: read as "put this here" it would destroy. Only a level named as one counts.
            level = _pair(f.get("control_v")) or _pair(f.get("logic_v"))
            volts = _pair(f.get("v")) if n["what"] == "power" else level
            makes = _pair(f.get("v_by_model")) if n["what"] == "power" else None
            ohm = _pair(f.get("coil_ohm"))
            shows = [x for x in (_said(volts, "V") if volts else f"{makes[0]:g} or {makes[1]:g} V, by model" if makes else "", f"{_said(ohm, 'ohm')} with everything off" if ohm else "") if x]
            limit = _pair(f.get("limit_v"))
            out.append({"by": n["by"], "is": "takes" if side == "needs" else "gives", "what": n["what"], "mains": "v_ac" in f or "v_mains" in f, "shows": shows, "never_above_v": limit[0] if limit else None, "says": n["say"],
                        "known": bool(shows), "from": _who(papers, n), "reads": [{**{k: x[k] for k in ("v", "ohm", "when", "power", "means", "is", "models") if k in x}, "from": _who(papers, x)} for x in n.get("reads") or []]})
    return out
