"""CadQuery 2.x parametric CAD model for the Poseidon 3-Channel Syringe Pump (one pump unit).

Coordinate convention (Global Assembly, mm):
  X: Pump axis (0 at rear of 2040 extrusion, +X toward syringe Luer tip).
  Y: Lateral width (0 on pump centerline).
  Z: Vertical height (0 at bottom of 2040 extrusion / tabletop).

Outputs (written to ./out/ relative to this script):
  - rear_block.step
  - front_block.step
  - carriage.step
  - plunger_clamp.step
  - syringe_clamp.step
  - pump_assembly.step  (all printed parts + off-the-shelf bought part envelopes + 60 mL syringe)
"""
from __future__ import annotations

import math
from pathlib import Path

import cadquery as cq

# ==============================================================================
# Parametric Dimensions (all in millimetres)
# ==============================================================================

# 2040 Aluminum Extrusion Base
EXTRUSION_L = 400.0
EXTRUSION_W = 40.0
EXTRUSION_H = 20.0
Z_BASE = EXTRUSION_H  # 20.0 mm

# Drive Axis & Linear Guides (in assembly Z)
Z_SCREW = 44.0
ROD_OFFSET_Y = 25.0
ROD_D = 8.0
ROD_L = 300.0
ROD_BORE_D = 8.20

SCREW_D = 8.0
SCREW_L = 300.0
T8_NUT_FLANGE_D = 22.0
T8_NUT_FLANGE_T = 3.5
T8_NUT_BOSS_D = 10.2
T8_NUT_BOSS_L = 11.5
T8_NUT_BCD = 16.0
T8_NUT_BORE_D = 10.6

# Bearings & Coupler & Collars
LM8UU_OD = 15.0
LM8UU_L = 24.0
LM8UU_BORE_D = 15.20

B608_OD = 22.0
B608_W = 7.0
B608_BORE_D = 22.15
B608_CLEAR_D = 14.0

COUPLER_OD = 19.0
COUPLER_L = 25.0

COLLAR_OD = 14.0
COLLAR_W = 7.0

# NEMA 17 Motor (17HS4401)
NEMA17_W = 42.3
NEMA17_L = 40.0
NEMA17_PILOT_D = 22.0
NEMA17_PILOT_H = 2.0
NEMA17_SHAFT_D = 5.0
NEMA17_SHAFT_L = 22.0
NEMA17_BOLT_SPACING = 31.0

# Syringe Geometry (60 mL BD Luer-Lok reference, 90-degree V-cradle)
SYRINGE_60_BARREL_OD = 29.8
SYRINGE_60_BARREL_L = 132.0
SYRINGE_60_FLANGE_W = 44.0
SYRINGE_60_FLANGE_H = 33.0
SYRINGE_60_FLANGE_T = 2.5
SYRINGE_60_PLUNGER_FLANGE_D = 28.0
SYRINGE_60_PLUNGER_FLANGE_T = 2.5
SYRINGE_60_STEM_D = 18.0

Z_SYRINGE_60 = 86.0  # Centerline of 60 mL syringe in assembly
V_VERTEX_Z_ASM = Z_SYRINGE_60 - (SYRINGE_60_BARREL_OD * 0.5) * math.sqrt(2.0)  # 64.928 mm

# Assembly X Layout
X_MOTOR_BACK = 8.0
X_REAR_BLOCK = 48.0       # Rear motor flange starts here (48..122)
X_COUPLER_START = 58.0    # 58..83
X_SCREW_START = 71.0      # 71..371 (300 mm)
X_ROD_START = 88.0        # 88..388 (300 mm)
X_COLLAR_1 = 106.0        # 106..113 (against rear 608ZZ at 99..106)
X_CARRIAGE_ASM = 260.0    # Mid-stroke demonstration position (~42 mL fill in 60 mL syringe)
X_COLLAR_2 = 353.0        # 353..360 (against front 608ZZ at 360..367)
X_FRONT_BLOCK = 360.0     # Front block bulkhead starts here (360..392, foot 344..400)

# Fastener Clearances
M3_CLEAR_D = 3.4
M4_CLEAR_D = 4.5
M4_HEX_AF = 7.3
M5_CLEAR_D = 5.5

OUT_DIR = Path(__file__).resolve().parent / "out"


# ==============================================================================
# Primitive Helpers (explicit global coordinates, no ambiguous plane offsets)
# ==============================================================================

def box_at(lx: float, ly: float, lz: float, x0: float, y_center: float, z0: float) -> cq.Workplane:
    return cq.Workplane("XY").box(lx, ly, lz, centered=(False, True, False)).translate((x0, y_center, z0))


def cyl_x(r: float, length: float, x0: float, y: float, z: float) -> cq.Workplane:
    return cq.Workplane("YZ").circle(r).extrude(length).translate((x0, y, z))


def cyl_y(r: float, length: float, x: float, y0: float, z: float) -> cq.Workplane:
    return (
        cq.Workplane("XY")
        .circle(r)
        .extrude(length)
        .rotate((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), -90.0)
        .translate((x, y0, z))
    )


def cyl_z(r: float, length: float, x: float, y: float, z0: float) -> cq.Workplane:
    return cq.Workplane("XY").circle(r).extrude(length).translate((x, y, z0))


def v_groove_x(x0: float, length: float, z_vertex: float, half_w: float = 45.0, upward: bool = True) -> cq.Workplane:
    """Create a 90-degree triangular prism along +X for cutting a V-cradle or inverted V-notch."""
    z_wing = z_vertex + half_w if upward else z_vertex - half_w
    pts = [(0.0, z_vertex), (half_w, z_wing), (-half_w, z_wing)]
    return cq.Workplane("YZ").polyline(pts).close().extrude(length).translate((x0, 0.0, 0.0))


# ==============================================================================
# Printed Part Builders (each built in its own local frame, Z=0 on base/mount)
# ==============================================================================

def build_rear_block() -> cq.Workplane:
    """Rear motor mount, open coupler bay, 608ZZ thrust housing, and rod clamps.
    Local X: 0..74 (Assembly X: 48..122), Z: 0..46 (Assembly Z: 20..66).
    """
    z_screw = Z_SCREW - Z_BASE  # 24.0 mm

    solid = box_at(8.0, 68.0, 46.0, 0.0, 0.0, 0.0)
    solid = solid.union(box_at(67.0, 40.0, 6.0, 7.0, 0.0, 0.0))
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(32.0, 12.0, 38.0, 7.0, sy * 28.0, 0.0))
    solid = solid.union(box_at(20.0, 68.0, 38.0, 38.0, 0.0, 0.0))

    # Motor pilot & shaft clearance
    solid = solid.cut(cyl_x(22.4 * 0.5, 10.0, -1.0, 0.0, z_screw))
    # 4x NEMA 17 M3 mounting holes
    half_b = NEMA17_BOLT_SPACING * 0.5
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            solid = solid.cut(cyl_x(M3_CLEAR_D * 0.5, 10.0, -1.0, sy * half_b, z_screw + sz * half_b))

    # 4x M5 base mounting holes (X=18 and X=66, Y=+-10)
    for hx in (18.0, 66.0):
        for sy in (-1.0, 1.0):
            solid = solid.cut(cyl_z(M5_CLEAR_D * 0.5, 8.0, hx, sy * 10.0, -1.0))

    # Rear 608ZZ bearing pocket (X: 51..58) and thrust shoulder bore (X: 38..51)
    solid = solid.cut(cyl_x(B608_CLEAR_D * 0.5, 16.0, 37.0, 0.0, z_screw))
    solid = solid.cut(cyl_x(B608_BORE_D * 0.5, 8.0, 51.0, 0.0, z_screw))

    # Smooth rod blind sockets (X: 40..58) + pinch slots + M3 clamp holes & nut pockets
    for sy in (-1.0, 1.0):
        ry = sy * ROD_OFFSET_Y
        solid = solid.cut(cyl_x(ROD_BORE_D * 0.5, 19.0, 40.0, ry, z_screw))
        solid = solid.cut(box_at(19.0, 1.6, 16.0, 40.0, ry, z_screw))
        y_start = 16.5 if sy > 0 else -35.0
        solid = solid.cut(cyl_y(M3_CLEAR_D * 0.5, 18.5, 49.0, y_start, 33.0))
        solid = solid.cut(box_at(6.2, 3.2, 7.0, 45.9, sy * 18.5, 29.8))

    return solid


def build_front_block() -> cq.Workplane:
    """Front 608ZZ bearing housing, rod clamps, barrel flange slot, and 90-deg V-cradle.
    Local X: -16..40 (Bulkhead 0..32, Assembly X: 360..392), Z: 0..78 (Assembly Z: 20..98).
    """
    z_screw = Z_SCREW - Z_BASE                  # 24.0 mm
    v_vertex_local = V_VERTEX_Z_ASM - Z_BASE    # 44.928 mm

    solid = box_at(56.0, 40.0, 6.0, -16.0, 0.0, 0.0)
    solid = solid.union(box_at(32.0, 74.0, 37.0, 0.0, 0.0, 0.0))
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(16.0, 13.0, 7.0, 16.0, sy * 30.5, 36.0))
    solid = solid.union(box_at(24.0, 46.0, 42.0, 8.0, 0.0, 36.0))

    # 4x M5 base mounting holes (X=-8 and X=36, Y=+-10)
    for hx in (-8.0, 36.0):
        for sy in (-1.0, 1.0):
            solid = solid.cut(cyl_z(M5_CLEAR_D * 0.5, 8.0, hx, sy * 10.0, -1.0))

    # Front 608ZZ bearing pocket (X: 0..7) and screw tip clearance bore (X: 7..14)
    solid = solid.cut(cyl_x(B608_BORE_D * 0.5, 8.0, -1.0, 0.0, z_screw))
    solid = solid.cut(cyl_x(B608_CLEAR_D * 0.5, 8.0, 6.5, 0.0, z_screw))

    # Smooth rod blind sockets (X: 0..28) + pinch slots + M3 clamp bolts
    for sy in (-1.0, 1.0):
        ry = sy * ROD_OFFSET_Y
        solid = solid.cut(cyl_x(ROD_BORE_D * 0.5, 29.0, -1.0, ry, z_screw))
        solid = solid.cut(box_at(29.0, 1.6, 14.0, -1.0, ry, z_screw))
        y_start = 16.5 if sy > 0 else -38.0
        solid = solid.cut(cyl_y(M3_CLEAR_D * 0.5, 21.5, 14.0, y_start, 32.0))
        solid = solid.cut(box_at(6.2, 3.2, 7.0, 10.9, sy * 18.5, 28.8))

    # Barrel flange slot (X: 12..15.5, Y: -23..23, Z >= 38)
    solid = solid.cut(box_at(3.5, 47.0, 42.0, 12.0, 0.0, 38.0))
    # 90-degree V-cradle along X (X: 7.5..32.5)
    solid = solid.cut(v_groove_x(7.5, 25.0, v_vertex_local, half_w=40.0, upward=True))

    # Outboard M4x60 bolt bores + side-entry hex pockets (X=24, Y=+-31.5)
    for sy in (-1.0, 1.0):
        by = sy * 31.5
        solid = solid.cut(cyl_z(M4_CLEAR_D * 0.5, 15.0, 24.0, by, 35.0))
        y_p0 = 27.5 if sy > 0 else -38.0
        solid = solid.cut(box_at(8.0, 10.5, 3.8, 20.0, (y_p0 + (y_p0 + 10.5)) * 0.5, 36.0))

    return solid


def build_carriage() -> cq.Workplane:
    """Moving carriage: 2x LM8UU housings, T8 brass nut mount, plunger flange slot, and M4 decks.
    Local X: 0..55, Y: -36..36, Z: 0..62 (Assembly Z_carriage_base = 32.0).
    """
    z_screw = 12.0  # Z_SCREW in local carriage coords

    solid = box_at(36.0, 72.0, 25.0, 0.0, 0.0, 0.0)
    solid = solid.union(box_at(24.0, 41.8, 38.0, 12.0, 0.0, 24.0))
    solid = solid.union(box_at(20.0, 41.8, 2.5, 35.0, 0.0, 24.0))
    # Deepened front cheeks (X: 39.5..55.0, |Y|: 10.5..20.9) + full-height side gusset walls
    # (X: 35.0..55.0, |Y|: 17.1..20.9) tying the cheeks directly to the rear pusher wall
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(15.5, 10.4, 38.0, 39.5, sy * 15.7, 24.0))
        solid = solid.union(box_at(20.0, 3.8, 38.0, 35.0, sy * 19.0, 24.0))
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(24.0, 18.0, 8.0, 31.0, sy * 27.0, 24.0))

    # T8 nut boss + screw through-bore (X: 0..36)
    solid = solid.cut(cyl_x(T8_NUT_BORE_D * 0.5, 38.0, -1.0, 0.0, z_screw))
    r_m3 = (T8_NUT_BCD * 0.5) / math.sqrt(2.0)
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            my = sy * r_m3
            mz = z_screw + sz * r_m3
            solid = solid.cut(cyl_x(M3_CLEAR_D * 0.5, 16.0, -1.0, my, mz))
            solid = solid.cut(cyl_x(3.4, 24.0, 13.5, my, mz))

    # 2x LM8UU bearing bores (X: 0..30, shoulder X: 30..36) + pinch slots
    for sy in (-1.0, 1.0):
        ry = sy * ROD_OFFSET_Y
        solid = solid.cut(cyl_x(LM8UU_BORE_D * 0.5, 31.0, -1.0, ry, z_screw))
        solid = solid.cut(cyl_x(12.5 * 0.5, 8.0, 29.5, ry, z_screw))
        solid = solid.cut(box_at(28.0, 1.6, 14.0, 2.0, ry, z_screw))
        y_start = 15.5 if sy > 0 else -37.0
        solid = solid.cut(cyl_y(M3_CLEAR_D * 0.5, 21.5, 18.0, y_start, 21.5))
        solid = solid.cut(box_at(6.2, 3.2, 7.0, 14.9, sy * 17.5, 18.0))

    # Widened guide grooves for plunger_clamp web (|Y| <= 16.8): X 39.5..44.4 (0.2 mm rear,
    # 0.3 mm front clearance), |Y| <= 17.1 (0.3 mm lateral clearance per side), leaving 10.6 mm
    # thick cheek walls (X 44.4..55.0) backed by 3.8 mm side walls (|Y| 17.1..20.9)
    for sy in (-1.0, 1.0):
        solid = solid.cut(box_at(5.0, 7.0, 38.0, 39.4, sy * 13.6, 26.5))

    # Outboard M4x60 bolt bores + bottom hex head pockets (X=41.5, Y=+-29.0)
    for sy in (-1.0, 1.0):
        by = sy * 29.0
        solid = solid.cut(cyl_z(M4_CLEAR_D * 0.5, 10.0, 41.5, by, 23.0))
        solid = solid.cut(
            cq.Workplane("XY")
            .polygon(6, M4_HEX_AF / math.cos(math.pi / 6.0))
            .extrude(4.5)
            .translate((41.5, by, 23.8))
        )

    return solid


def build_plunger_clamp() -> cq.Workplane:
    """Sliding inverted-V plunger retainer bar (withdraw & infuse retention for 1..60 mL).
    Local X: 0..4.4 (bolt pads 0..6.5), Y: -34.5..34.5, Z: 0..26 (flat X=0 face for support-free printing).
    """
    # Central web sliding in carriage grooves
    solid = box_at(4.4, 33.6, 26.0, 0.0, 0.0, 0.0)
    # Upper crossbar spanning between drop arms (Y: -23.7..23.7, Z: 18..26)
    solid = solid.union(box_at(4.4, 47.4, 8.0, 0.0, 0.0, 18.0))
    # Drop arms at Y: +-22.45 (clear of carriage front_cheeks at |Y| <= 21.0)
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(4.4, 2.5, 20.0, 0.0, sy * 22.45, 6.0))
    # Outboard bolt pads at Y: +-29.0 (Z: 6..12, open air above Z=12 for wingnut)
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(6.5, 13.0, 6.0, 0.0, sy * 28.0, 6.0))

    # Inverted 90-deg V-notch (apex at Z=14.0)
    solid = solid.cut(v_groove_x(-1.0, 10.0, 14.0, half_w=16.0, upward=False))
    # Clear gap between web (Y=+-16.8) and drop arms (Y=+-21.2)
    for sy in (-1.0, 1.0):
        solid = solid.cut(box_at(10.0, 4.4, 19.0, -1.0, sy * 19.0, -1.0))

    # M4 hole on +Y ear (X=1.8, Y=+29.0) and side-opening fork slot on -Y ear (X=1.8, Y=-29.0..-35.5)
    solid = solid.cut(cyl_z(M4_CLEAR_D * 0.5, 10.0, 1.8, 29.0, 4.0))
    solid = solid.cut(cyl_z(M4_CLEAR_D * 0.5, 10.0, 1.8, -29.0, 4.0))
    solid = solid.cut(box_at(M4_CLEAR_D, 6.5, 10.0, 1.8 - M4_CLEAR_D * 0.5, -32.25, 4.0))

    return solid


def build_syringe_clamp() -> cq.Workplane:
    """Top V-clamp bar locking syringe barrel into front_block V-cradle (1..60 mL).
    Local X: 0..10.0, Y: -36..36, Z: 0..28 (flat X=0 face for support-free printing).
    """
    solid = box_at(10.0, 44.0, 28.0, 0.0, 0.0, 0.0)
    solid = solid.union(box_at(10.0, 52.0, 8.0, 0.0, 0.0, 20.0))
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(10.0, 3.0, 22.0, 0.0, sy * 24.5, 6.0))
    for sy in (-1.0, 1.0):
        solid = solid.union(box_at(10.0, 11.0, 6.0, 0.0, sy * 30.5, 6.0))

    # Inverted 90-deg V-notch (apex at Z=16.0)
    solid = solid.cut(v_groove_x(-1.0, 12.0, 16.0, half_w=18.0, upward=False))
    # Clear gap between web (Y=+-22) and drop arms (Y=+-23)
    for sy in (-1.0, 1.0):
        solid = solid.cut(box_at(12.0, 1.5, 21.0, -1.0, sy * 22.4, -1.0))

    # M4 hole on +Y ear (X=6.0, Y=+31.5) and side-opening fork slot on -Y ear (X=6.0, Y=-31.5..-37.0)
    solid = solid.cut(cyl_z(M4_CLEAR_D * 0.5, 10.0, 6.0, 31.5, 4.0))
    solid = solid.cut(cyl_z(M4_CLEAR_D * 0.5, 10.0, 6.0, -31.5, 4.0))
    solid = solid.cut(box_at(M4_CLEAR_D, 6.0, 10.0, 6.0 - M4_CLEAR_D * 0.5, -34.5, 4.0))

    return solid


# ==============================================================================
# Off-the-Shelf Bought Part Envelopes (zero-interference hollow bores)
# ==============================================================================

def make_extrusion() -> cq.Workplane:
    ext = box_at(EXTRUSION_L, EXTRUSION_W, EXTRUSION_H, 0.0, 0.0, 0.0)
    # Cut two longitudinal T-slot channels on top face (Y=+-10, Z=14..20.5) so M5 bolts do not overlap
    for sy in (-1.0, 1.0):
        ext = ext.cut(box_at(EXTRUSION_L + 2.0, 10.0, 6.5, -1.0, sy * 10.0, 14.0))
    return ext


def make_nema17() -> cq.Workplane:
    body = box_at(NEMA17_L, NEMA17_W, NEMA17_W, 0.0, 0.0, -NEMA17_W * 0.5)
    # Cut 4x M3 tapped bores (4.5 mm deep) on front face for zero overlap with M3 mounting bolts
    half_b = NEMA17_BOLT_SPACING * 0.5
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            body = body.cut(cyl_x(1.55, 5.0, NEMA17_L - 4.5, sy * half_b, sz * half_b))
    pilot = cyl_x(NEMA17_PILOT_D * 0.5, NEMA17_PILOT_H, NEMA17_L, 0.0, 0.0)
    shaft = cyl_x(NEMA17_SHAFT_D * 0.5, NEMA17_SHAFT_L, NEMA17_L, 0.0, 0.0)
    return body.union(pilot).union(shaft)


def make_coupler() -> cq.Workplane:
    c = cyl_x(COUPLER_OD * 0.5, COUPLER_L, 0.0, 0.0, 0.0)
    c = c.cut(cyl_x(2.55, 13.0, -0.5, 0.0, 0.0))
    c = c.cut(cyl_x(4.05, 13.0, 12.5, 0.0, 0.0))
    return c


def make_bearing_608() -> cq.Workplane:
    return cyl_x(B608_OD * 0.5, B608_W, 0.0, 0.0, 0.0).cut(cyl_x(4.05, B608_W + 1.0, -0.5, 0.0, 0.0))


def make_collar() -> cq.Workplane:
    return cyl_x(COLLAR_OD * 0.5, COLLAR_W, 0.0, 0.0, 0.0).cut(cyl_x(4.05, COLLAR_W + 1.0, -0.5, 0.0, 0.0))


def make_rod() -> cq.Workplane:
    return cyl_x(ROD_D * 0.5, ROD_L, 0.0, 0.0, 0.0)


def make_leadscrew() -> cq.Workplane:
    return cyl_x(SCREW_D * 0.5, SCREW_L, 0.0, 0.0, 0.0)


def make_t8_nut() -> cq.Workplane:
    flange = cyl_x(T8_NUT_FLANGE_D * 0.5, T8_NUT_FLANGE_T, 0.0, 0.0, 0.0)
    boss = cyl_x(T8_NUT_BOSS_D * 0.5, T8_NUT_BOSS_L, T8_NUT_FLANGE_T, 0.0, 0.0)
    nut = flange.union(boss).cut(cyl_x(4.05, T8_NUT_FLANGE_T + T8_NUT_BOSS_L + 1.0, -0.5, 0.0, 0.0))
    r_m3 = (T8_NUT_BCD * 0.5) / math.sqrt(2.0)
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            nut = nut.cut(cyl_x(1.6, T8_NUT_FLANGE_T + 1.0, -0.5, sy * r_m3, sz * r_m3))
    return nut


def make_lm8uu() -> cq.Workplane:
    return cyl_x(LM8UU_OD * 0.5, LM8UU_L, 0.0, 0.0, 0.0).cut(cyl_x(4.05, LM8UU_L + 1.0, -0.5, 0.0, 0.0))


def make_m5_bolt() -> cq.Workplane:
    shank = cyl_z(2.45, 10.0, 0.0, 0.0, -5.0)
    head = cyl_z(4.2, 5.0, 0.0, 0.0, 5.0)
    return shank.union(head)


def make_m4_bolt_wingnut(nut_z: float) -> cq.Workplane:
    head = cyl_z(3.25, 3.0, 0.0, 0.0, 0.0)
    shank = cyl_z(1.95, 57.0, 0.0, 0.0, 3.0)
    # Orient wings along X (18 x 8 mm) so nut clears clamp drop arms and sits cleanly on outer pad
    nut = box_at(18.0, 8.0, 6.0, -9.0, 0.0, nut_z).cut(cyl_z(2.0, 8.0, 0.0, 0.0, nut_z - 1.0))
    return head.union(shank).union(nut)


def make_m3_screw_head_rear(length: float = 16.0) -> cq.Workplane:
    """M3 screw with head at X: -3..0 and shank at X: 0..length."""
    head = cyl_x(2.7, 3.0, -3.0, 0.0, 0.0)
    shank = cyl_x(1.45, length, 0.0, 0.0, 0.0)
    return head.union(shank)


def make_m3_screw_head_front(length: float = 12.0) -> cq.Workplane:
    """M3 screw with shank at X: 0..length and head at X: length..length+3."""
    shank = cyl_x(1.45, length, 0.0, 0.0, 0.0)
    head = cyl_x(2.7, 3.0, length, 0.0, 0.0)
    return shank.union(head)


def make_syringe_60ml(plunger_extension: float) -> cq.Workplane:
    """Simple envelope of a 60 mL BD Luer-Lok syringe positioned at barrel flange X=0."""
    flange = box_at(SYRINGE_60_FLANGE_T, SYRINGE_60_FLANGE_W, SYRINGE_60_FLANGE_H,
                    -SYRINGE_60_FLANGE_T * 0.5, 0.0, -SYRINGE_60_FLANGE_H * 0.5)
    barrel = cyl_x(SYRINGE_60_BARREL_OD * 0.5, SYRINGE_60_BARREL_L,
                   SYRINGE_60_FLANGE_T * 0.5, 0.0, 0.0)
    luer = cyl_x(4.0, 11.0, SYRINGE_60_FLANGE_T * 0.5 + SYRINGE_60_BARREL_L, 0.0, 0.0)
    stem = cyl_x(SYRINGE_60_STEM_D * 0.5, plunger_extension - SYRINGE_60_FLANGE_T * 0.5,
                 -plunger_extension, 0.0, 0.0)
    p_flange = cyl_x(SYRINGE_60_PLUNGER_FLANGE_D * 0.5, SYRINGE_60_PLUNGER_FLANGE_T,
                     -plunger_extension - SYRINGE_60_PLUNGER_FLANGE_T * 0.5, 0.0, 0.0)
    return flange.union(barrel).union(luer).union(stem).union(p_flange)


# ==============================================================================
# Build, Export Printed Parts, and Assemble
# ==============================================================================

def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    rear_block = build_rear_block()
    front_block = build_front_block()
    carriage = build_carriage()
    plunger_clamp = build_plunger_clamp()
    syringe_clamp = build_syringe_clamp()

    printed = {
        "rear_block": rear_block,
        "front_block": front_block,
        "carriage": carriage,
        "plunger_clamp": plunger_clamp,
        "syringe_clamp": syringe_clamp,
    }
    for name, solid in printed.items():
        cq.exporters.export(solid, str(OUT_DIR / f"{name}.step"))

    assy = cq.Assembly(name="poseidon_pump")
    c_pla = cq.Color(0.20, 0.55, 0.78, 1.0)
    c_alu = cq.Color(0.75, 0.77, 0.80, 1.0)
    c_steel = cq.Color(0.55, 0.58, 0.62, 1.0)
    c_brass = cq.Color(0.80, 0.65, 0.25, 1.0)
    c_motor = cq.Color(0.18, 0.18, 0.20, 1.0)
    c_syringe = cq.Color(0.90, 0.94, 0.96, 0.55)

    z_carriage_base = Z_SCREW - 12.0  # 32.0 mm

    # Printed parts
    assy.add(rear_block, name="rear_block",
             loc=cq.Location(cq.Vector(X_REAR_BLOCK, 0.0, Z_BASE)), color=c_pla)
    assy.add(front_block, name="front_block",
             loc=cq.Location(cq.Vector(X_FRONT_BLOCK, 0.0, Z_BASE)), color=c_pla)
    assy.add(carriage, name="carriage",
             loc=cq.Location(cq.Vector(X_CARRIAGE_ASM, 0.0, z_carriage_base)), color=c_pla)

    z_pclamp_asm = Z_SYRINGE_60 + (SYRINGE_60_STEM_D * 0.5) * math.sqrt(2.0) - 14.0
    assy.add(plunger_clamp, name="plunger_clamp",
             loc=cq.Location(cq.Vector(X_CARRIAGE_ASM + 39.7, 0.0, z_pclamp_asm)), color=c_pla)

    z_sclamp_asm = Z_SYRINGE_60 + (SYRINGE_60_BARREL_OD * 0.5) * math.sqrt(2.0) - 16.0
    assy.add(syringe_clamp, name="syringe_clamp",
             loc=cq.Location(cq.Vector(X_FRONT_BLOCK + 18.0, 0.0, z_sclamp_asm)), color=c_pla)

    # Bought parts
    assy.add(make_extrusion(), name="P_EXTRUSION",
             loc=cq.Location(cq.Vector(0.0, 0.0, 0.0)), color=c_alu)
    assy.add(make_nema17(), name="P_MOTOR",
             loc=cq.Location(cq.Vector(X_MOTOR_BACK, 0.0, Z_SCREW)), color=c_motor)
    assy.add(make_coupler(), name="P_COUPLER",
             loc=cq.Location(cq.Vector(X_COUPLER_START, 0.0, Z_SCREW)), color=c_alu)
    assy.add(make_leadscrew(), name="P_LEADSCREW",
             loc=cq.Location(cq.Vector(X_SCREW_START, 0.0, Z_SCREW)), color=c_steel)
    assy.add(make_t8_nut(), name="P_T8_NUT",
             loc=cq.Location(cq.Vector(X_CARRIAGE_ASM - T8_NUT_FLANGE_T, 0.0, Z_SCREW)), color=c_brass)

    rod = make_rod()
    lm8uu = make_lm8uu()
    for idx, sy in enumerate((-1.0, 1.0), start=1):
        assy.add(rod, name=f"P_ROD_{idx}",
                 loc=cq.Location(cq.Vector(X_ROD_START, sy * ROD_OFFSET_Y, Z_SCREW)), color=c_steel)
        assy.add(lm8uu, name=f"P_LM8UU_{idx}",
                 loc=cq.Location(cq.Vector(X_CARRIAGE_ASM + 6.0, sy * ROD_OFFSET_Y, Z_SCREW)), color=c_steel)

    b608 = make_bearing_608()
    assy.add(b608, name="P_608ZZ_1",
             loc=cq.Location(cq.Vector(X_REAR_BLOCK + 51.0, 0.0, Z_SCREW)), color=c_steel)
    assy.add(b608, name="P_608ZZ_2",
             loc=cq.Location(cq.Vector(X_FRONT_BLOCK, 0.0, Z_SCREW)), color=c_steel)

    collar = make_collar()
    assy.add(collar, name="P_COLLAR_1",
             loc=cq.Location(cq.Vector(X_COLLAR_1, 0.0, Z_SCREW)), color=c_steel)
    assy.add(collar, name="P_COLLAR_2",
             loc=cq.Location(cq.Vector(X_COLLAR_2, 0.0, Z_SCREW)), color=c_steel)

    # M5 base bolts
    m5 = make_m5_bolt()
    m5_coords = [
        (X_REAR_BLOCK + 18.0, -10.0), (X_REAR_BLOCK + 18.0, 10.0),
        (X_REAR_BLOCK + 66.0, -10.0), (X_REAR_BLOCK + 66.0, 10.0),
        (X_FRONT_BLOCK - 8.0, -10.0), (X_FRONT_BLOCK - 8.0, 10.0),
        (X_FRONT_BLOCK + 36.0, -10.0), (X_FRONT_BLOCK + 36.0, 10.0),
    ]
    for idx, (bx, by) in enumerate(m5_coords, start=1):
        assy.add(m5, name=f"P_M5_T_SET_{idx}",
                 loc=cq.Location(cq.Vector(bx, by, Z_BASE + 1.0)), color=c_steel)

    # M4x60 clamp bolts + wingnuts
    m4_c = make_m4_bolt_wingnut(nut_z=z_pclamp_asm - (z_carriage_base + 24.5) + 12.1)
    assy.add(m4_c, name="P_M4_WING_SET_1",
             loc=cq.Location(cq.Vector(X_CARRIAGE_ASM + 41.5, -29.0, z_carriage_base + 24.5)), color=c_steel)
    assy.add(m4_c, name="P_M4_WING_SET_2",
             loc=cq.Location(cq.Vector(X_CARRIAGE_ASM + 41.5, 29.0, z_carriage_base + 24.5)), color=c_steel)

    m4_f = make_m4_bolt_wingnut(nut_z=z_sclamp_asm - (Z_BASE + 36.5) + 12.1)
    assy.add(m4_f, name="P_M4_WING_SET_3",
             loc=cq.Location(cq.Vector(X_FRONT_BLOCK + 24.0, -31.5, Z_BASE + 36.5)), color=c_steel)
    assy.add(m4_f, name="P_M4_WING_SET_4",
             loc=cq.Location(cq.Vector(X_FRONT_BLOCK + 24.0, 31.5, Z_BASE + 36.5)), color=c_steel)

    # M3 screws (4 motor + 4 T8 nut + 4 rod clamp)
    m3_motor = make_m3_screw_head_front(12.0)
    half_b = NEMA17_BOLT_SPACING * 0.5
    m3_idx = 1
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            assy.add(m3_motor, name=f"P_M3_FASTENER_{m3_idx}",
                     loc=cq.Location(cq.Vector(X_REAR_BLOCK - 4.0, sy * half_b, Z_SCREW + sz * half_b)),
                     color=c_steel)
            m3_idx += 1

    r_m3 = (T8_NUT_BCD * 0.5) / math.sqrt(2.0)
    m3_nut = make_m3_screw_head_rear(16.0)
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            assy.add(m3_nut, name=f"P_M3_FASTENER_{m3_idx}",
                     loc=cq.Location(cq.Vector(X_CARRIAGE_ASM - T8_NUT_FLANGE_T, sy * r_m3, Z_SCREW + sz * r_m3)),
                     color=c_steel)
            m3_idx += 1

    m3_clamp = cyl_y(1.45, 16.0, 0.0, 0.0, 0.0)
    for bx, bz in (
        (X_REAR_BLOCK + 49.0, Z_BASE + 33.0),
        (X_FRONT_BLOCK + 14.0, Z_BASE + 32.0),
    ):
        for sy in (-1.0, 1.0):
            y0 = 18.5 if sy > 0 else -34.5
            assy.add(m3_clamp, name=f"P_M3_FASTENER_{m3_idx}",
                     loc=cq.Location(cq.Vector(bx, y0, bz)), color=c_steel)
            m3_idx += 1

    # Installed 60 mL syringe envelope
    x_barrel_flange = X_FRONT_BLOCK + 13.75  # Center of 12..15.5 slot
    x_plunger_flange = X_CARRIAGE_ASM + 37.75  # Center of 36..39.5 slot
    plunger_ext = x_barrel_flange - x_plunger_flange  # 76.0 mm
    assy.add(make_syringe_60ml(plunger_ext), name="SYRINGE_60ML",
             loc=cq.Location(cq.Vector(x_barrel_flange, 0.0, Z_SYRINGE_60)), color=c_syringe)

    assy.save(str(OUT_DIR / "pump_assembly.step"))


if __name__ == "__main__":
    main()
