"""Is it the size, weight and shape people would put up with? A design set beside real products and published guidance.

    python -m hardware_splicer.form_check DESIGN_DIR [--request "..."]

HS tested that a thing worked and fitted, and passed a 169 x 143 x 36 mm brick for "a foldable phone": 873 cm3 round two
phones of 180 cm3 (22 Dec 2026). ``data/form_references.json`` holds real products of 17 kinds, from phones to countertop
machines, each with the page it was read from; what the good ones share, and where they disagree; and guidance on hands,
lifting, worktops and walls.

A form is not made up from nothing. A design follows one named product, its benchmark (``machine.json`` ``form.benchmark``),
and ``design/form.md`` says which lessons of its kind it follows and which it breaks. This says, line by line, what is ``in
line``, an ``outlier`` or ``unknown`` beside all the products, and ``matched`` or ``different`` beside the benchmark. An
outlier or a difference goes back to the designer unless ``form.reasons`` says why, and the reason is shown to the person. A
benchmark HS has no page for, or whose construction cannot hold what goes inside, is refused whatever the reason: a phone
with one bending screen is no model for two whole rigid phones. A request that fits no kind gets the general guidance and is
not compared with anything.

What it cannot do: judge beauty. Numbers catch a thing that is oversized, heavy, sharp or out of reach. They say nothing
about proportion, colour, how surfaces meet, or whether anyone would want it, and a design with every line in line can
still be ugly. That needs a person looking at pictures, so there is no score here and "in line" never means "good".
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from typing import Any

from . import asked_for, bounded_process

SCHEMA = "hardware_splicer.form_check.v1"
BOUNDARY = ("Sizes and masses set beside real products and published guidance. It catches an object that is oversized, heavy, sharp or out "
            "of reach. It cannot tell whether it is beautiful or pleasant to use: a person has to look at the pictures and hold a mock-up.")
# The limits below are HS's own rules of thumb, not published figures.
OVER = 1.2         # this many times the largest product of the kind is out of line
HOLDER_VOLUME = 3.0  # outside volume over the parts inside; two phone cases in the reference file are 2.1 and 2.2
HOLDER_MASS = 1.5  # whole mass over the parts inside; the one phone case with a mass is 1.24
SAME = 0.1         # within this share of the benchmark's figure counts as matched
TOO_BIG = 2.0      # a request for something this many times the longest product of a kind is not of that kind,
TOO_SMALL = 0.7    # nor is one that must be smaller than this share of the shortest
SHARP_SHARE = 0.1  # sharp outline over all twelve edges of the outside box
IN, OUT, UNKNOWN = "in line", "outlier", "unknown"
MATCHED, DIFFERENT = "matched", "different"
HANDS = frozenset({"one hand", "two hands"})
SNUG = frozenset({"one hand", "two hands", "worn", "desk"})  # made to be small round its parts; a machine has work inside it as well
FOLDS = frozenset({"foldable_phone", "flip_phone", "clamshell_console"})
FEATURES = {"edge_radius_mm": "edge radius", "corner_radius_mm": "corner radius", "hinge": "hinge", "seam_mm": "gap between the screens", "control_layout": "control layout",
            "control_pitch_mm": "control spacing", "finish": "finish"}

# What the request asks for. A thing can be of more than one kind. The second list is only looked at when the first finds nothing: a console's request
# also says "gamepad" and "handheld".
_KINDS = (
    ("foldable_phone", r"\b(?:fold(?:able|ing|s)?|dual[- ]screen|two[- ]screen)[\s-]+(?:smart)?phones?\b|\bphones?\s+(?:that|which)\s+folds?\b"),
    ("flip_phone", r"\b(?:flip[\s-]+(?:smart)?phones?|z\s?flip)\b"),
    ("clamshell_console", r"\b(?:3ds|nintendo\s+ds|clam[- ]?shell|game\s?boy\s+advance\s+sp)\b"
                          r"|\b(?:fold(?:able|ing|[- ]?up)|(?:dual|two)[- ]screen(?:ed)?)[\s-]+(?:\w+[\s-]+){0,2}(?:hand[- ]?held|console)\b"
                          r"|\b(?:hand[- ]?held|console)\s+(?:that|which)\s+folds?\b"),
    ("slab_console", r"\b(?:hand[- ]?held|portable)\s+(?:retro\s+)?(?:games?|gaming|console|emulat\w+)|\bgame\s?boy\b(?!\s+advance\s+sp)|\bsteam\s+deck\b|\bpsp\b"),
    ("slab_phone", r"\b(?:smart)?phone\s+(?:case|cover|sleeve|shell)s?\b|\b(?:build|make)\s+(?:me\s+)?an?\s+(?:smart|mobile\s+|cell\s*)?phone\b"),
)
_LATER = (
    ("game_controller", r"\bgame\s?(?:pads?|controllers?)\b"),
    ("wearable", r"\b(?:wrist|smart\s?watch|wearable|bracelet)\b"),
    ("remote", r"\b(?:tv|television|universal|fan|projector)\s+remote\b|\bremote\s+control(?:ler)?\s+(?:for|with)\b"),
    ("keyboard", r"\bkeyboard\b|\bmacro\s?pad\b"),
    ("speaker_display", r"\b(?:bluetooth|desk|smart|wi-?fi|bookshelf|portable)\s+speaker\b|\b(?:desk|bedside|table|alarm|kitchen)\s+(?:clock|display|screen)\b|\bphoto\s+frame\b"),
    ("handheld_tool", r"\b(?:hand[- ]?held|pocketable|pocket[- ]sized?|multimeter)\b|\ba\s+pocket\s|\bin(?:to)?\s+(?:my|a|the|your)\s+(?:\w+\s+)?pocket\b"),
    ("wall_unit", r"\bwall[- ]mount(?:ed)?\b|\bon\s+the\s+wall\b|\bhand\s+dryer\b"),
    ("lab_bench", r"\b(?:lab|laborator(?:y|ies)|petri|microplates?|pipettes?|centrifuge|agar)\b"),
    ("outdoor_unit", r"\b(?:garden(?:ing)?|greenhouse|orchard|balcony|pond|guava\s+plot|bird\s?(?:feeder|house|scarer)|garden\s+hose|irrigat\w+)\b"),
    ("desk_box", r"\b(?:desk(?:top)?|bedside|night\s?stand|book\s?shelf)\b"),
)
# A countertop machine: something people eat, drink or sell over a counter, and somewhere to stand it.
_GOODS = re.compile(r"\b(?:tea|matcha|coffee|tofu|food|fruit|rice|noodles?|dough|sauce|paste|pearls?|boba|starch|nori|beans?|roast\w*|herbs?|lemongrass|lea(?:f|ves)|guava|bak(?:e|ery|ing)|"
                    r"cook\w*|spawn|incense|soap)\b", re.I)
_COUNTER = re.compile(r"\b(?:bench[- ]?top|bench|counter(?:[- ]?top)?|table[- ]?top|stall|shop|kitchen|roastery|class|teacher|hobbyist|desktop|food\s+(?:cart|truck))\b", re.I)
_BENCH = re.compile(r"\b(?:bench[- ]?top|bench|hobbyist|jig)\b", re.I)
_HAVE = re.compile(r"(?is)\b(?:i|we)\s+(?:already\s+)?(?:have|own)\s*:.*?(?:\n\s*\n|\Z)|\bdonor\s*:.*?(?:\n|\Z)")
_CONTROL = re.compile(r"(?:^|_)(?:btn|button|dpad|d_pad|stick|thumbstick|knob|dial|keycap)(?:_|\d|$)|^cap_")
_NOT_CONTROL = re.compile(r"^(?:switch|screw|board|bezel|housing|bracket|shell|base|lid)(?:_|$)")
_FINGER = re.compile(r"shoulder|trigger|bumper")  # the index finger's, on the edge: thumb reach does not apply
_SOMETIMES = re.compile(r"(?:^|[_\s-])(?:home|start|select|menu|power|reset|mode|settings?|pair|volume|mute)(?:[_\s-]|\d|$)")
_MADE = re.compile(r"(?i)\b(?:print(?:ed)?|filament|enclosure|shell|housing|case)\b")


@lru_cache(maxsize=1)
def references() -> dict[str, Any]:
    return json.loads((Path(__file__).parent / "data" / "form_references.json").read_text(encoding="utf-8"))


def _guide(name: str) -> dict[str, Any]:
    return next(g for g in references()["guidance"] if g["id"] == name)


def kinds_for(request: str, limit_mm: Any = None) -> list[str]:
    """The kinds of product the request names, none if none fits. What the client already owns is not what they want made, and a thing the
    client allows to be far bigger than any product of a kind, or needs far smaller than any machine of it, is not of that kind."""
    text = asked_for.wanted(_HAVE.sub(" ", request))
    found = [k for k, pat in _KINDS if re.search(pat, text, re.I)]
    if "clamshell_console" in found:
        found = [k for k in found if k != "slab_console"]  # "a folding handheld console" is not also a one-piece one
    if not found:
        found = [k for k, pat in _LATER if re.search(pat, text, re.I)]
        held = [k for k in found if references()["kinds"][k]["held"] in (*HANDS, "worn")]
        if held:
            found = held[:1]  # a pocket meter "for the lab bench" is still a pocket meter
        elif "lab_bench" not in found and "wall_unit" not in found:
            if _GOODS.search(text) and _COUNTER.search(text):
                found.append("countertop_appliance")
            elif _BENCH.search(text):
                found.append("workshop_bench")
    limit = _size(limit_mm)
    if limit is None:
        return found
    sides = {k: [p["dims_mm"][0] for p in references()["kinds"][k]["products"]] for k in found}
    return [k for k in found if (TOO_SMALL * min(sides[k]) if references()["kinds"][k]["held"] not in SNUG else 0) <= limit[0] <= TOO_BIG * max(sides[k])]


def spec_for(request: str, domains: list[str] | set[str], limit_mm: Any = None) -> dict[str, Any] | None:
    """What a job's suite holds the design's form to, or None when there is no enclosure or no kind of product fits."""
    kinds = kinds_for(request, limit_mm) if "mcad_enclosure" in domains else []
    return {"kinds": kinds, **({"limit_mm": _size(limit_mm)} if limit_mm else {})} if kinds else None


# ---- what the design says and what its model shows

def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 else None


def _size(v: Any) -> list[float] | None:
    v = list(v.values()) if isinstance(v, dict) else v
    got = [_num(x) for x in v] if isinstance(v, (list, tuple)) and len(v) == 3 else [None]
    return None if None in got else sorted(got, reverse=True)  # type: ignore[type-var]


def _measured_size(line: dict[str, Any]) -> list[float] | None:
    """Three sides from the figures the design asks the client to measure ("body thickness excluding camera bump")."""
    sides: dict[str, float] = {}
    for row in line.get("measure") or []:
        if not isinstance(row, dict) or str(row.get("unit") or "").lower() != "mm" or (v := _num(row.get("assumed"))) is None:
            continue
        what = re.split(r"\b(?:excluding|without|not counting|along|across|between)\b", str(row.get("what") or "").lower())[0]
        if re.search(r"bump|hole|shaft|pitch|gap|clearance|screw|lens|port|diameter|radius", what):
            continue
        side = "t" if re.search(r"thick|depth", what) else "w" if re.search(r"width|wide", what) else "h" if re.search(r"height|length|long|tall", what) else None
        if side:
            sides.setdefault(side, v)
    return sorted(sides.values(), reverse=True) if len(sides) == 3 else None


def _alike(size: list[float], part: list[float]) -> bool:
    """A solid stands for the part when each side is within 15 % or 2.5 mm: a phone drawn with its camera is thicker than its body."""
    return all(abs(a - b) <= max(2.5, 0.15 * a) for a, b in zip(size, part))


def contents(bom: list[Any], model: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[str]]:
    """(what is inside, what was left out and why). A part counts only from a line of the parts list with a size, a believable density and,
    where there is a model, a filled solid of that size in it. So a sentence claiming the box is full does not fill it."""
    solids = [dict(p) for p in (model or {}).get("parts") or [] if p["fill"] >= 0.4]
    inside, left = [], []
    for line in bom if isinstance(bom, list) else []:
        if not isinstance(line, dict):
            continue
        name = str(line.get("item") or line.get("part_number") or "part").split("(")[0].strip()
        size = _size(line.get("size_mm")) or _measured_size(line)
        owned = bool(line.get("owned"))
        if size is None:
            if owned:
                left.append(f"{name}: no size given")
            continue
        if not owned and _MADE.search(name):
            continue  # the case is not one of its own contents
        volume, mass = math.prod(size) / 1000, _num(line.get("mass_g"))
        if mass is not None and not 0.2 <= mass / volume <= 9:
            left.append(f"{name}: {mass:g} g in {volume:.0f} cm3 is not believable")
            continue
        if model is None and not owned:
            left.append(f"{name}: no model to find it in")
            continue
        for _ in range(int(_num(line.get("qty")) or 1)):
            if model is not None:
                hit = next((s for s in solids if _alike(size, s["size_mm"])), None)
                if hit is None:
                    left.append(f"{name}: no solid of {' x '.join(f'{s:g}' for s in size)} mm in the model")
                    break
                solids.remove(hit)
            inside.append({"name": name, "size_mm": size, "volume_cm3": round(volume, 1), "mass_g": mass, "owned": owned,
                           "display": line.get("provides") == "display" or bool(line.get("display")), "bends": bool(line.get("bendable"))})
    return inside, left


def measure(step: Path | str) -> dict[str, Any]:
    """The outside box, every part's box, and the length of sharp outline, from a STEP assembly. Runs in the CAD interpreter."""
    from . import buildability_gate
    from .engineering_toolbelt import PACKAGE_PARENT

    run = subprocess.run([buildability_gate._cad_python(), "-m", "hardware_splicer.form_check", "--measure", str(step)], capture_output=True, text=True,
                         timeout=180, env={**os.environ, "PYTHONPATH": str(PACKAGE_PARENT)})
    if run.returncode != 0 or "{" not in run.stdout:
        raise RuntimeError((run.stderr or run.stdout).strip()[-300:] or "the model could not be read")
    return json.loads(run.stdout[run.stdout.index("{"):])


def _surroundings(step: Path) -> set[str]:
    """The labels of what the model shows round the machine: the ledge it stands on, the curtain it pulls. Nothing in the parts list is ever that."""
    try:
        beside = json.loads(step.with_suffix(".parts.json").read_text(encoding="utf-8"))
        acts_on = set(beside.get("acts_on") or [])
        return {str(p["label"]) for p in beside["parts"] if not p.get("bom") and (p.get("context") or p.get("name") in acts_on)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def _measure_here(step: Path) -> dict[str, Any]:
    import numpy as np
    import trimesh

    from . import step_fit

    parts, points = [], []
    round_it = _surroundings(step)
    solids = [(name, solid) for name, solid in step_fit._solids(step) if solid is not None]
    own = [(name, solid) for name, solid in solids if not round_it & {re.sub(r"-\d+$", "", q) for q in name.split("/")}]
    for name, solid in own or solids:
        b = solid.BoundingBox()
        lo, hi = [b.xmin, b.ymin, b.zmin], [b.xmax, b.ymax, b.zmax]
        side = [h - low for low, h in zip(lo, hi)]
        parts.append({"name": name.split("/")[-1], "lo": [round(v, 2) for v in lo], "hi": [round(v, 2) for v in hi],
                      "size_mm": sorted((round(v, 2) for v in side), reverse=True), "fill": round(solid.Volume() / max(math.prod(side), 1e-9), 3)})
        points.append(np.array([v.toTuple() for v in solid.tessellate(step_fit.TOLERANCE_MM, step_fit.ANGULAR)[0]]))
    if not parts:
        raise ValueError("the model holds no solid body")
    lo = [min(p["lo"][i] for p in parts) for i in range(3)]
    hi = [max(p["hi"][i] for p in parts) for i in range(3)]
    # Wrapped as if in stretched film, a sharp outer edge is a crease and a rounded or 45 degree one is not.
    hull = trimesh.Trimesh(np.vstack(points)).convex_hull
    ends = hull.vertices[hull.face_adjacency_edges]
    sharp = float(np.linalg.norm(ends[:, 0] - ends[:, 1], axis=1)[hull.face_adjacency_angles > math.radians(50)].sum())
    return {"step": step.name, "lo": lo, "hi": hi, "size_mm": sorted((round(h - low, 1) for low, h in zip(lo, hi)), reverse=True), "parts": parts,
            "sharp_mm": round(sharp, 1), "outline_mm": round(4 * sum(h - low for low, h in zip(lo, hi)), 1)}


def _model_controls(model: dict[str, Any]) -> list[dict[str, Any]]:
    """The controls in the model, placed on the face people look at: x along the long side, y across, from one corner."""
    span = [h - low for low, h in zip(model["lo"], model["hi"])]
    along, across, _ = sorted(range(3), key=lambda i: -span[i])
    out = []
    for p in model["parts"]:
        name = p["name"].lower()
        if not _CONTROL.search(name) or _NOT_CONTROL.search(name):
            continue
        mid = [(a + b) / 2 for a, b in zip(p["lo"], p["hi"])]
        out.append({"name": re.sub(r"^cap_", "", p["name"]), "x": mid[along] - model["lo"][along], "y": mid[across] - model["lo"][across],
                    "size": min(p["hi"][along] - p["lo"][along], p["hi"][across] - p["lo"][across])})
    return out


# ---- the comparison

def _times(v: float) -> str:
    return f"{v:.1f} times"


def _more(v: float, adj: str, name: str, figure: str) -> str:
    """"1.4 times as thick as X (15.5 mm)", or "a little over X (161 mm)" where 1.0 times would read as nonsense."""
    return f"a little over the {name} ({figure})" if v < 1.05 else f"{_times(v)} as {adj} as the {name} ({figure})"


def _nearest(kind: str, size: list[float]) -> dict[str, Any]:
    return min(references()["kinds"][kind]["products"], key=lambda p: sum(math.log(a / b) ** 2 for a, b in zip(size, p["dims_mm"])))


def compare(kind: str | None, size_mm: Any, *, mass_g: float | None = None, inside: list[dict[str, Any]] | None = None, left_out: list[str] | None = None,
            controls: list[dict[str, Any]] | None = None, model: dict[str, Any] | None = None, held: str | None = None, stands: dict[str, float] | None = None) -> dict[str, Any]:
    """One object against products of its kind. ``size_mm`` is the outside box, folded shut if it folds; ``stands`` is the same box as w, d and h
    where it stands or hangs."""
    size = _size(size_mm)
    if size is None:
        raise ValueError("size_mm: three positive numbers, the outside box in mm (folded shut if it folds)")
    known = references()["kinds"].get(kind or "")
    if kind and known is None:
        raise ValueError(f"kind: one of {', '.join(references()['kinds'])}")
    held = held or (known["held"] if known else "one hand")
    inside, controls = inside or [], controls or []
    lines: list[dict[str, Any]] = []

    def say(name: str, verdict: str, text: str) -> None:
        lines.append({"id": name, "verdict": verdict, "says": text})

    products = known["products"] if known else []
    what = known["what"].split(",")[0] if known else ""
    if not products:
        say("size", UNKNOWN, "HS has no products of this kind to compare its size and mass with")
    hand = held in SNUG
    for i, (name, adj, most) in enumerate((("length", "long" if hand else "big on its longest side", "longest"), ("width", "wide" if hand else "big on its middle side", "widest"),
                                           ("thickness", "thick" if hand else "big on its shortest side", "thickest"))):
        if not products:
            break
        top, low = max(products, key=lambda p: p["dims_mm"][i]), min(p["dims_mm"][i] for p in products)
        over = size[i] / top["dims_mm"][i]
        text = f"{size[i]:g} mm {adj}; the {len(products)} {what} here are {low:g} to {top['dims_mm'][i]:g} mm"
        if over > 1:
            text = f"{size[i]:g} mm {adj}, {_more(over, adj.split()[0], top['name'], format(top['dims_mm'][i], 'g') + ' mm')}, the {most if hand else 'biggest'} of the {len(products)} {what} here"
        if over > OVER and i == 2 and hand:
            flat = [c for c in inside if c["size_mm"][0] * c["size_mm"][1] > 0.4 * size[0] * size[1]]
            if flat:
                text += f"; the {len(flat)} largest part{'s' if len(flat) > 1 else ''} inside, one on another, would be {sum(c['size_mm'][2] for c in flat):g} mm of it"
        say(name, OUT if over > OVER else IN, text)

    volume = math.prod(size) / 1000
    filled = sum(c["volume_cm3"] for c in inside)
    left = f" (not counted: {'; '.join(left_out[:4])})" if left_out else ""
    if held not in SNUG:
        pass  # a machine's outside holds the work it does, not only its parts
    elif filled:
        ratio, big = volume / filled, [c["name"] for c in sorted(inside, key=lambda c: -c["volume_cm3"])[:2]]
        say("volume", OUT if ratio > HOLDER_VOLUME or ratio < 1 else IN,
            f"takes {volume:.0f} cm3 to hold {filled:.0f} cm3 of parts ({', '.join(big)}{' and others' if len(inside) > 2 else ''}), {_times(ratio)} their volume; " +
            ("the parts cannot be bigger than what holds them" if ratio < 1 else
             f"two rugged phone cases are {' and '.join(format(h['volume_over_contents'], '.1f') for h in references()['holders'])} times, and HS asks why above {HOLDER_VOLUME:g}") + left)
    else:
        say("volume", OUT if left_out else UNKNOWN, f"{volume:.0f} cm3 outside, but nothing says what is inside: give size_mm on the lines of the parts list that go in it{left}")

    mass = _num(mass_g)
    if mass is None:
        say("mass", UNKNOWN, "no mass given")
    else:
        weighed = [p for p in products if p["mass_g"]]
        own = sum(c["mass_g"] or 0 for c in inside)
        top = max(weighed, key=lambda p: p["mass_g"]) if weighed else None
        limit = max(OVER * top["mass_g"] if top and len(weighed) > 2 else 0, HOLDER_MASS * own if hand else 0)  # one or two masses set no limit
        text = f"{mass:g} g"
        if top:
            text += (f", {_more(mass / top['mass_g'], 'heavy', top['name'], format(top['mass_g'], 'g') + ' g')}, the heaviest here" if mass > top["mass_g"] else
                     f"; the products here are {min(p['mass_g'] for p in weighed):g} to {top['mass_g']:g} g")
        if own and top and hand and mass > top["mass_g"]:
            text += f"; the parts inside are {own:g} g of it, which no case can take away"
        guide = _guide("held_mass")
        if held in HANDS and mass > guide["good"]:
            text += f"; people held a {guide['good']} g tablet in one hand more than twice as long as a 694 g one"
        too_much = held in HANDS and mass > guide["too_much"]
        say("mass", OUT if too_much or limit and mass > limit else IN if limit else UNKNOWN, text)

    if held == "one hand":
        g = _guide("one_hand_width")
        widest = max([g["max"], *(p["dims_mm"][1] for p in products)])
        say("grip", OUT if size[1] > widest else IN, f"{size[1]:g} mm across the hand; {g['best'][0]} to {g['best'][1]} mm was the most comfortable phone in a study of 72 people, "
            f"and {widest:.0f} mm is the widest HS has a tool guide or a product for")
    elif held == "two hands":
        g = _guide("grip_round")
        # A controller's box is thicker than the part a hand closes on, so real products of the kind set the limit, with the same allowance.
        thickest = max([g["best"][1], *(OVER * p["dims_mm"][2] for p in products)])
        say("grip", OUT if size[2] > thickest else IN, f"each hand closes round {size[2]:g} mm; a tool handle is best between {g['best'][0]:.0f} and {g['best'][1]:.0f} mm, and thinner is usual for a console")

    if held in HANDS:
        g, edge = _guide("thumb_reach"), size[0] if held == "two hands" else size[1]
        key = "x" if held == "two hands" else "y"
        face = [c for c in controls if _num(c.get("size")) and isinstance(c.get("x"), (int, float)) and isinstance(c.get("y"), (int, float)) and not _FINGER.search(str(c["name"]).lower())]
        reach = [(min(c[key], edge - c[key]), str(c["name"]), c.get("use") == "occasional" or bool(_SOMETIMES.search(str(c["name"]).lower()))) for c in face]
        if not reach:
            say("reach", UNKNOWN, "no thumb controls found in the model or stated")
        else:
            far = [(d, n) for d, n, now_and_then in reach if d > g["max"] and not now_and_then]
            rare = [(d, n) for d, n, now_and_then in reach if d > g["max"] and now_and_then]
            d, n, _ = max(reach)
            text = ("out of the thumb's reach: " + ", ".join(f"{n} ({d:.0f} mm in)" for d, n in far) if far else f"the farthest control, {n}, is {d:.0f} mm in from the hand") + \
                f"; an adult thumb reaches about {g['easy']:.0f} mm in from the edge it is held by, {g['max']} at most"
            text += f"; pressed now and then, so the hand may move: {', '.join(f'{n} ({d:.0f} mm)' for d, n in rare)}" if rare else ""
            say("reach", OUT if far else IN, text)
        if len(face) > 1:
            gap, a, b = min((math.dist((p["x"], p["y"]), (q["x"], q["y"])), p["name"], q["name"]) for p, q in combinations(face, 2))
            say("control_spacing", OUT if gap < _guide("control_pitch")["min"] else IN, f"the closest two controls, {a} and {b}, are {gap:.1f} mm apart middle to middle; under 9.2 mm a thumb hits the wrong one")
        if face:
            small = min(face, key=lambda c: c["size"])
            say("control_size", IN if small["size"] >= _guide("control_size")["min"] else UNKNOWN, f"the smallest control, {small['name']}, is {small['size']:.1f} mm across" + (
                "" if small["size"] >= _guide("control_size")["min"] else "; under the 10 mm a military standard asks for a fingertip, and HS has no published size for a game console's buttons"))

    if held not in SNUG:
        g = _guide("lift")
        say("lift", UNKNOWN if mass is None else OUT if mass > 1000 * g["max"] else IN, "no mass given" if mass is None else
            f"{mass / 1000:.1f} kg to lift; British safety guidance looks closer above {g['easy']} kg for a woman and {g['max']} kg for a man, held close at the waist")
    if held == "counter" and stands:
        for name, side, word in (("under_cupboard", "h", "tall"), ("worktop_depth", "d", "deep")):
            g = _guide(name)
            say(name, OUT if stands[side] > g["max"] else IN, f"{stands[side]:g} mm {word}; {'a wall cupboard usually hangs' if side == 'h' else 'a worktop is usually'} {g['max']} mm "
                + ("above the worktop" if side == "h" else "deep"))
    if held == "wall" and stands:
        g, deepest = _guide("wall_depth"), max(products, key=lambda p: p["stands_mm"]["d"])
        say("wall_depth", OUT if stands["d"] > max(g["max"], deepest["stands_mm"]["d"]) else IN, f"stands {stands['d']:g} mm out from the wall; an accessibility rule allows {g['max']} mm in a walkway, "
            f"and the deepest here, the {deepest['name']}, is {deepest['stands_mm']['d']:g} mm")

    if model is None:
        say("edges", UNKNOWN, "no model to look at")
    else:
        share = model["sharp_mm"] / model["outline_mm"]
        say("edges", OUT if share > SHARP_SHARE else IN, (f"{model['sharp_mm']:.0f} mm of sharp outer edge, where a hand or a pocket meets it; round it by at least 0.75 mm, and 2.5 mm is what people "
            "found comfortable on a phone" if share > SHARP_SHARE else "the outer edges are eased") + "; how far an edge is rounded is not measured")

    bare, screens = None, [c for c in inside if c["display"]]
    shares = [p["screen_share_pct"] for p in products if "screen_share_pct" in p]
    if screens and hand:
        faces = 2 if kind in FOLDS else 1
        used = 100 * sum(c["size_mm"][0] * c["size_mm"][1] for c in screens) / (faces * size[0] * size[1])
        bare = round(100 - used)
        if used > 100:
            say("face", OUT, "the screens are bigger than the faces they are on")
        else:
            say("face", UNKNOWN if not shares else OUT if used < min(shares) / OVER else IN,
                f"{100 - used:.0f} % of the {'inner faces' if faces == 2 else 'front'} is not screen" + (f"; on the products here it is {100 - max(shares)} to {100 - min(shares)} %" if shares else
                "; HS has no figure for products of this kind"))
    elif shares:
        say("face", UNKNOWN, "no part of the parts list is marked as a display, so the empty area of the front is not known")

    near = _nearest(kind, size) if products else None  # type: ignore[arg-type]
    return {"schema": SCHEMA, "kind": kind, "held": held, "size_mm": size, "volume_cm3": round(volume, 1), "contents_cm3": round(filled, 1), "mass_g": mass, "bare_pct": bare, "lines": lines,
            "nearest": {k: near[k] for k in ("name", "dims_mm", "mass_g", "source")} if near else None, "claim_boundary": BOUNDARY}


def cannot_hold(product: dict[str, Any], inside: list[dict[str, Any]]) -> str | None:
    """Why a design holding these parts cannot be built the way this product is, or None."""
    build = references()["constructions"][product["construction"]]
    if build["bendable"] and not any(c.get("bends") for c in inside):
        return f"it is {build['what']}, and nothing that goes inside this design bends"
    screens = [c for c in inside if c["display"]]
    if len(screens) > build["screens"]:
        return f"it is {build['what']}, which has room for {build['screens']} rigid screen{'s' if build['screens'] > 1 else ''}, and {len(screens)} go in this design"
    for c in inside:
        if any(a > OVER * b for a, b in zip(c["size_mm"][:2], product["dims_mm"])):
            return f"{c['name']} is {c['size_mm'][0]:g} x {c['size_mm'][1]:g} mm, too big for something built to {product['dims_mm'][0]:g} x {product['dims_mm'][1]:g} mm"
    return None


def suggest(kinds: list[str], inside: list[dict[str, Any]] | None = None, limit_mm: Any = None) -> dict[str, Any] | None:
    """The product to start from unless the designer argues for another: one that can hold the parts, the nearest to the size the client allows for a
    machine, the first in the file for a thing made to be small."""
    fits = [(k, p) for k in kinds for p in references()["kinds"][k]["products"] if cannot_hold(p, inside or []) is None]
    limit = _size(limit_mm)
    if fits and limit and references()["kinds"][fits[0][0]]["held"] not in SNUG:
        return min((p for _, p in fits), key=lambda p: sum(math.log(a / b) ** 2 for a, b in zip(limit, p["dims_mm"])))
    return fits[0][1] if fits else None


def find(name: Any) -> tuple[str | None, dict[str, Any] | None]:
    want = " ".join(str(name or "").lower().split())
    return next(((k, p) for k, v in references()["kinds"].items() for p in v["products"] if p["name"].lower() == want), (None, None))


def follow(name: Any, kinds: list[str], rep: dict[str, Any], inside: list[dict[str, Any]], stated: dict[str, Any] | None = None,
           limit_mm: Any = None) -> tuple[str | None, list[dict[str, Any]]]:
    """(why this product may not be the benchmark, or None; the design beside it, figure by figure). HS measures sizes, mass and bare face itself; the
    rest is the designer's word, and is reported as that."""
    kind, product = find(name)
    better = suggest(kinds, inside, limit_mm)
    instead = f"; the {better['name']} fits: {references()['constructions'][better['construction']]['what']}" if better else ""
    if product is None:
        return f"{name!r} is not in HS's references, so there is nothing to compare with{instead}", []
    if kinds and kind not in kinds:
        return f"the {product['name']} is one of the {references()['kinds'][kind]['what']}, not the kind the request asks for{instead}", []
    if why := cannot_hold(product, inside):
        return f"the {product['name']} is the wrong product to follow: {why}{instead}", []
    lines, stated = [], stated or {}

    def add(key: str, verdict: str, text: str, missing: bool = False) -> None:
        lines.append({"id": f"benchmark.{key}", "reason_id": key, "verdict": verdict, "says": text, **({"missing": True} if missing else {})})

    def figure(key: str, what: str, ours: float | None, theirs: float | None, unit: str, ask: bool = False) -> None:
        if theirs is None:
            add(key, UNKNOWN, f"{what}: not on the pages HS read for the {product['name']}, so not compared")
        elif ours is None:
            add(key, UNKNOWN, f"{what}: the {product['name']} has {theirs:g} {unit}, this design gives none", ask)
        else:
            add(key, MATCHED if abs(ours / theirs - 1) <= SAME else DIFFERENT, f"{what} {ours:g} {unit}, the {product['name']} has {theirs:g} {unit}")

    for i, key in enumerate(("length", "width", "thickness")):
        figure(key, key if rep["held"] in SNUG else ("longest side", "middle side", "shortest side")[i], rep["size_mm"][i], product["dims_mm"][i], "mm")
    figure("mass", "mass", rep["mass_g"], product["mass_g"], "g")
    if "screen_share_pct" in product:
        figure("face", "bare part of the face", rep["bare_pct"], 100 - product["screen_share_pct"], "%")
    for key, ref in product["features"].items():
        what, mine = FEATURES[key], stated.get(key) if isinstance(stated.get(key), dict) else {}
        ours = mine.get("ours")
        if ref is None:
            add(key, UNKNOWN, f"{what}: not on the pages HS read for the {product['name']}, so not compared" + (f"; this design has {ours}" if ours not in (None, "") else ""))
        elif key.endswith("_mm"):
            figure(key, what, _num(ours), float(ref["value"]), "mm", ask=True)
        elif ours in (None, "") or not isinstance(mine.get("same"), bool):
            add(key, UNKNOWN, f"{what}: the {product['name']} has {ref['value']}; this design does not say what it has", True)
        else:
            add(key, MATCHED if mine["same"] else DIFFERENT, f"{what}: {ours}; the {product['name']} has {ref['value']} (the designer's word, HS cannot measure this)")
    return None, lines


def _reason(text: Any) -> str | None:
    text = " ".join(str(text or "").split())
    return text if len(text.split()) >= 8 else None


def form_note(design_dir: Path, benchmark: str = "", kind: str | None = None) -> list[str]:
    """What is missing from design/form.md, the page a designer writes before any CAD."""
    path = design_dir / "form.md"
    if not path.is_file():
        return ["form: design/form.md is missing: the one product it follows and why, the lessons it follows and breaks, two or three different forms with rough sizes and what each gives up, "
                "and which was chosen and why"]
    text = path.read_text(encoding="utf-8", errors="replace")
    sizes = {tuple(re.findall(r"\d+(?:\.\d+)?", m)) for m in re.findall(r"\d+(?:\.\d+)?(?:\s*mm)?\s*[x×*]\s*\d+(?:\.\d+)?(?:\s*mm)?\s*[x×*]\s*\d+(?:\.\d+)?", text)}
    out = []
    if len(sizes) < 2:
        out.append("form: design/form.md gives fewer than two forms with a rough size (W x D x H mm)")
    if not re.search(r"\b(?:chose|chosen|choice)\b", text, re.I):
        out.append("form: design/form.md does not say which form was chosen and why")
    if benchmark and benchmark.lower() not in " ".join(text.lower().split()):
        out.append(f"form: design/form.md does not name the product the design follows ({benchmark})")
    for lesson in references()["kinds"][kind]["lessons"] if kind else []:
        said = next((ln for ln in text.splitlines() if re.search(re.escape(lesson["id"]) + r"(?!\d)", ln)), "")
        said_so = re.search(r"\bfollow", said, re.I) and not re.search(r"\b(?:not|never|cannot|can't|doesn't|don't)\s+(?:\w+\s+)?follow", said, re.I)
        if not said_so and not (re.search(r"\bbr(?:eak|oke)", said, re.I) and _reason(said)):
            out.append(f"form: design/form.md does not say on one line whether it follows or breaks lesson {lesson['id']} ({lesson['lesson']}); breaking it needs the reason")
    return out


def check(design_dir: Path | str, machine: dict[str, Any], spec: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """(failures, report) for a design folder. The size is the larger of what the design states and what its model measures."""
    root = Path(design_dir)
    form = machine.get("form") if isinstance(machine.get("form"), dict) else {}
    chosen = form.get("benchmark") if isinstance(form.get("benchmark"), dict) else {}
    enclosure = machine.get("enclosure") if isinstance(machine.get("enclosure"), dict) else {}
    bom = machine.get("bom") or machine.get("bom_lines") or []
    given_size = enclosure.get("closed_dimensions_mm")
    stated = _size(given_size)
    models, trouble, slow = [], "", []
    for step in sorted(root.rglob("*assembly*.step")):
        try:
            models.append(measure(step))
        except subprocess.TimeoutExpired as exc:  # unlike a file that cannot be read, nothing else need fail this one
            slow.append(bounded_process.too_slow(f"form: measuring {step.name}", exc.timeout))
        except Exception as exc:  # noqa: BLE001 - a model that cannot be read leaves its lines unknown; the fit check fails it
            trouble = f"{step.name}: {exc}"
    # Shut, if there are several: the model nearest the stated size, else the smallest.
    model = min(models, key=lambda m: sum(abs(a - b) for a, b in zip(m["size_mm"], stated)) if stated else math.prod(m["size_mm"])) if models else None
    size = stated if model is None or stated and math.prod(stated) >= math.prod(model["size_mm"]) else model["size_mm"]
    if size is None:
        return slow or ["form: no size: give enclosure.closed_dimensions_mm"], {"ran": False, "why": trouble or "no size and no model"}
    asked = [k for k in spec.get("kinds") or [] if k in references()["kinds"]]
    kind, limit = form.get("kind"), spec.get("limit_mm")
    foreign = kind is not None and kind not in asked
    if foreign or kind is None:
        like = find(chosen.get("name"))[0]
        kind = like if like in asked else min(asked, key=lambda k: sum(math.log(a / b) ** 2 for a, b in zip(size, _nearest(k, size)["dims_mm"]))) if asked else None
    fails = slow + form_note(root, str(chosen.get("name") or ""), kind)
    inside, left = contents(bom, model)
    said = {str(c.get("name")): c for c in form.get("controls") or [] if isinstance(c, dict)}
    seen = _model_controls(model) if model else []
    controls = [{**c, "use": said.get(c["name"], {}).get("use")} for c in seen] + [{**c, "name": n} for n, c in said.items() if n not in {c["name"] for c in seen}]
    listed = sum((_num(b.get("mass_g")) or 0) * (_num(b.get("qty")) or 1) for b in bom if isinstance(b, dict)) if isinstance(bom, list) else 0
    sides = {k: _num(given_size.get(k)) for k in "wdh"} if isinstance(given_size, dict) else {}
    rep = compare(kind, size, mass_g=max(_num(enclosure.get("total_mass_g")) or 0, listed) or None, inside=inside, left_out=left, controls=controls, model=model,
                  stands=sides if len(sides) == 3 and all(sides.values()) else None)  # type: ignore[arg-type]
    if foreign:
        rep["lines"].insert(0, {"id": "kind", "verdict": OUT, "says": f"the design calls itself {form['kind']!r}; the request asks for {' or '.join(asked) or 'nothing HS has products of'}, so it is compared with that"})
    if model and stated and any(abs(a - b) > max(3.0, 0.03 * b) for a, b in zip(stated, model["size_mm"])):
        rep["lines"].insert(0, {"id": "model", "verdict": OUT, "says": f"machine.json says {' x '.join(f'{v:g}' for v in stated)} mm, but {model['step']} measures "
                                f"{' x '.join(f'{v:g}' for v in model['size_mm'])} mm"})
    beside: list[dict[str, Any]] = []
    rep["benchmark"] = {"name": chosen.get("name"), "why": _reason(chosen.get("why"))}
    if asked and not chosen.get("name"):
        best = suggest(asked, inside, limit)
        fails.append("form.benchmark: name the one product this design follows in machine.json form.benchmark" + (f"; start from the {best['name']}" if best else ""))
    elif asked:
        refused, beside = follow(chosen["name"], asked, rep, inside, chosen.get("features") if isinstance(chosen.get("features"), dict) else {}, limit)
        if refused:
            rep["benchmark"]["refused"] = refused
            fails.append(f"form.benchmark: {refused}. A reason does not change this; follow another product")
        elif not rep["benchmark"]["why"]:
            fails.append("form.benchmark: form.benchmark.why is a sentence on why this product suits what must be inside")
    reasons = form.get("reasons") if isinstance(form.get("reasons"), dict) else {}
    given = [_reason(v) for v in reasons.values()]
    asked_why: set[str] = set()
    for line in [*rep["lines"], *beside]:  # one reason answers for the same figure in both lists
        key = line.pop("reason_id", line["id"])
        if line.pop("missing", False):
            fails.append(f"form.{line['id']}: {line['says']}. Give form.benchmark.features.{key}: " + ("{ours: millimetres}" if key.endswith("_mm") else "{ours: what it has, same: true or false}"))
        if line["verdict"] not in (OUT, DIFFERENT):
            continue
        why = _reason(reasons.get(key))
        if why and given.count(why) == 1:
            line["reason"] = why
        elif key not in asked_why:
            asked_why.add(key)
            fails.append(f"form.{line['id']}: {line['says']}. Change the form, or say why in machine.json form.reasons.{key} (a sentence of its own; the client will read it)")
    rep["benchmark"]["lines"] = beside
    rep.update(ran=True, **({"model_trouble": trouble} if trouble else {}),
               shown_to_person=[f"{x['id']}: {x['says']}. The designer's reason: {x['reason']}" for x in [*rep["lines"], *beside] if x.get("reason")])
    return fails, rep


def plain(rep: dict[str, Any]) -> str:
    out = [f"Nearest real product in size: {rep['nearest']['name']} ({' x '.join(f'{v:g}' for v in rep['nearest']['dims_mm'])} mm)"] if rep.get("nearest") else []
    mark = rep.get("benchmark") or {}
    if mark.get("name"):
        out.append(f"Follows the {mark['name']}. " + (f"Refused: {mark['refused']}" if mark.get("refused") else mark.get("why") or ""))
    return "\n".join(out + [f"{x['verdict']:9} {x['id']}: {x['says']}" + (f" Reason given: {x['reason']}" if x.get("reason") else "") for x in [*rep["lines"], *mark.get("lines", [])]])


# ---- what a designer reads first

def _figures(g: dict[str, Any]) -> str:
    named = {"range": "", "best": "best ", "easy": "easy ", "good": "good up to ", "min": "at least ", "max": "at most ", "too_much": "too much at "}
    return "; ".join(f"{word}{' to '.join(f'{x:g}' for x in g[key]) if isinstance(g[key], list) else format(g[key], 'g')} {g['unit']}" for key, word in named.items() if key in g)


def brief_section(request: str, contents: list[dict[str, Any]] | None = None, kinds: list[str] | None = None, limit_mm: Any = None) -> str:
    """The part of a brief that puts form before CAD: a product to follow, what good ones share, guidance, and the smallest it could be."""
    ref = references()
    kinds = kinds if kinds is not None else kinds_for(request, limit_mm)
    places = {ref["kinds"][k]["held"] for k in kinds}
    advice = [f"- {g['what']}: {_figures(g)}. {g['note']} ({g['figures'][0]['source']})" for g in ref["guidance"] if "all" in g["for"] or (places & set(g["for"]) if kinds else not HANDS & set(g["for"]))]
    honest = "These numbers catch a thing that is too big, heavy, sharp or out of reach. They do not make it beautiful, and passing them is not praise: look at the pictures too."
    rules = ["Follow a product's form, not its identity: no logos, names or brand marks. Copying a protected design is something to check before selling the thing.", ""]
    if not kinds:
        return "\n".join(["", "## Form: HS has no products of this kind", "",
            "HS could not match this request to a kind of product it holds figures for, so nothing below is compared with a product and no form check runs. Do not borrow a phone or a gadget as a model for a machine. "
            "Find two or three published products that do this job yourself, say in `design/form.md` which one the design follows and where its figures come from, and what it gives up. General guidance that may apply:", "",
            *advice, "", *rules, honest, ""])
    parts = [(str(c.get("name") or "part"), s, int(_num(c.get("qty")) or 1)) for c in contents or [] if (s := _size(c.get("size_mm")))]
    inside = [{"name": str(c.get("name") or "part"), "size_mm": s, "display": bool(c.get("display")), "bends": bool(c.get("bendable"))}
              for c in contents or [] if (s := _size(c.get("size_mm"))) for _ in range(int(_num(c.get("qty")) or 1))]
    best = suggest(kinds, inside, limit_mm)
    out = ["", "## Form first: start from a product people already use", "",
           "A design can pass every other check and still be a thing nobody would want to use. Do not make up a form from nothing. Learn from the family of products below, then follow one of them as far as "
           "the parts inside allow. Before any CAD, write `design/form.md`:", "",
           "1. The one product this design follows (its benchmark), of the same kind and construction, and why it suits what must be inside.",
           "2. That product's features with each figure and its source (overall size, mass, edge and corner radii, hinge and seam, bezels, control layout and spacing, finish), and for each: matched, or "
           "different and why. Where a figure is not published write unknown; do not guess it.",
           "3. One line for each lesson below, starting with its name: `follows`, or `breaks` and the reason.",
           "4. Two or three genuinely different forms, not one form in three sizes. The places where good products disagree are where real alternatives come from. For each: a rough size as `W x D x H mm`, how it "
           "is held or where it stands, and what it gives up.",
           "5. Which one you chose, and why. Start from the largest thing that must be inside and from how it is held or loaded, then let the case follow. If a control, connector or board makes the whole "
           "thing bigger, ask whether it is needed, or can go somewhere else, before making room for it.", "", *rules]
    if best:
        out += [f"Start from the **{best['name']}** unless you can say why another suits better: {ref['constructions'][best['construction']]['what']}. {' x '.join(f'{v:g}' for v in best['dims_mm'])} mm"
                + (f", {best['mass_g']:g} g" if best["mass_g"] else "") + f" ({best['source']}).", "",
                *([f"- bare part of the face: {100 - best['screen_share_pct']} % ({best['screen_basis']})"] if "screen_share_pct" in best else []),
                *(f"- {FEATURES[key]} (`{key}`): " + (f"{f['value']}{' mm' if key.endswith('_mm') else ''} ({f['source']})" if f else "unknown, not on the pages HS read") for key, f in best["features"].items()), ""]
    if parts and places & SNUG:
        volume, big = sum(math.prod(s) * n for _, s, n in parts) / 1000, max(parts, key=lambda p: math.prod(p[1]))
        out += [f"The largest thing inside is {big[0]}, {' x '.join(f'{v:g}' for v in big[1])} mm. All the parts named come to {volume:.0f} cm3, so an outside of more than "
                f"{HOLDER_VOLUME * volume:.0f} cm3 will be questioned; a rugged phone case comes to about {2.2 * volume:.0f} cm3 round the same parts.", ""]
    for k in kinds:
        kind = ref["kinds"][k]
        out += [f"### {kind['what'][0].upper() + kind['what'][1:]} (`{k}`)", "", *(f"- {p['name']}: {' x '.join(f'{v:g}' for v in p['dims_mm'])} mm" + (f", {p['mass_g']:g} g" if p["mass_g"] else "") +
                f" ({p['source']})" + (f". Cannot be followed here: {why}" if (why := cannot_hold(p, inside)) else "") for p in kind["products"]), "", "What the good ones share:", ""]
        out += [f"- `{x['id']}` {x['lesson']} Why: {x['why']} ({x['basis']}; {', '.join(s['product'] for s in x['shown_by'])}; {x['shown_by'][0]['source']})" for x in kind["lessons"]] + [""]
        for d in kind["disagree"]:
            out += [f"They disagree on {d['about']}:", "", *(f"- {c['choice']} ({', '.join(s['product'] for s in c['shown_by'])}). Gives up: {c['gives_up']}." for c in d["choices"]), ""]
    out += ["### People, worktops and walls", "", "From published sources; who was measured is in HS's `form_references.json`.", "", *advice, ""]
    return "\n".join(out + [
        "### How it is checked", "", "`hs_form_check` with `{\"design_dir\": \"design\", \"kind\": \"" + kinds[0] + "\"}` compares the design with all this, and with `size_mm` and `contents` instead it judges a rough size before "
        f"anything is drawn. It asks about anything over {OVER:g} times the largest product, " + (f"over {HOLDER_VOLUME:g} times the volume of its contents, " if places & SNUG else "") +
        f"out of reach or sharp, and about each figure more than {SAME * 100:.0f} % away from the benchmark (HS's rules of thumb). Change the form, or give a reason of a full sentence in `machine.json`:", "",
        "`" + json.dumps({"form": {"kind": kinds[0], "benchmark": {"name": best["name"] if best else "...", "why": "...", "features": {
            key: {"ours": 12} if key.endswith("_mm") else {"ours": "...", "same": False} for key, f in (best or {"features": {}})["features"].items() if f}},
            **({"controls": [{"name": "a", "x": 140, "y": 20, "size": 8, "use": "main"}]} if places & HANDS else {}), "reasons": {"thickness": "why, in words the client will read"}}}) + "`", "",
        "`features` answers for each known feature of the benchmark. `reasons` takes the name of the line it answers (`length`, `width`, `thickness`, `mass`, `face`, `finish` and so on). `controls` is for thumb controls the model does "
        "not name (`x` along the long side, `y` across, from one corner; `use` is `main` or `occasional`). Give every bought or owned part that goes inside `size_mm: [w, d, h]` on its line of the parts list and draw it "
        "in the assembly at that size: only parts found in both count as contents. Mark a screen with `\"provides\": \"display\"`.", "", honest, ""])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("design_dir", nargs="?", type=Path)
    ap.add_argument("--request", default="", help="the client's words, to know which kind of product it is")
    ap.add_argument("--kind", choices=sorted(references()["kinds"]))
    ap.add_argument("--measure", type=Path, help=argparse.SUPPRESS)
    ns = ap.parse_args(argv)
    if ns.measure:
        print(json.dumps(_measure_here(ns.measure)))
        return 0
    if ns.design_dir is None:
        ap.error("give a design folder")
    machine = json.loads((ns.design_dir / "machine.json").read_text(encoding="utf-8"))
    fails, rep = check(ns.design_dir, machine, {"kinds": [ns.kind] if ns.kind else kinds_for(ns.request)})
    print(plain(rep) if rep.get("ran") else rep["why"])
    print("\n".join(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
