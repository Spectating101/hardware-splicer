"""Recompute the figures a design states about itself, and follow its switches from contact to pin.

Outside readers went through three designs that had passed HS's simulation and every one had faults of the same few kinds:
a plate's mass that its own size contradicts, a power supply's heat worked out at the wrong load, a heating pad larger than
the cup it wraps, a door switch wired so that shut reads as open, a parts line whose link is for another part. None needs
judgement, only the design's own numbers in a form that can be worked again. Two models asked to look for them mostly missed
them.

The design declares, in ``machine.json`` (``BRIEF`` tells the designer how):

- ``function.heated_mass.parts``   what makes up the heat capacity, by size and material or by mass
- ``thermal.heat_sources``         what makes up the heat in the electronics box
- ``function.heater.fit``          the heater's size and the surface it goes on
- ``switches``                     each door, lid, float or tilt switch: contact, wiring and what the firmware takes as safe

``function_checks`` then drives each declared switch in the simulation as its wiring would. Before it did, a door's pin was
left alone there, and a designer changed the door's wiring until the untouched pin read as shut.

What this does not show: that a declared size, efficiency or contact is the real part's. A wrong figure stated consistently
passes.
"""
from __future__ import annotations

import math
import re
from typing import Any
from urllib.parse import unquote, urlparse

SCHEMA = "hardware_splicer.stated_figures.v1"
# density g/cm3, specific heat J/(g K), near room temperature; ordinary handbook values. Other materials: give both.
MATERIALS = {"aluminium": (2.70, 0.90), "stainless steel": (7.95, 0.50), "steel": (7.85, 0.48), "copper": (8.96, 0.385),
             "brass": (8.50, 0.38), "borosilicate glass": (2.23, 0.83), "water": (1.00, 4.18)}
ALIASES = {"aluminum": "aluminium", "stainless": "stainless steel", "mild steel": "steel", "borosilicate": "borosilicate glass"}
MASS_TOLERANCE = 0.15      # a hole, a rim or a rounded figure; a mass 40% out is what was found
SUM_TOLERANCE = 0.10
LEVELS = {"GND": "LOW", "0V": "LOW", "LOW": "LOW", "5V": "HIGH", "3V3": "HIGH", "3.3V": "HIGH", "VCC": "HIGH", "HIGH": "HIGH"}

BRIEF = """
## Figures HS works out again from what you declare

Declare these in `machine.json`. HS recomputes each and fails the design where the figures disagree.

- `function.heated_mass.parts`: every part of the heat capacity, adding up to `heat_capacity_j_per_k`. Each has `name`,
  `material` and either `mass_g` or a size, or both: `{"disk": {"d_mm", "t_mm"}}`, `{"plate": {"w_mm", "d_mm", "t_mm"}}`,
  `{"tube": {"od_mm", "id_mm", "l_mm"}}` or `{"volume_ml": 500}` as `size`. Give a size for every plate, disk or tube you make.
  Known materials: MATERIAL_NAMES. For any other also give `density_g_cm3` and `c_j_per_gk`.
- `thermal.heat_sources`: every source of heat in the electronics box, adding up to `sustained_power_w`. Each has `name` and
  one of `{"converter": {"v_out", "i_out_a", "efficiency"}}` (use the load current your parts list adds up to),
  `{"switch": {"v_drop_v", "i_a"}}` or `{"w": 1.5}`.
- `function.heater.fit`: `{"around": {"diameter_mm", "height_mm"}, "heater_mm": [length, width]}` for a pad or band wrapped
  round something, `{"on": [w_mm, d_mm], "heater_mm": [w, d]}` for a pad on a flat face, `{"in_hole_mm": 6.2,
  "heater_diameter_mm": 6.0}` for a cartridge, or `{"none": "why it touches no surface"}`.
- `switches`: a list, empty if there are none, with every door, lid, float or tilt switch. Each has `name`, `pin`, `contact`
  (`NO` or `NC`), `safe_when` (such as "door shut"), `operated_when_safe` (true if the lever or float is being pushed in that
  state), `wired_to` (`GND` or `5V`: what the closed contact connects the pin to), `pull` (`up` or `down`),
  `firmware_safe_level` (`HIGH` or `LOW`: what your sketch reads as safe) and `cuts_heat` (true if the heat must stop when it
  is not safe). HS drives each switch's pin in the simulation as its wiring would, so wire it for the real machine: an
  internal pull-up is fine. From a cold start with every switch safe the heater must come on within 30 s; 5 s later HS opens
  a switch that cuts the heat, and the heater must be off within 3 s.
- Each parts line's `source`, where it is a shop's page for one part, must be the page for that `part_number`.
""".replace("MATERIAL_NAMES", ", ".join(MATERIALS))


def _num(d: Any, key: str) -> float | None:
    v = d.get(key) if isinstance(d, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 else None


def _volume_cm3(size: Any) -> float | None:
    """The volume of a declared size, or None when it is not one of the known shapes with every dimension given."""
    if not isinstance(size, dict) or len(size) != 1:
        return None
    kind, s = next(iter(size.items()))
    if kind == "volume_ml":
        return _num(size, "volume_ml")
    keys = {"disk": ("d_mm", "t_mm"), "plate": ("w_mm", "d_mm", "t_mm"), "tube": ("od_mm", "id_mm", "l_mm")}.get(kind)
    v = [_num(s, k) for k in keys or ()]
    if not v or None in v:
        return None
    if kind == "plate":
        return v[0] * v[1] * v[2] / 1000.0
    if kind == "disk":
        return math.pi / 4 * v[0] ** 2 * v[1] / 1000.0
    return math.pi / 4 * (v[0] ** 2 - v[1] ** 2) * v[2] / 1000.0 if v[0] > v[1] else None


def check_mass(mass: Any) -> list[str]:
    at = "function.heated_mass"
    parts = mass.get("parts") if isinstance(mass, dict) else None
    if not isinstance(parts, list) or not parts:
        return [f"{at}.parts: list what makes up the heat capacity"]
    fails, total = [], 0.0
    for i, p in enumerate(parts):
        here = f"{at}.parts[{i}]"
        if not isinstance(p, dict):
            fails.append(f"{here}: an object with name, material and mass_g or size")
            total = math.nan
            continue
        name = str(p.get("name") or i)
        material = str(p.get("material") or "").strip().lower()
        known = MATERIALS.get(ALIASES.get(material, material), (None, None))
        density, c = _num(p, "density_g_cm3") or known[0], _num(p, "c_j_per_gk") or known[1]
        stated, volume = _num(p, "mass_g"), _volume_cm3(p.get("size"))
        if p.get("size") is not None and volume is None:
            fails.append(f"{here} ({name}): size is not a disk, plate, tube or volume_ml with every dimension")
        if c is None or (volume is not None and density is None):
            fails.append(f"{here} ({name}): HS has no figures for {material or 'no material'!r}; give density_g_cm3 and c_j_per_gk")
            total = math.nan
            continue
        worked = volume * density if volume is not None else None
        if stated is None and worked is None:
            fails.append(f"{here} ({name}): give mass_g or size")
            total = math.nan
            continue
        if stated is not None and worked is not None and abs(stated - worked) > MASS_TOLERANCE * worked:
            fails.append(f"{here} ({name}): stated as {stated:g} g, but its size in {material} is {worked:.0f} g")
        total += (worked if worked is not None else stated) * c
    whole = _num(mass, "heat_capacity_j_per_k")
    if whole is not None and math.isfinite(total) and abs(whole - total) > SUM_TOLERANCE * total:
        fails.append(f"{at}.heat_capacity_j_per_k: stated as {whole:g}, but its parts add up to {total:.0f}")
    return fails


def check_box_heat(thermal: Any) -> list[str]:
    sources = thermal.get("heat_sources") if isinstance(thermal, dict) else None
    if not isinstance(sources, list) or not sources:
        return ["thermal.heat_sources: list what heats the electronics box"]
    fails, total, said = [], 0.0, []
    for i, s in enumerate(sources):
        conv, sw = (s.get("converter"), s.get("switch")) if isinstance(s, dict) else (None, None)
        w = _num(s, "w")
        if conv is not None:
            v, a, eff = _num(conv, "v_out"), _num(conv, "i_out_a"), _num(conv, "efficiency")
            w = v * a * (1.0 / eff - 1.0) if v and a and eff and eff < 1.0 else None
        elif sw is not None:
            v, a = _num(sw, "v_drop_v"), _num(sw, "i_a")
            w = v * a if v and a else None
        if w is None:
            fails.append(f"thermal.heat_sources[{i}]: converter (v_out, i_out_a, efficiency below 1), switch (v_drop_v, i_a) or w")
            continue
        total += w
        said.append(f"{s.get('name') or i} {w:.1f} W")
    stated, ambient, r = _num(thermal, "sustained_power_w"), _num(thermal, "ambient_c"), _num(thermal, "effective_r_th_ja_k_per_w")
    if fails or stated is None:
        return fails
    if total > stated * (1 + SUM_TOLERANCE):
        text = f"thermal.sustained_power_w: stated as {stated:g} W, but its sources add up to {total:.1f} W ({', '.join(said)})"
        if ambient and r:
            text += f"; that is {ambient + total * r:.1f} C in the box, not {ambient + stated * r:.1f} C"
        fails.append(text)
    return fails


def check_heater_fit(heater: Any) -> list[str]:
    at = "function.heater.fit"
    fit = heater.get("fit") if isinstance(heater, dict) else None
    if not isinstance(fit, dict):
        return [f"{at}: say what surface the heater goes on and both sizes"]
    if str(fit.get("none") or "").strip():
        return []
    if "in_hole_mm" in fit:
        hole, d = _num(fit, "in_hole_mm"), _num(fit, "heater_diameter_mm")
        if hole is None or d is None:
            return [f"{at}: in_hole_mm and heater_diameter_mm"]
        return [f"{at}: a {d:g} mm heater does not go into a {hole:g} mm hole"] if d >= hole else []
    size = fit.get("heater_mm")
    size = [_num({"v": v}, "v") for v in size] if isinstance(size, list) and len(size) == 2 else [None]
    if "around" in fit:
        d, h = _num(fit["around"], "diameter_mm"), _num(fit["around"], "height_mm")
        if None in (d, h, *size):
            return [f"{at}: around needs diameter_mm and height_mm, and heater_mm is [length, width]"]
        face, what = [math.pi * d, h], f"a {d:g} mm round, {h:g} mm high surface ({math.pi * d:.0f} x {h:g} mm unrolled)"
    else:
        on = fit.get("on")
        face = [_num({"v": v}, "v") for v in on] if isinstance(on, list) and len(on) == 2 else [None]
        if None in (*face, *size):
            return [f"{at}: on is [w_mm, d_mm] and heater_mm is [w, d]"]
        what = f"a {face[0]:g} x {face[1]:g} mm face"
    a, b = size
    if (a <= face[0] and b <= face[1]) or (b <= face[0] and a <= face[1]):
        return []
    return [f"{at}: a {a:g} x {b:g} mm heater does not fit {what} either way round"]


def pin_when_safe(s: Any) -> str | None:
    """HIGH or LOW: what a switch's wiring puts on its pin in the safe state. None when the wiring is not fully declared or
    the pin would read the same open or closed."""
    s = s if isinstance(s, dict) else {}
    contact, pull = str(s.get("contact") or "").upper(), str(s.get("pull") or "").lower()
    closed_level, operated = LEVELS.get(str(s.get("wired_to") or "").upper()), s.get("operated_when_safe")
    open_level = {"up": "HIGH", "down": "LOW"}.get(pull)
    if contact not in ("NO", "NC") or closed_level is None or open_level in (None, closed_level) or not isinstance(operated, bool):
        return None
    return closed_level if operated == (contact == "NO") else open_level


def check_switches(switches: Any) -> list[str]:
    if not isinstance(switches, list):
        return ["switches: a list of every door, lid, float or tilt switch; empty if there are none"]
    fails = []
    for i, s in enumerate(switches):
        s = s if isinstance(s, dict) else {}
        at = f"switches[{i}] ({s.get('name') or 'unnamed'})"
        contact, pull = str(s.get("contact") or "").upper(), str(s.get("pull") or "").lower()
        closed_level = LEVELS.get(str(s.get("wired_to") or "").upper())
        reads = str(s.get("firmware_safe_level") or "").upper()
        is_operated, safe = s.get("operated_when_safe"), str(s.get("safe_when") or "").strip()
        if contact not in ("NO", "NC") or pull not in ("up", "down") or not closed_level or reads not in ("HIGH", "LOW") \
                or not isinstance(is_operated, bool) or not isinstance(s.get("cuts_heat"), bool) or not safe:
            fails.append(f"{at}: contact NO or NC, safe_when, operated_when_safe true or false, wired_to GND or 5V, pull up or down, "
                         "firmware_safe_level HIGH or LOW, cuts_heat true or false")
            continue
        open_level = "HIGH" if pull == "up" else "LOW"
        if open_level == closed_level:
            fails.append(f"{at}: the pin reads {open_level} whether the contact is open or closed; pull it the other way")
            continue
        closed = is_operated == (contact == "NO")
        level = pin_when_safe(s)
        if level != reads:
            fails.append(f"{at}: when safe ({safe}) the switch is {'operated' if is_operated else 'not operated'}, so its {contact} "
                         f"contact is {'closed' if closed else 'open'} and the pin reads {level}, but the firmware takes {reads} "
                         "as safe: it works backwards")
    return fails


_PRODUCT_PAGE = re.compile(r"/(?:products/detail|ProductDetail)/[^/]+/([^/?]+)", re.I)


def link_mismatches(bom: Any) -> list[dict[str, str]]:
    """Parts lines whose shop page names another part. Only pages whose address holds the part number are read."""
    def plain(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())
    out = []
    for line in bom if isinstance(bom, list) else []:
        if not isinstance(line, dict):
            continue
        number, m = plain(str(line.get("part_number") or "")), _PRODUCT_PAGE.search(unquote(urlparse(str(line.get("source") or "")).path))
        page = plain(m.group(1)) if m else ""
        if number and page and number not in page and page not in number:
            out.append({"part_number": str(line["part_number"]), "page_is_for": m.group(1)})
    return out


def check(mj: dict[str, Any], bom: Any) -> tuple[list[str], dict[str, Any]]:
    """Failures naming the field to change, and a report."""
    fn = mj.get("function") if isinstance(mj.get("function"), dict) else {}
    links = link_mismatches(bom)
    fails = (check_mass(fn.get("heated_mass")) + check_box_heat(mj.get("thermal")) + check_heater_fit(fn.get("heater"))
             + check_switches(mj.get("switches"))
             + [f"bom {x['part_number']}: its source is the page for {x['page_is_for']}; list the part you link, or link the part "
                "you list; give the parts of a kit a line each" for x in links])
    return fails, {"schema": SCHEMA, "ran": True, "failures": len(fails), "not_shown": "that declared sizes, efficiencies and "
                   "contacts are the real parts'"}
