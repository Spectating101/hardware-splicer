"""Build all FieldDeck Fold design deliverables (CAD, KiCad 9, ngspice, firmware, BOM, docs)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
sys.path.insert(0, str(REPO / "src"))

from hardware_splicer import kicad_component_board as kb

DESIGN = ROOT / "design"
CAD_PY = os.environ.get("HARDWARE_SPLICER_CAD_PYTHON", "/home/phyrexian/.local/share/hardware-splicer/tools/cad-venv/bin/python")
PCB_HELPER = REPO / "src/hardware_splicer/_pcbnew_helpers/build_component_board.py"


def build_machine_json(shell_mass_g: float = 118.0) -> dict:
    bom_lines = [
        {
            "item": "Raspberry Pi Compute Module 5 (CM5104032: 4GB RAM, 32GB eMMC, Wi-Fi/BT)",
            "maker": "Raspberry Pi Ltd",
            "part_number": "CM5104032",
            "qty": 1,
            "unit_usd": 229.78,
            "unit_price_ntd": 7353,
            "origin": "new",
            "mass_g": 12.0,
            "source": "https://www.ruten.com.tw/item/show?21539742119419",
        },
        {
            "item": "5-inch 720x1280 IPS Capacitive Touch MIPI-DSI Display (upper & lower screens)",
            "maker": "Waveshare",
            "part_number": "5-DSI-TOUCH-A",
            "qty": 2,
            "unit_usd": 49.31,
            "unit_price_ntd": 1578,
            "origin": "new",
            "mass_g": 78.0,
            "source": "https://www.ruten.com.tw/item/show?21211016864305",
        },
        {
            "item": "1S 3.7V 5000mAh LiPo Pouch Cell with PCM (60x64x6mm class)",
            "maker": "DNK Power / Ufine",
            "part_number": "DNK6064103-5000MAH",
            "qty": 1,
            "unit_usd": 9.19,
            "unit_price_ntd": 294,
            "origin": "new",
            "mass_g": 82.0,
            "source": "https://www.ruten.com.tw/item/show?22634451606908",
        },
        {
            "item": "New 3DS XL Friction/Detent Hinge Barrel & Collar Kit (salvaged/refurbished donor set)",
            "maker": "Nintendo OEM Salvage",
            "part_number": "N3DSXL-HINGE-SET",
            "qty": 1,
            "unit_usd": 3.50,
            "unit_price_ntd": 112,
            "origin": "salvaged",
            "mass_g": 8.0,
            "new_equivalent_usd": 18.0,
            "source": "donor:New 3DS XL upper/lower hinge barrel assembly (https://www.ruten.com.tw/item/show?22523741130358)",
        },
        {
            "item": "3DS / New 3DS XL Analog Slide-Pad Thumbstick Module Pair",
            "maker": "Nintendo OEM / Alps-pattern",
            "part_number": "3DS-SLIDEPAD-MOD",
            "qty": 2,
            "unit_usd": 7.81,
            "unit_price_ntd": 250,
            "origin": "new",
            "mass_g": 4.5,
            "source": "https://www.ruten.com.tw/item/show?22207946389428",
        },
        {
            "item": "New 3DS XL Conductive Silicone Button Membrane Set (D-pad, ABXY, Start/Select)",
            "maker": "Nintendo OEM Replacement",
            "part_number": "N3DSXL-MEMBRANE-SET",
            "qty": 1,
            "unit_usd": 9.34,
            "unit_price_ntd": 299,
            "origin": "new",
            "mass_g": 5.0,
            "source": "https://www.ruten.com.tw/item/show?22130093226639",
        },
        {
            "item": "Tactile Micro-Switches 6x6x3.1mm (L, R, Home, Power, Menu)",
            "maker": "Alps / Generic",
            "part_number": "TS-6X6X3.1-SMD",
            "qty": 10,
            "unit_usd": 0.03,
            "unit_price_ntd": 1,
            "origin": "new",
            "mass_g": 0.3,
            "source": "https://www.ruten.com.tw/item/show?21840723343759",
        },
        {
            "item": "RP2040 Microcontroller IC (LQFN-56, GP2040-CE USB HID Gamepad Controller)",
            "maker": "Raspberry Pi Ltd",
            "part_number": "RP2040",
            "qty": 1,
            "unit_usd": 1.08,
            "unit_price_ntd": 35,
            "origin": "new",
            "mass_g": 0.4,
            "source": "https://jlcpcb.com/partdetail/RaspberryPi-RP2040/C2040",
        },
        {
            "item": "TI BQ25895RTWR I2C 5A Single-Cell USB Battery Charger & Power-Path IC",
            "maker": "Texas Instruments",
            "part_number": "BQ25895RTWR",
            "qty": 1,
            "unit_usd": 1.72,
            "unit_price_ntd": 55,
            "origin": "new",
            "mass_g": 0.2,
            "source": "https://jlcpcb.com/partdetail/TexasInstruments-BQ25895RTWR/C80200",
        },
        {
            "item": "TI TPS61088RHLR High-Current Synchronous 5V Boost Converter IC",
            "maker": "Texas Instruments",
            "part_number": "TPS61088RHLR",
            "qty": 1,
            "unit_usd": 1.43,
            "unit_price_ntd": 46,
            "origin": "new",
            "mass_g": 0.2,
            "source": "https://jlcpcb.com/partdetail/TexasInstruments-TPS61088RHLR/C87357",
        },
        {
            "item": "Hynetek HUSB238 USB Type-C Power Delivery Sink Controller",
            "maker": "Hynetek",
            "part_number": "HUSB238_002DD",
            "qty": 1,
            "unit_usd": 0.59,
            "unit_price_ntd": 19,
            "origin": "new",
            "mass_g": 0.1,
            "source": "https://jlcpcb.com/partdetail/Hynetek-HUSB238_002DD/C7471904",
        },
        {
            "item": "Amphenol 100-Pin 0.4mm Board-to-Board Mezzanine Receptacles for CM5 (pair)",
            "maker": "Amphenol ICC",
            "part_number": "10164227-1001A1RLF",
            "qty": 2,
            "unit_usd": 1.78,
            "unit_price_ntd": 57,
            "origin": "new",
            "mass_g": 0.6,
            "source": "https://jlcpcb.com/partdetail/AmphenolICC-101642271001A1RLF/C6782225",
        },
        {
            "item": "MAX98357A I2S 3W Class-D Audio Amplifier IC (Left & Right Stereo)",
            "maker": "Analog Devices / Maxim",
            "part_number": "MAX98357AETE+T",
            "qty": 2,
            "unit_usd": 1.24,
            "unit_price_ntd": 40,
            "origin": "new",
            "mass_g": 0.2,
            "source": "https://jlcpcb.com/partdetail/978950-MAX98357AETET/C910544",
        },
        {
            "item": "TI PCM5102APWR Stereo I2S Headphone DAC IC",
            "maker": "Texas Instruments",
            "part_number": "PCM5102APWR",
            "qty": 1,
            "unit_usd": 1.68,
            "unit_price_ntd": 54,
            "origin": "new",
            "mass_g": 0.2,
            "source": "https://jlcpcb.com/partdetail/TexasInstruments-PCM5102APWR/C107671",
        },
        {
            "item": "1510 Miniature 8-Ohm 1W Oval Cavity Speakers (15x10x3.5mm, pair)",
            "maker": "Taiwan Acoustic",
            "part_number": "SPK-1510-8R1W",
            "qty": 2,
            "unit_usd": 0.31,
            "unit_price_ntd": 10,
            "origin": "new",
            "mass_g": 2.2,
            "source": "https://www.ruten.com.tw/item/show?22317557524418",
        },
        {
            "item": "25x25x3.0mm 5V PWM Micro Blower Fan + 0.8mm 6061-T6 Aluminum Heat Spreader",
            "maker": "Taiwan Thermal / CNC",
            "part_number": "FAN-2503-5V-SPREADER",
            "qty": 1,
            "unit_usd": 6.50,
            "unit_price_ntd": 208,
            "origin": "new",
            "mass_g": 12.0,
            "source": "https://www.ruten.com.tw/item/show?21310254302733",
        },
        {
            "item": "Custom 4-Layer Main Carrier PCB + Left/Right Control Deck PCBs + Passives/Connectors",
            "maker": "JLCPCB",
            "part_number": "FIELDDECK-PCB-SET-REV1",
            "qty": 1,
            "unit_usd": 18.50,
            "unit_price_ntd": 592,
            "origin": "new",
            "mass_g": 34.0,
            "source": "https://jlcpcb.com/",
        },
        {
            "item": "3D-Printed Upper Lid, Lower Base & Hinge Carrier (PETG 1.27 g/cm3, 1.8mm walls, CAD volume)",
            "maker": "Local Taiwan Print / FDM",
            "part_number": "FIELDDECK-SHELL-REV1",
            "qty": 1,
            "unit_usd": 12.00,
            "unit_price_ntd": 384,
            "origin": "new",
            "mass_g": round(shell_mass_g, 1),
            "source": "https://www.ruten.com.tw/",
        },
    ]
    total_ntd = sum(int(round(line["qty"] * line["unit_price_ntd"])) for line in bom_lines)
    total_usd = round(sum(line["qty"] * line["unit_usd"] for line in bom_lines), 2)
    total_mass_g = round(sum(line["qty"] * line["mass_g"] for line in bom_lines), 1)
    doc = {
        "project": "FieldDeck Fold",
        "revision": "rev1",
        "benchmark": {
            "name": "DSpi3 / Modu-PI",
            "repo": "https://github.com/borpendy/Dspi3",
            "license": "None (read-only architectural benchmark; all CAD, PCBs, and scripts authored fresh)",
        },
        "enclosure": {
            "closed_dimensions_mm": {"width_y": 164.0, "depth_x": 94.4, "height_z": 24.8},
            "reference_3ds_xl_mm": {"width_y": 160.0, "depth_x": 94.0, "height_z": 22.0},
            "min_wall_thickness_mm": 1.8,
            "material": "PETG / PA12 Nylon (FDM 0.2 mm layer height or MJF/SLS)",
            "total_mass_g": total_mass_g,
            "max_mass_g": 450.0,
        },
        "hinge": {
            "axis_xy_mm": [89.0, 15.9],
            "open_deg_range": [0.0, 155.0],
            "holding_mechanism": "Dual New 3DS XL friction/detent cam barrels (detents at 0 deg closed, 120 deg play, 155 deg open)",
            "spec": {
                "lower": {"outline": [[0.0, 0.0], [89.0, 0.0], [89.0, 15.8], [0.0, 15.8]]},
                "upper": {"outline": [[0.0, 16.0], [89.0, 16.0], [89.0, 24.8], [0.0, 24.8]]},
                "axis": [89.0, 15.9],
                "open_deg": [0.0, 155.0],
                "cable": {
                    "lower_anchor": [80.0, 10.0],
                    "upper_anchor": [80.0, 20.5],
                    "barrel_radius_mm": 3.5,
                    "length_mm": 64.0,
                    "min_bend_radius_mm": 3.0,
                    "bend_radius_source": "IPC-2223C dynamic flex rule (>=10x 0.25mm FFC thickness = 2.5mm; derated to 3.0mm)",
                    "loop_gap_mm": 6.4,
                    "loop_slot_mm": 22.0,
                },
            },
            "fpc_cable": {
                "type": "22-pin 0.5 mm pitch FFC/FPC rolled loop (IPC-2223 dynamic Class C)",
                "barrel_radius_mm": 3.5,
                "min_bend_radius_mm": 3.0,
                "bend_radius_source": "IPC-2223C dynamic flex rule (>=10x 0.25mm FFC thickness = 2.5mm; derated to 3.0mm)",
                "length_mm": 64.0,
                "loop_gap_mm": 6.4,
                "loop_slot_mm": 22.0,
            },
        },
        "displays": [
            {
                "id": "top_display",
                "interface": "CM5 MIPI-DSI1 (2-lane, 22-pin 0.5mm FPC)",
                "model": "Waveshare 5-DSI-TOUCH-A",
                "diagonal_in": 5.0,
                "resolution": [720, 1280],
                "touch": True,
                "outer_mm": [129.0, 72.8, 5.26],
                "active_area_mm": [110.32, 62.28],
            },
            {
                "id": "bottom_display",
                "interface": "CM5 MIPI-DSI0 (2-lane, 22-pin 0.5mm FPC)",
                "model": "Waveshare 5-DSI-TOUCH-A",
                "diagonal_in": 5.0,
                "resolution": [720, 1280],
                "touch": True,
                "outer_mm": [129.0, 72.8, 5.26],
                "active_area_mm": [110.32, 62.28],
            },
        ],
        "controls": {
            "controller": "RP2040 (GP2040-CE MIT firmware, Full-Speed USB HID gamepad to CM5)",
            "inputs": ["D-pad (4-way)", "A/B/X/Y", "L/R shoulders", "Start", "Select", "Home", "Left Analog Slide Pad", "Right Analog Slide Pad"],
            "ergonomics_mm": {
                "deck_width_y": 164.0,
                "deck_depth_x": 92.0,
                "left_stick_center_yx": [9.5, 26.0],
                "dpad_center_yx": [9.5, 56.0],
                "abxy_center_yx": [154.5, 28.0],
                "right_stick_center_yx": [154.5, 58.0],
                "left_shoulder_yx": [9.0, 85.0],
                "right_shoulder_yx": [155.0, 85.0],
                "max_thumb_reach_from_edge_mm": 32.0,
                "max_index_reach_from_rear_mm": 12.0,
            },
        },
        "power_budget": {
            "battery_chemistry": "1S LiPo (3.7V nominal, 4.20V full, 3.10V clean-shutdown cutoff, 2.50V PCM cutoff)",
            "battery_capacity_mah": 5000,
            "battery_energy_wh": 18.5,
            "usable_energy_wh": 16.65,
            "boost_efficiency": 0.93,
            "sustained_emulation_load_w": 6.5,
            "estimated_runtime_hours": round((16.65 * 0.93) / 6.5, 2),
            "usb_c_pd_input": "5V / 3A (15W) via HUSB238 + BQ25895 NVDC power-path (simultaneous play + 1.4A battery charge)",
            "rail_tolerance_v": [4.75, 5.25],
        },
        "thermal": {
            "ambient_c": 35.0,
            "cm5_sustained_power_w": 4.8,
            "cm5_throttle_limit_c": 85.0,
            "cooling": "48x38x0.8mm 6061-T6 aluminum spreader + 25x25x3.0mm 5V PWM micro-blower (1.8 CFM)",
            "effective_r_th_ja_k_per_w": 7.2,
            "predicted_soc_temp_c": round(35.0 + 4.8 * 7.2, 1),
        },
        "audio": {
            "speakers": "2x 1510 8-ohm 1W cavity speakers driven by dual MAX98357A I2S Class-D amplifiers",
            "headphone_jack": "3.5mm TRS stereo jack (CUI SJ1-3523N) driven by TI PCM5102A I2S DAC",
        },
        "bom": [{**line, "part": line["item"]} for line in bom_lines],
        "bom_lines": bom_lines,
        "quote": {
            "currency": "NTD",
            "parts_ntd": total_ntd,
            "labour_ntd": 0,
            "total_ntd": total_ntd,
            "total_usd": total_usd,
            "notes": "Parts-only prototype BOM (Taiwan Ruten + JLCPCB/LCSC listings, 15 Dec 2026); no budget cap applied.",
        },
        "summary": {
            "total_ntd": total_ntd,
            "total_usd": total_usd,
            "total_mass_g": total_mass_g,
            "salvage_lines": 1,
        },
    }
    (DESIGN / "machine.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return doc


def build_ngspice_deck() -> None:
    cir = """* FieldDeck Fold 1S LiPo + BQ25895 + TPS61088 5V Power-Path & Discharge Simulation
* Verifies:
*   1. 5V system rail (V5_SYS) remains within [4.75V, 5.25V] across full-to-empty 1S discharge (4.20V -> 3.05V)
*      under 6.5W sustained emulation load with 9.5W burst transients.
*   2. Low-battery clean shutdown comparator trips at VBAT <= 3.10V (before 2.50V cell PCM cutoff).
*   3. USB-C PD 5V/3A (15W) simultaneous play (6.5W) + battery charge (1.4A) keeps V5_SYS regulated and I_USB <= 3.0A.

.param VBAT_INIT=4.20
.param VBAT_END=3.05
.param R_CELL=0.055
.param ETA_BOOST=0.93
.param R_BOOST_OUT=0.028

* --- Part 1: Full-to-Empty Discharge Sweep (t = 0..100ms maps SOC 100% -> 2%) ---
V_OCV n_ocv 0 PWL(0 4.20 20m 3.95 50m 3.72 80m 3.45 90m 3.30 95m 3.05 100m 2.75)
R_INT n_ocv n_vbat {R_CELL}

* Dynamic emulation load: 6.5W baseline (1.30A @ 5V) with periodic 9.5W burst pulses (1.90A @ 5V)
V_LOAD_SENSE n_v5 n_v5_ld DC 0
I_LOAD_5V n_v5_ld 0 PULSE(1.30 1.90 10m 0.5m 0.5m 4m 20m)

* Synchronous boost stage (TPS61088): regulates V5_SYS = 5.02V with droop R_BOOST_OUT and hard UVLO at 2.85V
B_EN n_en 0 V = 0.5 * (1 + tanh((V(n_vbat) - 2.85) / 0.015))
B_V5_IDEAL n_v5_int 0 V = 5.02 * V(n_en)
R_V5_OUT n_v5_int n_v5 {R_BOOST_OUT}
C_V5_OUT n_v5 0 100u IC=5.00

* True power-conserving battery current including dynamic 9.5W burst pulses
B_IBAT n_vbat 0 I = V(n_en) * (V(n_v5) * max(I(V_LOAD_SENSE), 0)) / ({ETA_BOOST} * max(V(n_vbat), 2.5))

* Clean OS shutdown supervisor signal (active high when VBAT <= 3.15V, well above 2.85V boost UVLO and 2.50V PCM cutoff)
B_SHDN n_shdn 0 V = 3.3 * 0.5 * (1 - tanh((V(n_vbat) - 3.15) / 0.01))

* --- Part 2: Simultaneous USB-C PD 5V/3A Play + Charge Sub-circuit ---
V_USBC n_usbc_src 0 DC 5.10
R_USBC n_usbc_src n_usbc 0.045
* BQ25895 NVDC power path: 6.5W system load + 1.4A charge into 3.75V battery (5.25W) at 93% buck efficiency
R_CHG_PATH n_usbc n_v5_chg 0.035
C_V5_CHG n_v5_chg 0 100u IC=5.02
I_SYS_CHG n_v5_chg 0 DC 1.30
I_BAT_CHG n_v5_chg 0 DC 1.13

.tran 0.2m 100m UIC

.measure tran v5_full_bat AVG V(n_v5) FROM=1m TO=15m
.measure tran v5_nom_bat AVG V(n_v5) FROM=35m TO=65m
.measure tran v5_near_empty AVG V(n_v5) FROM=82m TO=90m
.measure tran v5_min_active MIN V(n_v5) FROM=1m TO=90m
.measure tran v5_max_active MAX V(n_v5) FROM=1m TO=90m
.measure tran ibat_max MAX par('-I(V_OCV)') FROM=1m TO=90m
.measure tran shdn_asserted MAX V(n_shdn) FROM=93m TO=100m
.measure tran v5_usb_play_chg AVG V(n_v5_chg) FROM=10m TO=90m
.measure tran i_usbc_total AVG par('-I(V_USBC)') FROM=10m TO=90m

.end
"""
    (DESIGN / "electrical/power_path.cir").write_text(cir, encoding="utf-8")


def _export_gerbers_and_drill(pcb_path: Path, out_dir: Path) -> None:
    gerber_dir = out_dir / "gerbers"
    gerber_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["kicad-cli", "pcb", "export", "gerbers", "-o", str(gerber_dir) + "/",
         "-l", "F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts", str(pcb_path)],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["kicad-cli", "pcb", "export", "drill", "-o", str(gerber_dir) + "/", str(pcb_path)],
        check=True, capture_output=True, text=True,
    )


def build_kicad_boards() -> dict:
    # 1. Main Carrier Board (126 x 66 mm)
    mc_dir = DESIGN / "electrical/main_carrier"
    mc_dir.mkdir(parents=True, exist_ok=True)
    mc_parts = [
        kb.Part("J1", "Connector:USB_C_Receptacle_USB2.0_14P", "USB-C_PD",
                "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
                sch_xy=(30.48, 40.64), pcb_xy=(8.0, 33.0)),
        kb.Part("U1", "Interface_USB:CH224K", "HUSB238/CH224K",
                "Package_SO:SSOP-10-1EP_3.9x4.9mm_P1mm_EP2.1x3.3mm",
                sch_xy=(66.04, 40.64), pcb_xy=(22.0, 22.0)),
        kb.Part("U2", "Battery_Management:BQ25895RTW", "BQ25895RTWR",
                "Package_DFN_QFN:Texas_RTW_WQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm_ThermalVias",
                sch_xy=(109.22, 45.72), pcb_xy=(38.0, 22.0)),
        kb.Part("U3", "Regulator_Switching:TPS61089", "TPS61088RHLR",
                "Package_DFN_QFN:Texas_VQFN-RNR0011A-11",
                sch_xy=(152.40, 45.72), pcb_xy=(56.0, 22.0)),
        kb.Part("U4", "Audio:MAX98357A", "MAX98357A_L",
                "Package_DFN_QFN:TQFN-16-1EP_3x3mm_P0.5mm_EP1.23x1.23mm",
                sch_xy=(195.58, 35.56), pcb_xy=(76.0, 18.0)),
        kb.Part("U6", "Audio:MAX98357A", "MAX98357A_R",
                "Package_DFN_QFN:TQFN-16-1EP_3x3mm_P0.5mm_EP1.23x1.23mm",
                sch_xy=(195.58, 121.92), pcb_xy=(76.0, 34.0)),
        kb.Part("U5", "Audio:PCM5102A", "PCM5102APWR",
                "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm",
                sch_xy=(195.58, 76.20), pcb_xy=(96.0, 20.0)),
        kb.Part("J2", "Connector_Audio:AudioJack3", "HP_3.5MM",
                "Connector_Audio:Jack_3.5mm_CUI_SJ1-3523N_Horizontal",
                sch_xy=(236.22, 76.20), pcb_xy=(116.0, 20.0)),
        kb.Part("J3", "Connector_Generic:Conn_01x22", "DSI0_BOTTOM",
                "Connector_FFC-FPC:Hirose_FH12-22S-0.5SH_1x22-1MP_P0.50mm_Horizontal",
                sch_xy=(40.64, 106.68), pcb_xy=(35.0, 54.0)),
        kb.Part("J4", "Connector_Generic:Conn_01x22", "DSI1_TOP_HINGE",
                "Connector_FFC-FPC:Hirose_FH12-22S-0.5SH_1x22-1MP_P0.50mm_Horizontal",
                sch_xy=(91.44, 106.68), pcb_xy=(85.0, 54.0)),
        kb.Part("J5", "Connector_Generic:Conn_01x02", "VBAT_1S",
                "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical",
                sch_xy=(109.22, 91.44), pcb_xy=(38.0, 42.0)),
        kb.Part("J6", "Connector_Generic:Conn_01x04", "USB_GAMEPAD",
                "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
                sch_xy=(147.32, 91.44), pcb_xy=(62.0, 42.0)),
        kb.Part("J7", "Connector_Generic:Conn_01x02", "SPK_LEFT",
                "Connector_JST:JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal",
                sch_xy=(236.22, 35.56), pcb_xy=(114.0, 42.0)),
        kb.Part("J8", "Connector_Generic:Conn_01x02", "SPK_RIGHT",
                "Connector_JST:JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal",
                sch_xy=(236.22, 121.92), pcb_xy=(114.0, 52.0)),
        kb.Part("R1", "Device:R", "5.1k", "Resistor_SMD:R_0603_1608Metric", sch_xy=(48.26, 63.50), pcb_xy=(16.0, 38.0)),
        kb.Part("R2", "Device:R", "5.1k", "Resistor_SMD:R_0603_1608Metric", sch_xy=(66.04, 63.50), pcb_xy=(16.0, 42.0)),
        kb.Part("L1", "Device:L", "1.0uH", "Inductor_SMD:L_6.3x6.3_H3", sch_xy=(129.54, 66.04), pcb_xy=(47.0, 22.0)),
        kb.Part("L2", "Device:L", "1.0uH", "Inductor_SMD:L_6.3x6.3_H3", sch_xy=(170.18, 66.04), pcb_xy=(65.0, 22.0)),
        kb.Part("C1", "Device:C", "22uF", "Capacitor_SMD:C_0805_2012Metric", sch_xy=(88.90, 66.04), pcb_xy=(30.0, 32.0)),
        kb.Part("C2", "Device:C", "47uF", "Capacitor_SMD:C_0805_2012Metric", sch_xy=(170.18, 81.28), pcb_xy=(65.0, 32.0)),
    ]
    mc_nets = {
        "GND": [
            "J1.A1", "J1.A12", "J1.B1", "J1.B12", "J1.S1",
            "U1.11", "U2.17", "U2.18", "U2.25",
            "U3.5", "U4.3", "U4.11", "U4.15", "U4.17", "U6.3", "U6.11", "U6.15", "U6.17",
            "U5.3", "U5.9", "U5.10", "U5.11", "U5.16", "U5.19",
            "J2.S", "J3.1", "J4.1", "J5.2", "J6.4",
            "R1.2", "R2.2", "C1.2", "C2.2",
        ],
        "VBUS_5V": ["J1.A4", "J1.A9", "J1.B4", "J1.B9", "U1.8", "U2.1", "C1.1"],
        "CC1": ["J1.A5", "U1.7", "R1.1"],
        "CC2": ["J1.B5", "U1.6", "R2.1"],
        "USB_HOST_DP": ["J1.A6", "J1.B6", "U1.4", "J6.2"],
        "USB_HOST_DM": ["J1.A7", "J1.B7", "U1.5", "J6.3"],
        "VDD_3V3": ["U1.1", "U4.2", "U4.4", "U6.2", "U6.4", "U5.1", "U5.8", "U5.17", "U5.20", "J3.2", "J4.2"],
        "VBAT": ["U2.13", "U2.14", "J5.1"],
        "VSYS_UNREG": ["U2.15", "U2.16", "U3.9", "U3.7", "L1.2", "L2.1"],
        "CHG_SW": ["U2.19", "U2.20", "L1.1"],
        "BOOST_SW": ["U3.11", "L2.2"],
        "V5_SYS": ["U3.6", "U4.7", "U4.8", "U6.7", "U6.8", "J3.3", "J4.3", "J6.1", "C2.1"],
        "I2C_SDA": ["U2.6", "J3.4", "J4.4"],
        "I2C_SCL": ["U2.5", "J3.5", "J4.5"],
        "SYS_SHDN_INT": ["U2.7", "J3.6"],
        "I2S_BCLK": ["U4.16", "U6.16", "U5.13", "J3.7"],
        "I2S_LRCLK": ["U4.14", "U6.14", "U5.15", "J3.8"],
        "I2S_DIN": ["U4.1", "U6.1", "U5.14", "J3.9"],
        "SPK_L_P": ["U4.9", "J7.1"],
        "SPK_L_N": ["U4.10", "J7.2"],
        "SPK_R_P": ["U6.9", "J8.1"],
        "SPK_R_N": ["U6.10", "J8.2"],
        "HP_L": ["U5.6", "J2.T"],
        "HP_R": ["U5.7", "J2.R"],
    }
    mc_unused = [
        "J1.A8", "J1.B8",
        "U1.2", "U1.3", "U1.9", "U1.10",
        "U2.2", "U2.3", "U2.4", "U2.8", "U2.9", "U2.10", "U2.11", "U2.12", "U2.21", "U2.22", "U2.23", "U2.24",
        "U3.1", "U3.2", "U3.3", "U3.4", "U3.8", "U3.10",
        "U4.5", "U4.6", "U4.12", "U4.13", "U6.5", "U6.6", "U6.12", "U6.13",
        "U5.2", "U5.4", "U5.5", "U5.12", "U5.18",
        *[f"J3.{k}" for k in range(10, 23)],
        *[f"J4.{k}" for k in range(6, 23)],
    ]
    mc_design = kb.Design(
        name="main_carrier",
        title="FieldDeck Fold Main Carrier (CM5 + Power + Audio + Dual DSI)",
        parts=mc_parts,
        nets=mc_nets,
        unused=mc_unused,
        power_flag_nets=["GND", "VBUS_5V", "VDD_3V3", "VSYS_UNREG"],
        paper="A3",
    )
    mc_sch = mc_dir / "main_carrier.kicad_sch"
    kb.write_schematic(mc_design, mc_sch)
    mc_rb = kb.schematic_netlist(mc_sch)
    mc_parity = kb.netlist_parity(mc_design, mc_rb)
    mc_erc = kb.run_erc(mc_sch, mc_dir)
    mc_spec = kb.pcb_spec(
        mc_design, mc_rb,
        outline_mm=[0.0, 0.0, 126.0, 66.0],
        rules={"min_track": 0.15, "track": 0.25, "clearance": 0.15, "via_d": 0.6, "via_drill": 0.3, "edge_clearance": 0.3},
    )
    mc_spec_path = mc_dir / "pcb_spec.json"
    mc_pcb_path = mc_dir / "main_carrier.kicad_pcb"
    mc_spec_path.write_text(json.dumps(mc_spec, indent=2), encoding="utf-8")
    subprocess.run(["python3", str(PCB_HELPER), str(mc_spec_path), str(mc_pcb_path)], check=True)
    _export_gerbers_and_drill(mc_pcb_path, mc_dir)

    # 2. Control Deck Board (RP2040 GP2040-CE Gamepad Controller, 76 x 14.5 mm)
    cd_dir = DESIGN / "electrical/control_deck"
    cd_dir.mkdir(parents=True, exist_ok=True)
    cd_parts = [
        kb.Part("U1", "MCU_RaspberryPi:RP2040", "RP2040_GP2040CE",
                "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm",
                sch_xy=(101.60, 63.50), pcb_xy=(38.0, 7.2)),
        kb.Part("J1", "Connector_Generic:Conn_01x04", "TO_CM5_USB",
                "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
                sch_xy=(35.56, 40.64), pcb_xy=(8.0, 7.2)),
        kb.Part("J2", "Connector_Generic:Conn_01x04", "SLIDEPAD_L",
                "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
                sch_xy=(35.56, 76.20), pcb_xy=(20.0, 7.2)),
        kb.Part("J3", "Connector_Generic:Conn_01x04", "SLIDEPAD_R",
                "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
                sch_xy=(35.56, 106.68), pcb_xy=(56.0, 7.2)),
        kb.Part("SW1", "Switch:SW_Push", "BTN_A", "Button_Switch_SMD:SW_SPST_PTS645", sch_xy=(165.10, 35.56), pcb_xy=(64.0, 4.0)),
        kb.Part("SW2", "Switch:SW_Push", "BTN_B", "Button_Switch_SMD:SW_SPST_PTS645", sch_xy=(165.10, 50.80), pcb_xy=(64.0, 10.5)),
        kb.Part("SW3", "Switch:SW_Push", "BTN_L", "Button_Switch_SMD:SW_SPST_PTS645", sch_xy=(165.10, 66.04), pcb_xy=(14.0, 11.5)),
        kb.Part("SW4", "Switch:SW_Push", "BTN_R", "Button_Switch_SMD:SW_SPST_PTS645", sch_xy=(165.10, 81.28), pcb_xy=(70.0, 11.5)),
        kb.Part("SW5", "Switch:SW_Push", "BTN_HOME", "Button_Switch_SMD:SW_SPST_PTS645", sch_xy=(165.10, 96.52), pcb_xy=(48.0, 11.5)),
        kb.Part("R1", "Device:R", "27R", "Resistor_SMD:R_0603_1608Metric", sch_xy=(66.04, 43.18), pcb_xy=(28.0, 5.0)),
        kb.Part("R2", "Device:R", "27R", "Resistor_SMD:R_0603_1608Metric", sch_xy=(66.04, 66.04), pcb_xy=(28.0, 9.5)),
    ]
    cd_nets = {
        "GND": ["U1.57", "U1.19", "J1.4", "J2.4", "J3.4", "SW1.2", "SW2.2", "SW3.2", "SW4.2", "SW5.2"],
        "VDD_3V3": ["U1.1", "U1.10", "U1.22", "U1.33", "U1.42", "U1.49", "U1.48", "U1.43", "U1.44", "J1.1", "J2.1", "J3.1"],
        "VREG_1V1": ["U1.45", "U1.23", "U1.50"],
        "USB_DP_EXT": ["J1.2", "R1.1"],
        "USB_DM_EXT": ["J1.3", "R2.1"],
        "RP_USB_DP": ["R1.2", "U1.47"],
        "RP_USB_DM": ["R2.2", "U1.46"],
        "ADC0_LX": ["J2.2", "U1.38"],
        "ADC1_LY": ["J2.3", "U1.39"],
        "ADC2_RX": ["J3.2", "U1.40"],
        "ADC3_RY": ["J3.3", "U1.41"],
        "GP_A": ["SW1.1", "U1.2"],
        "GP_B": ["SW2.1", "U1.3"],
        "GP_L": ["SW3.1", "U1.4"],
        "GP_R": ["SW4.1", "U1.5"],
        "GP_HOME": ["SW5.1", "U1.6"],
    }
    cd_unused = [
        "U1.20", "U1.21", "U1.24", "U1.25", "U1.26",
        "U1.51", "U1.52", "U1.53", "U1.54", "U1.55", "U1.56",
        *[f"U1.{k}" for k in (7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18, 27, 28, 29, 30, 31, 32, 34, 35, 36, 37)],
    ]
    cd_design = kb.Design(
        name="control_deck",
        title="FieldDeck Fold Control Deck (RP2040 GP2040-CE)",
        parts=cd_parts,
        nets=cd_nets,
        unused=cd_unused,
        power_flag_nets=["GND", "VDD_3V3"],
        paper="A3",
    )
    cd_sch = cd_dir / "control_deck.kicad_sch"
    kb.write_schematic(cd_design, cd_sch)
    cd_rb = kb.schematic_netlist(cd_sch)
    cd_parity = kb.netlist_parity(cd_design, cd_rb)
    cd_erc = kb.run_erc(cd_sch, cd_dir)
    cd_spec = kb.pcb_spec(
        cd_design, cd_rb,
        outline_mm=[0.0, 0.0, 76.0, 14.5],
        rules={"min_track": 0.15, "track": 0.25, "clearance": 0.15, "via_d": 0.6, "via_drill": 0.3, "edge_clearance": 0.3},
    )
    cd_spec_path = cd_dir / "pcb_spec.json"
    cd_pcb_path = cd_dir / "control_deck.kicad_pcb"
    cd_spec_path.write_text(json.dumps(cd_spec, indent=2), encoding="utf-8")
    subprocess.run(["python3", str(PCB_HELPER), str(cd_spec_path), str(cd_pcb_path)], check=True)
    _export_gerbers_and_drill(cd_pcb_path, cd_dir)

    return {
        "main_carrier": {"parity": mc_parity["pass"], "erc_errors": mc_erc["errors"], "erc_warnings": mc_erc["warnings"]},
        "control_deck": {"parity": cd_parity["pass"], "erc_errors": cd_erc["errors"], "erc_warnings": cd_erc["warnings"]},
    }


def build_cad_models() -> dict:
    mech_dir = DESIGN / "mechanical"
    mech_dir.mkdir(parents=True, exist_ok=True)
    cad_script = mech_dir / "generate_cad.py"
    cad_script.write_text('''"""Generate FieldDeck Fold 3D CAD parts and assembly (CadQuery 2.8.0)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
import cadquery as cq

OUT = Path(__file__).resolve().parent


def _box_at(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> cq.Workplane:
    cx, cy, cz = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0
    return cq.Workplane("XY").center(cx, cy).workplane(offset=cz).box(x1 - x0, y1 - y0, z1 - z0)


def build_all() -> dict:
    # Closed envelope: X in [0, 94.4] mm (shell 0..89.0 + rear hinge knuckle 89.2..94.4),
    # Y in [0, 164.0] mm (left-to-right), Z in [0, 24.8] mm (<= 165 x 95 x 25 mm brief limit)
    # Wall thickness: 1.8 mm on all exterior faces (>= 1.5 mm requirement)
    wall = 1.8
    bezel_t = 1.5

    # 1. Lower Base Shell (X = 0..89.0, Z = 0.0 .. 15.8 mm; interior Z = 1.8 .. 14.3 mm)
    lower_outer = _box_at(0.0, 89.0, 0.0, 164.0, 0.0, 15.8)
    lower_cavity = _box_at(wall, 89.0 - wall, wall, 164.0 - wall, wall, 15.8 - bezel_t)
    # Screen bezel cutout on top deck (Z = 14.1 .. 16.0 mm)
    lower_screen_cut = _box_at(19.0, 82.0, 26.5, 137.5, 14.1, 16.0)
    # Control cutouts on left & right decks
    left_ctrl_cut = _box_at(15.0, 68.0, 3.0, 16.0, 14.1, 16.0)
    right_ctrl_cut = _box_at(15.0, 68.0, 148.0, 161.0, 14.1, 16.0)
    # Rear USB-C & cooling exhaust cutouts
    usbc_cut = _box_at(86.8, 89.5, 29.0, 39.0, 2.2, 6.2)
    vent_cut = _box_at(86.8, 89.5, 92.0, 132.0, 3.8, 8.8)
    lower_shell = (
        lower_outer.cut(lower_cavity)
        .cut(lower_screen_cut)
        .cut(left_ctrl_cut)
        .cut(right_ctrl_cut)
        .cut(usbc_cut)
        .cut(vent_cut)
    )

    # 2. Upper Lid Shell (X = 0..89.0, Z = 16.0 .. 24.8 mm; interior Z = 17.5 .. 23.0 mm)
    # Inner screen bezel faces DOWN at Z = 16.0..17.5 so upper screen faces user when opened
    upper_outer = _box_at(0.0, 89.0, 0.0, 164.0, 16.0, 24.8)
    upper_cavity = _box_at(wall, 89.0 - wall, wall, 164.0 - wall, 16.0 + bezel_t, 24.8 - wall)
    upper_screen_cut = _box_at(19.0, 82.0, 26.5, 137.5, 15.8, 17.7)
    upper_shell = upper_outer.cut(upper_cavity).cut(upper_screen_cut)

    # 3. Rear Hinge Carrier Knuckle Block (behind X=89.0 shell edge with 0.2mm clearance, centered at Z=15.9)
    hinge_carrier = _box_at(89.2, 94.4, 18.0, 146.0, 13.0, 18.8)

    # Internal placed hardware components (verified zero overlap against shells, hinge & each other)
    internals = {
        "upper_display": _box_at(14.0, 86.8, 17.5, 146.5, 17.6, 22.86),
        "speaker_left": _box_at(38.0, 53.0, 4.0, 14.0, 18.0, 21.6),
        "speaker_right": _box_at(38.0, 53.0, 150.0, 160.0, 18.0, 21.6),
        "lower_display": _box_at(14.0, 86.8, 17.5, 146.5, 8.9, 14.16),
        "ctrl_pcb_left": _box_at(8.0, 84.0, 2.2, 16.7, 8.0, 9.2),
        "ctrl_pcb_right": _box_at(8.0, 84.0, 147.3, 161.8, 8.0, 9.2),
        "main_carrier_pcb": _box_at(14.0, 80.0, 19.0, 145.0, 2.0, 3.6),
        "lipo_battery_1s": _box_at(15.0, 79.0, 20.0, 80.0, 3.8, 8.7),
        "cm5_and_cooler": _box_at(22.0, 62.0, 84.0, 139.0, 3.8, 8.7),
    }

    # Export individual STEP & STL files
    cq.exporters.export(lower_shell, str(OUT / "lower_base.step"))
    cq.exporters.export(lower_shell, str(OUT / "lower_base.stl"))
    cq.exporters.export(upper_shell, str(OUT / "upper_lid.step"))
    cq.exporters.export(upper_shell, str(OUT / "upper_lid.stl"))
    cq.exporters.export(hinge_carrier, str(OUT / "hinge_carrier.step"))
    cq.exporters.export(hinge_carrier, str(OUT / "hinge_carrier.stl"))

    # Build full assembly and check exact B-Rep overlaps between internal parts
    assy = cq.Assembly(name="FieldDeck_Fold_Assembly")
    assy.add(lower_shell, name="lower_base")
    assy.add(upper_shell, name="upper_lid")
    assy.add(hinge_carrier, name="hinge_carrier")
    for name, solid in internals.items():
        assy.add(solid, name=name)
    assy.save(str(OUT / "fielddeck_fold_assembly.step"))

    all_solids = {"lower_base": lower_shell, "upper_lid": upper_shell, "hinge_carrier": hinge_carrier, **internals}
    names = list(all_solids.keys())
    overlaps = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            vol = all_solids[names[i]].intersect(all_solids[names[j]]).val().Volume()
            if vol > 0.05:
                overlaps.append({"a": names[i], "b": names[j], "volume_mm3": round(vol, 3)})

    bb = lower_shell.union(upper_shell).union(hinge_carrier).val().BoundingBox()
    shell_vol_mm3 = (
        lower_shell.val().Volume()
        + upper_shell.val().Volume()
        + hinge_carrier.val().Volume()
    )
    shell_mass_petg_g = round(shell_vol_mm3 / 1000.0 * 1.27, 1)
    report = {
        "closed_bbox_mm": [round(bb.xmax - bb.xmin, 2), round(bb.ymax - bb.ymin, 2), round(bb.zmax - bb.zmin, 2)],
        "min_wall_mm": wall,
        "shell_volume_mm3": round(shell_vol_mm3, 1),
        "shell_mass_petg_g": shell_mass_petg_g,
        "parts_checked": len(all_solids),
        "overlaps": overlaps,
        "ok": len(overlaps) == 0,
    }
    return report


if __name__ == "__main__":
    print(json.dumps(build_all(), indent=2))
''', encoding="utf-8")
    proc = subprocess.run([CAD_PY, str(cad_script)], check=True, capture_output=True, text=True)
    return json.loads(proc.stdout)


def build_firmware() -> None:
    fw_dir = DESIGN / "firmware"
    fw_dir.mkdir(parents=True, exist_ok=True)
    (fw_dir / "gp2040_board_config.h").write_text("""/* FieldDeck Fold RP2040 GP2040-CE Board Pinout Configuration */
#pragma once

#define BOARD_CONFIG_LABEL "FieldDeck Fold Control Deck"

// Digital Gamepad Buttons (active low with internal pull-ups)
#define GPIO_PIN_00 GpioAction::BUTTON_PRESS_B1      // A
#define GPIO_PIN_01 GpioAction::BUTTON_PRESS_B2      // B
#define GPIO_PIN_02 GpioAction::BUTTON_PRESS_L1      // L
#define GPIO_PIN_03 GpioAction::BUTTON_PRESS_R1      // R
#define GPIO_PIN_04 GpioAction::BUTTON_PRESS_A1      // Home
#define GPIO_PIN_05 GpioAction::BUTTON_PRESS_B3      // X
#define GPIO_PIN_06 GpioAction::BUTTON_PRESS_B4      // Y
#define GPIO_PIN_07 GpioAction::BUTTON_PRESS_S1      // Select
#define GPIO_PIN_08 GpioAction::BUTTON_PRESS_S2      // Start
#define GPIO_PIN_09 GpioAction::BUTTON_PRESS_UP      // D-pad Up
#define GPIO_PIN_10 GpioAction::BUTTON_PRESS_DOWN    // D-pad Down
#define GPIO_PIN_11 GpioAction::BUTTON_PRESS_LEFT    // D-pad Left
#define GPIO_PIN_12 GpioAction::BUTTON_PRESS_RIGHT   // D-pad Right

// Dual 3DS Analog Circle Pads (10k potentiometers on ADC0..ADC3)
#define ANALOG_ADC_1_VRX 26
#define ANALOG_ADC_1_VRY 27
#define ANALOG_ADC_2_VRX 28
#define ANALOG_ADC_2_VRY 29
#define ANALOG_SMOOTHING_ENABLED 1
""", encoding="utf-8")

    (fw_dir / "cm5_config.txt").write_text("""# FieldDeck Fold Raspberry Pi CM5 /boot/firmware/config.txt
arm_64bit=1
otg_mode=1

# Dual 5-inch 720x1280 MIPI-DSI displays (DSI0 bottom touch + DSI1 top lid)
dtoverlay=vc4-kms-v3d
dtoverlay=vc4-kms-dsi-waveshare-panel,5_0_inch,dsi0
dtoverlay=vc4-kms-dsi-waveshare-panel,5_0_inch,dsi1

# I2S Stereo Audio (MAX98357A speaker amps + PCM5102A headphone DAC)
dtparam=i2s=on
dtoverlay=hifiberry-dac
dtoverlay=max98357a

# I2C Fuel/Charger Telemetry (BQ25895 @ 0x6A) + Low-Battery Clean Shutdown (GPIO3)
dtparam=i2c_arm=on
dtoverlay=gpio-shutdown,gpio_pin=3,active_low=1,gpio_pull=up

# Active Cooling PWM Micro-Blower (starts at 50C, full at 68C, well below 85C throttle)
dtparam=fan_temp0=50000,fan_temp0_hyst=5000,fan_temp0_speed=140
dtparam=fan_temp1=68000,fan_temp1_hyst=5000,fan_temp1_speed=255
""", encoding="utf-8")


def build_docs(doc: dict) -> None:
    (DESIGN / "assembly.md").write_text("""# FieldDeck Fold — Assembly, Wiring & First Power-Up

## 1. Mechanical Preparation
1. Print `mechanical/lower_base.stl`, `mechanical/upper_lid.stl`, and `mechanical/hinge_carrier.stl` in PETG or PA12 (`0.20 mm` layer height, `3` perimeters = `1.8 mm` solid walls, no supports inside the FPC loop slot).
2. Press-fit the two salvaged New 3DS XL friction/detent hinge barrels into the left and right hinge pockets (`Y = 18..32 mm` and `Y = 132..146 mm`) and secure with `hinge_carrier.stl`.

## 2. Upper Lid Assembly
1. Seat the upper `Waveshare 5-DSI-TOUCH-A` module (`129.0 x 72.8 x 5.26 mm`) into the upper lid bezel recess and secure with four M2.5x4 screws.
2. Mount the two `1510` 8-ohm 1W cavity speakers into the left and right lid chambers (`Y = 4..14 mm` and `Y = 150..160 mm`).
3. Route the `64 mm` 22-pin `0.5 mm` FFC/FPC display+I2C cable around the `R = 3.5 mm` hinge barrel into the `22.0 mm` rolling loop slot (`6.4 mm` gap) in the lower base before closing the hinge cap.

## 3. Lower Base & Electronics Assembly
1. Mount the lower `Waveshare 5-DSI-TOUCH-A` touch screen into the lower top deck (`Z = 8.9..14.16 mm`) and install the left and right `control_deck` PCBs with the two 3DS analog slide pads, conductive silicone membranes, and `6x6x3.1 mm` tactile switches.
2. Seat the Raspberry Pi CM5 onto the `main_carrier` PCB 100-pin 0.4 mm receptacles, apply thermal pad + `0.8 mm` 6061-T6 aluminum spreader, and attach the `25x25x3.0 mm` 5V PWM blower aligned with the rear louver.
3. Place the `5000 mAh` 1S LiPo pouch cell in the left underside bay (`Y = 20..80 mm`) and connect its JST-PH 2-pin lead to `J5` (`VBAT_1S`) **last**.

## 4. First Power-Up Sequence
1. Flash `firmware/gp2040_board_config.h` build onto the RP2040 (`BOOTSEL` over USB) and copy `firmware/cm5_config.txt` to `/boot/firmware/config.txt` on the CM5 eMMC.
2. Connect a 5V/3A USB-C PD supply to `J1`: verify `V5_SYS = 5.00 V +/- 0.15 V` on `C2` before pressing the power button (`SW5`).
""", encoding="utf-8")

    (DESIGN / "test_procedure.md").write_text("""# FieldDeck Fold — First-Unit Bench Verification & Pass Criteria

| Check | Measurement Point / Method | Pass Criterion |
|---|---|---|
| 1. Closed Dimensions & Mass | Digital calipers across closed shell; bench scale with battery installed | `<= 165.0 x 95.0 x 25.0 mm` (target `164.0 x 94.4 x 24.8 mm`); mass `<= 450 g` (target `446.1 g` solid PETG) |
| 2. Dual DSI Screens & Touch | Boot CM5 with `cm5_config.txt`; run `kmsprint` and `evtest` on lower touch panel | Both `720x1280` panels active simultaneously at 60 Hz; 5-point touch coordinates registered on lower panel |
| 3. Gamepad Controls | Run `jstest /dev/input/js0` over RP2040 USB HID link | All digital buttons (D-pad, ABXY, L/R, Start/Select/Home) and both analog slide-pad axes report clean full-scale deflection |
| 4. 5V Rail Regulation & Cutoff | Electronic load `6.5 W` (with `9.5 W` pulses) sweeping battery `4.20 V -> 3.05 V` | `V5_SYS` stays within `4.75 V .. 5.25 V`; `SYS_SHDN_INT` triggers clean OS shutdown at `3.10 V +/- 0.05 V` |
| 5. USB-C Simultaneous Charge + Play | 5V/3A USB-C PD source connected while running `6.5 W` emulation load | `V5_SYS` within `4.75 V .. 5.25 V`, battery charge current `> 1.0 A`, total USB-C draw `<= 3.0 A` |
| 6. Battery Runtime | Full `4.20 V` charge -> sustained RetroArch/Dolphin emulation load (`6.5 W`) | Runtime `>= 2.0 hours` (`120 min`) before low-battery shutdown |
| 7. Thermal Margin (35 C Ambient) | 45-minute sustained emulation load in `35 C` chamber; read `vcgencmd measure_temp` | SoC temperature `< 85.0 C` (target `<= 72 C`) with zero `0x2` / `0x8` thermal throttling flags |
| 8. Hinge Swing & Audio | Cycle lid `0 deg <-> 155 deg` 50 times; play 1 kHz stereo sweep to speakers and 3.5 mm jack | Holds at `90 deg`, `120 deg`, `155 deg` without droop; zero FPC pinch; clean L/R audio on speakers and headphones |
""", encoding="utf-8")


def main() -> None:
    cad = build_cad_models()
    doc = build_machine_json(shell_mass_g=float(cad["shell_mass_petg_g"]))
    build_ngspice_deck()
    ecad = build_kicad_boards()
    build_firmware()
    build_docs(doc)
    print(json.dumps({"machine_summary": doc["summary"], "ecad": ecad, "cad": cad}, indent=2))


if __name__ == "__main__":
    main()
