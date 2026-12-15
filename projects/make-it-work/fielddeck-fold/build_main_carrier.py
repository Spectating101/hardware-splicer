"""Build FieldDeck Fold main_carrier through HS's real component_board_pipeline (schematic -> route -> DRC -> fab).

Hardware-accurate rev2 fixes:
- Exact Hirose DF40C-100DS-0.4V(51) / Amphenol 10164227-1001A1RLF 100-pin 0.40 mm footprint (HS_FieldDeck.pretty)
  with 34.00 mm J1/J2 center-to-center spacing per Raspberry Pi CM5 datasheet RP-008180-DS-7 Figure 4.
- Verified CM5 J1 (pins 1..100) and J2 (pins 101..200) pinout:
  * All 6x 5V inputs (J9.77,79,81,83,85,87), GPIO_VREF (J9.78) tied to CM5_3.3V (J9.84,86), all CM5 GND pins.
  * I2S0 audio on GPIO18/19/21 (J9.49/26/25), I2C1 on GPIO2/3 (J9.58/56), SYS_SHDN_INT on GPIO4 (J9.54).
  * Split USB 2.0 buses: external USB-C OTG on J10.5/3 (CM5 USB_P/N) and dedicated RP2040 gamepad on J10.34/36 (USB3-0-DP/DM).
  * Dual MIPI-DSI: DSI0 on J10.15/17,21/23,27/29 (CM5 115..129) and DSI1 on J10.75/77,81/83,87/89 (CM5 175..189).
- True stereo MAX98357A configuration: U4 (Left) ~SD_MODE pulled to 3.3 V; U6 (Right) ~SD_MODE divided to ~1.03 V (0.77-1.40 V).
- Edge-aligned connectors (USB-C, 3.5 mm jack, DSI FPCs, VBAT, speakers) and tight IC decoupling placement.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
sys.path.insert(0, str(REPO / "src"))

from hardware_splicer import component_board_pipeline as cbp
from hardware_splicer.outside_tools_setup import load_tools_env

load_tools_env()


def write_cm5_mezz_lib(sym_path: Path, fp_dir: Path) -> None:
    """Write HS_FieldDeck.kicad_sym and exact Hirose DF40C-100DS-0.4V(51) footprint."""
    fp_dir.mkdir(parents=True, exist_ok=True)
    fp_path = fp_dir / "Hirose_DF40C-100DS-0.4V_2x50_P0.40mm.kicad_mod"

    # Exact Hirose DF40C-100DS-0.4V(51) / Amphenol 10164227-1001A1RLF geometry:
    # 2 rows x 50 pins @ 0.40 mm pitch (X = -9.80 .. +9.80 mm), row centers at Y = -1.54 and +1.54 mm (3.08 mm span).
    # Pad size 0.20 mm (X) x 0.70 mm (Y) -> 0.20 mm pad-to-pad clearance, compatible with 0.10 mm fab rules.
    pad_lines = []
    for row in range(50):
        x = round(-9.80 + row * 0.40, 4)
        p_odd = 2 * row + 1
        p_even = 2 * row + 2
        pad_lines.append(
            f'  (pad "{p_odd}" smd rect (at {x} -1.54) (size 0.20 0.70) (layers "F.Cu" "F.Paste" "F.Mask"))'
        )
        pad_lines.append(
            f'  (pad "{p_even}" smd rect (at {x} 1.54) (size 0.20 0.70) (layers "F.Cu" "F.Paste" "F.Mask"))'
        )

    fp_text = (
        '(footprint "Hirose_DF40C-100DS-0.4V_2x50_P0.40mm" (version 20241209) (generator "hardware_splicer")\n'
        '  (layer "F.Cu")\n'
        '  (descr "Hirose DF40C-100DS-0.4V(51) / Amphenol 10164227-1001A1RLF 100-pin 0.40mm CM5 mezzanine receptacle")\n'
        '  (tags "Hirose DF40C-100DS-0.4V 10164227-1001A1RLF CM5 2x50 0.4mm")\n'
        '  (attr smd)\n'
        '  (fp_text reference "REF**" (at 0 -3.2) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))\n'
        '  (fp_text value "DF40C-100DS-0.4V" (at 0 3.2) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))\n'
        '  (fp_rect (start -11.30 -2.15) (end 11.30 2.15) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab"))\n'
        '  (fp_rect (start -11.55 -2.40) (end 11.55 2.40) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))\n'
        '  (fp_line (start -11.40 -2.25) (end -10.40 -2.25) (stroke (width 0.12) (type solid)) (layer "F.SilkS"))\n'
        '  (fp_line (start -11.40 -2.25) (end -11.40 -1.25) (stroke (width 0.12) (type solid)) (layer "F.SilkS"))\n'
        '  (fp_circle (center -10.80 -1.54) (end -10.60 -1.54) (stroke (width 0.15) (type solid)) (fill solid) (layer "F.SilkS"))\n'
        + "\n".join(pad_lines)
        + "\n)\n"
    )
    fp_path.write_text(fp_text, encoding="utf-8")

    pin_lines = []
    for row in range(50):
        y = round((24.5 - row) * 2.54, 4)
        p_odd = 2 * row + 1
        p_even = 2 * row + 2
        pin_lines.append(
            f'\t\t\t(pin passive line (at -15.24 {y} 0) (length 2.54) '
            f'(name "P{p_odd}" (effects (font (size 1.27 1.27)))) '
            f'(number "{p_odd}" (effects (font (size 1.27 1.27)))))'
        )
        pin_lines.append(
            f'\t\t\t(pin passive line (at 15.24 {y} 180) (length 2.54) '
            f'(name "P{p_even}" (effects (font (size 1.27 1.27)))) '
            f'(number "{p_even}" (effects (font (size 1.27 1.27)))))'
        )
    sym_text = (
        '(kicad_symbol_lib\n'
        '\t(version 20241209)\n'
        '\t(generator "hardware_splicer")\n'
        '\t(generator_version "9.0")\n'
        '\t(symbol "CM5_MEZZ_100P"\n'
        '\t\t(exclude_from_sim no)\n'
        '\t\t(in_bom yes)\n'
        '\t\t(on_board yes)\n'
        '\t\t(property "Reference" "J" (at -12.7 66.04 0) (effects (font (size 1.27 1.27))))\n'
        '\t\t(property "Value" "CM5_MEZZ_100P" (at 12.7 66.04 0) (effects (font (size 1.27 1.27))))\n'
        '\t\t(property "Footprint" "HS_FieldDeck:Hirose_DF40C-100DS-0.4V_2x50_P0.40mm" (at 0 -68.58 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '\t\t(property "Datasheet" "CM5 Datasheet RP-008180-DS-7" (at 0 -71.12 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '\t\t(property "Description" "Hirose DF40C-100DS-0.4V(51) / Amphenol 10164227-1001A1RLF 100-pin 0.4 mm CM5 receptacle" (at 0 -73.66 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '\t\t(symbol "CM5_MEZZ_100P_0_1"\n'
        '\t\t\t(rectangle (start -12.7 64.77) (end 12.7 -64.77) (stroke (width 0.254) (type default)) (fill (type background)))\n'
        '\t\t)\n'
        '\t\t(symbol "CM5_MEZZ_100P_1_1"\n'
        + "\n".join(pin_lines)
        + "\n\t\t)\n\t\t(embedded_fonts no)\n\t)\n)\n"
    )
    sym_path.write_text(sym_text, encoding="utf-8")


def main() -> None:
    mc_dir = ROOT / "design/electrical/main_carrier"
    mc_dir.mkdir(parents=True, exist_ok=True)
    sym_path = mc_dir / "HS_FieldDeck.kicad_sym"
    fp_dir = mc_dir / "HS_FieldDeck.pretty"
    write_cm5_mezz_lib(sym_path, fp_dir)

    # Board outline: [100.0, 100.0, 226.0, 166.0] (126 x 66 mm)
    # Left power zone: X in [100..145], Center CM5 footprint shadow: X in [146..201], Y in [111..151]
    # CM5 mezzanine receptacles J9 & J10 centered at X=173.5, Y=114.0 & Y=148.0 (exact 34.00 mm spacing)
    # Right audio zone: X in [202..226]
    parts = [
        # Power & USB-C (left edge, clear of CM5 shadow)
        {"ref": "J1", "lib_id": "Connector:USB_C_Receptacle_USB2.0_14P", "value": "USB_C_PD",
         "footprint": "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
         "sch_xy": [35.56, 40.64], "pcb_xy": [103.8, 133.0], "pcb_rot": 270, "fields": {"MPN": "USB4105-GF-A", "LCSC": "C2927038"}},
        {"ref": "U1", "lib_id": "Interface_USB:CH224K", "value": "CH224K_PD_SINK",
         "footprint": "Package_SO:SSOP-10-1EP_3.9x4.9mm_P1mm_EP2.1x3.3mm",
         "sch_xy": [76.20, 40.64], "pcb_xy": [114.5, 126.0], "pcb_rot": 0, "fields": {"MPN": "CH224K", "LCSC": "C970725"}},
        {"ref": "U2", "lib_id": "Battery_Management:BQ25895RTW", "value": "BQ25895RTWR",
         "footprint": "Package_DFN_QFN:Texas_RTW_WQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm_ThermalVias",
         "sch_xy": [127.00, 50.80], "pcb_xy": [126.0, 128.0], "pcb_rot": 0, "fields": {"MPN": "BQ25895RTWR", "LCSC": "C80200"}},
        {"ref": "U3", "lib_id": "Regulator_Switching:TPS61089", "value": "TPS61089RNRT",
         "footprint": "Package_DFN_QFN:Texas_VQFN-RNR0011A-11",
         "sch_xy": [177.80, 50.80], "pcb_xy": [140.0, 128.0], "pcb_rot": 0, "fields": {"MPN": "TPS61089RNRT", "LCSC": "C143579"}},
        {"ref": "L1", "lib_id": "Device:L", "value": "1.0uH_6A", "footprint": "Inductor_SMD:L_6.3x6.3_H3",
         "sch_xy": [152.40, 81.28], "pcb_xy": [126.0, 114.0], "fields": {"LCSC": "C167218"}},
        {"ref": "L2", "lib_id": "Device:L", "value": "1.0uH_8A", "footprint": "Inductor_SMD:L_6.3x6.3_H3",
         "sch_xy": [198.12, 81.28], "pcb_xy": [140.0, 114.0], "fields": {"LCSC": "C167218"}},

        # CM5 Mezzanine Receptacles (exact 34.00 mm Y separation)
        {"ref": "J9", "lib_id": "HS_FieldDeck:CM5_MEZZ_100P", "value": "CM5_J1_DF40C_100DS",
         "footprint": "HS_FieldDeck:Hirose_DF40C-100DS-0.4V_2x50_P0.40mm",
         "sch_xy": [304.80, 114.30], "pcb_xy": [173.5, 114.0], "pcb_rot": 0, "fields": {"MPN": "10164227-1001A1RLF", "LCSC": "C6782225"}},
        {"ref": "J10", "lib_id": "HS_FieldDeck:CM5_MEZZ_100P", "value": "CM5_J2_DF40C_100DS",
         "footprint": "HS_FieldDeck:Hirose_DF40C-100DS-0.4V_2x50_P0.40mm",
         "sch_xy": [365.76, 114.30], "pcb_xy": [173.5, 148.0], "pcb_rot": 0, "fields": {"MPN": "10164227-1001A1RLF", "LCSC": "C6782225"}},

        # Stereo Audio (right zone, clear of CM5 shadow, tight decap placement)
        {"ref": "U4", "lib_id": "Audio:MAX98357A", "value": "MAX98357A_L",
         "footprint": "Package_DFN_QFN:TQFN-16-1EP_3x3mm_P0.5mm_EP1.23x1.23mm",
         "sch_xy": [228.60, 40.64], "pcb_xy": [206.0, 113.0], "pcb_rot": 0, "fields": {"MPN": "MAX98357AETE+T", "LCSC": "C910544"}},
        {"ref": "U6", "lib_id": "Audio:MAX98357A", "value": "MAX98357A_R",
         "footprint": "Package_DFN_QFN:TQFN-16-1EP_3x3mm_P0.5mm_EP1.23x1.23mm",
         "sch_xy": [228.60, 86.36], "pcb_xy": [206.0, 128.0], "pcb_rot": 0, "fields": {"MPN": "MAX98357AETE+T", "LCSC": "C910544"}},
        {"ref": "U5", "lib_id": "Audio:PCM5102A", "value": "PCM5102APWR",
         "footprint": "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm",
         "sch_xy": [228.60, 137.16], "pcb_xy": [206.0, 147.0], "pcb_rot": 0, "fields": {"MPN": "PCM5102APWR", "LCSC": "C107671"}},

        # Edge-aligned Connectors
        {"ref": "J2", "lib_id": "Connector_Audio:AudioJack3", "value": "HP_3.5MM",
         "footprint": "Connector_Audio:Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal",
         "sch_xy": [264.16, 137.16], "pcb_xy": [219.5, 148.0], "pcb_rot": 0, "fields": {"MPN": "SJ-3523-SMT-TR", "LCSC": "C95562"}},
        {"ref": "J7", "lib_id": "Connector_Generic:Conn_01x02", "value": "SPK_LEFT",
         "footprint": "Connector_JST:JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal",
         "sch_xy": [264.16, 40.64], "pcb_xy": [221.0, 113.0], "pcb_rot": 90, "fields": {"MPN": "SM02B-SRSS-TB", "LCSC": "C160402"}},
        {"ref": "J8", "lib_id": "Connector_Generic:Conn_01x02", "value": "SPK_RIGHT",
         "footprint": "Connector_JST:JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal",
         "sch_xy": [264.16, 86.36], "pcb_xy": [221.0, 128.0], "pcb_rot": 90, "fields": {"MPN": "SM02B-SRSS-TB", "LCSC": "C160402"}},
        {"ref": "J3", "lib_id": "Connector_Generic:Conn_01x22", "value": "DSI0_BOTTOM",
         "footprint": "Connector_FFC-FPC:Hirose_FH12-22S-0.5SH_1x22-1MP_P0.50mm_Horizontal",
         "sch_xy": [40.64, 142.24], "pcb_xy": [154.0, 161.2], "pcb_rot": 0, "fields": {"MPN": "FH12-22S-0.5SH", "LCSC": "C585350"}},
        {"ref": "J4", "lib_id": "Connector_Generic:Conn_01x22", "value": "DSI1_TOP_HINGE",
         "footprint": "Connector_FFC-FPC:Hirose_FH12-22S-0.5SH_1x22-1MP_P0.50mm_Horizontal",
         "sch_xy": [96.52, 142.24], "pcb_xy": [188.0, 161.2], "pcb_rot": 0, "fields": {"MPN": "FH12-22S-0.5SH", "LCSC": "C585350"}},
        {"ref": "J5", "lib_id": "Connector_Generic:Conn_01x02", "value": "VBAT_1S",
         "footprint": "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical",
         "sch_xy": [127.00, 111.76], "pcb_xy": [116.0, 160.0], "pcb_rot": 0, "fields": {"MPN": "B2B-PH-K", "LCSC": "C131337"}},
        {"ref": "J6", "lib_id": "Connector_Generic:Conn_01x04", "value": "USB_GAMEPAD",
         "footprint": "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal",
         "sch_xy": [162.56, 111.76], "pcb_xy": [134.0, 161.0], "pcb_rot": 0, "fields": {"MPN": "SM04B-SRSS-TB", "LCSC": "C160404"}},

        # 4x M2.5 Corner Mounting Holes
        {"ref": "H1", "lib_id": "Mechanical:MountingHole", "value": "M2.5_MOUNT",
         "footprint": "MountingHole:MountingHole_2.7mm_M2.5", "sch_xy": [35.56, 228.60], "pcb_xy": [104.0, 104.0]},
        {"ref": "H2", "lib_id": "Mechanical:MountingHole", "value": "M2.5_MOUNT",
         "footprint": "MountingHole:MountingHole_2.7mm_M2.5", "sch_xy": [55.88, 228.60], "pcb_xy": [222.0, 104.0]},
        {"ref": "H3", "lib_id": "Mechanical:MountingHole", "value": "M2.5_MOUNT",
         "footprint": "MountingHole:MountingHole_2.7mm_M2.5", "sch_xy": [76.20, 228.60], "pcb_xy": [104.0, 162.0]},
        {"ref": "H4", "lib_id": "Mechanical:MountingHole", "value": "M2.5_MOUNT",
         "footprint": "MountingHole:MountingHole_2.7mm_M2.5", "sch_xy": [96.52, 228.60], "pcb_xy": [222.0, 162.0]},

        # Tightly placed decoupling capacitors & stereo/audio passives (all courtyards verified clear of J2/U5/U2/U3)
        {"ref": "C13", "lib_id": "Device:C", "value": "100nF", "footprint": "Capacitor_SMD:C_0603_1608Metric",
         "sch_xy": [269.24, 228.60], "pcb_xy": [206.0, 107.5], "fields": {"LCSC": "C14663"}},
        {"ref": "C14", "lib_id": "Device:C", "value": "100nF", "footprint": "Capacitor_SMD:C_0603_1608Metric",
         "sch_xy": [269.24, 203.20], "pcb_xy": [206.0, 122.5], "fields": {"LCSC": "C14663"}},
        {"ref": "C10", "lib_id": "Device:C", "value": "2.2uF", "footprint": "Capacitor_SMD:C_0603_1608Metric",
         "sch_xy": [208.28, 228.60], "pcb_xy": [206.0, 141.2], "fields": {"LCSC": "C23630"}},
        {"ref": "C11", "lib_id": "Device:C", "value": "2.2uF", "footprint": "Capacitor_SMD:C_0603_1608Metric",
         "sch_xy": [228.60, 228.60], "pcb_xy": [206.0, 152.8], "fields": {"LCSC": "C23630"}},
        {"ref": "C12", "lib_id": "Device:C", "value": "2.2uF", "footprint": "Capacitor_SMD:C_0603_1608Metric",
         "sch_xy": [248.92, 228.60], "pcb_xy": [211.8, 141.2], "fields": {"LCSC": "C23630"}},

        # Stereo SD_MODE resistors: R15 (10k pull-up for Left U4), R16 (220k) + R17 (100k) divider -> 1.03V Right U6
        {"ref": "R15", "lib_id": "Device:R", "value": "10k", "footprint": "Resistor_SMD:R_0603_1608Metric",
         "sch_xy": [289.56, 203.20], "pcb_xy": [213.5, 118.0], "fields": {"LCSC": "C25804"}},
        {"ref": "R16", "lib_id": "Device:R", "value": "220k", "footprint": "Resistor_SMD:R_0603_1608Metric",
         "sch_xy": [309.88, 203.20], "pcb_xy": [213.5, 126.0], "fields": {"LCSC": "C25812"}},
        {"ref": "R17", "lib_id": "Device:R", "value": "100k", "footprint": "Resistor_SMD:R_0603_1608Metric",
         "sch_xy": [330.20, 203.20], "pcb_xy": [213.5, 131.0], "fields": {"LCSC": "C25803"}},

        # Remaining passives (placed by HS placer around their hinted parent ICs)
        {"ref": "R1", "lib_id": "Device:R", "value": "5.1k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [35.56, 76.20], "fields": {"LCSC": "C23186"}},
        {"ref": "R2", "lib_id": "Device:R", "value": "5.1k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [55.88, 76.20], "fields": {"LCSC": "C23186"}},
        {"ref": "R3", "lib_id": "Device:R", "value": "130R", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [127.00, 152.40], "fields": {"LCSC": "C22789"}},
        {"ref": "R4", "lib_id": "Device:R", "value": "10k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [147.32, 152.40], "fields": {"LCSC": "C25804"}},
        {"ref": "R5", "lib_id": "Device:R", "value": "10k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [167.64, 152.40], "fields": {"LCSC": "C25804"}},
        {"ref": "R6", "lib_id": "Device:R", "value": "4.7k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [127.00, 177.80], "fields": {"LCSC": "C23162"}},
        {"ref": "R7", "lib_id": "Device:R", "value": "4.7k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [147.32, 177.80], "fields": {"LCSC": "C23162"}},
        {"ref": "R8", "lib_id": "Device:R", "value": "100k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [187.96, 177.80], "fields": {"LCSC": "C25803"}},
        {"ref": "R9", "lib_id": "Device:R", "value": "100k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [208.28, 177.80], "fields": {"LCSC": "C25803"}},
        {"ref": "R10", "lib_id": "Device:R", "value": "316k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [228.60, 177.80], "fields": {"LCSC": "C22995"}},
        {"ref": "R11", "lib_id": "Device:R", "value": "100k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [248.92, 177.80], "fields": {"LCSC": "C25803"}},
        {"ref": "R12", "lib_id": "Device:R", "value": "10k", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [269.24, 177.80], "fields": {"LCSC": "C25804"}},
        {"ref": "R13", "lib_id": "Device:R", "value": "470R", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [228.60, 203.20], "pcb_xy": [211.8, 145.5], "fields": {"LCSC": "C23179"}},
        {"ref": "R14", "lib_id": "Device:R", "value": "470R", "footprint": "Resistor_SMD:R_0603_1608Metric", "sch_xy": [248.92, 203.20], "pcb_xy": [211.8, 149.5], "fields": {"LCSC": "C23179"}},

        {"ref": "C1", "lib_id": "Device:C", "value": "22uF", "footprint": "Capacitor_SMD:C_0805_2012Metric", "sch_xy": [127.00, 203.20], "pcb_xy": [120.5, 132.5], "fields": {"LCSC": "C45783"}},
        {"ref": "C2", "lib_id": "Device:C", "value": "47uF", "footprint": "Capacitor_SMD:C_0805_2012Metric", "sch_xy": [147.32, 203.20], "pcb_xy": [140.0, 132.5], "fields": {"LCSC": "C16780"}},
        {"ref": "C3", "lib_id": "Device:C", "value": "10uF", "footprint": "Capacitor_SMD:C_0603_1608Metric", "sch_xy": [167.64, 203.20], "pcb_xy": [126.0, 133.2], "fields": {"LCSC": "C19702"}},
        {"ref": "C4", "lib_id": "Device:C", "value": "4.7uF", "footprint": "Capacitor_SMD:C_0603_1608Metric", "sch_xy": [187.96, 203.20], "pcb_xy": [126.0, 135.8], "fields": {"LCSC": "C19666"}},
        {"ref": "C5", "lib_id": "Device:C", "value": "47nF", "footprint": "Capacitor_SMD:C_0603_1608Metric", "sch_xy": [208.28, 203.20], "fields": {"LCSC": "C1622"}},
        {"ref": "C6", "lib_id": "Device:C", "value": "22uF", "footprint": "Capacitor_SMD:C_0805_2012Metric", "sch_xy": [127.00, 228.60], "pcb_xy": [132.5, 124.5], "fields": {"LCSC": "C45783"}},
        {"ref": "C7", "lib_id": "Device:C", "value": "100nF", "footprint": "Capacitor_SMD:C_0603_1608Metric", "sch_xy": [147.32, 228.60], "fields": {"LCSC": "C14663"}},
        {"ref": "C8", "lib_id": "Device:C", "value": "2.2uF", "footprint": "Capacitor_SMD:C_0603_1608Metric", "sch_xy": [167.64, 228.60], "pcb_xy": [140.0, 135.5], "fields": {"LCSC": "C23630"}},
        {"ref": "C9", "lib_id": "Device:C", "value": "10nF", "footprint": "Capacitor_SMD:C_0603_1608Metric", "sch_xy": [187.96, 228.60], "fields": {"LCSC": "C57112"}},
    ]

    # Exact CM5 J1 (J9: pins 1..100) and J2 (J10: pins 101..200 mapped to 1..100) ground pins per RP-008180-DS-7 Table 4
    cm5_j1_gnd = [f"J9.{p}" for p in (1, 2, 7, 8, 13, 14, 22, 23, 32, 33, 42, 43, 52, 53, 98)]
    cm5_j2_gnd = [f"J10.{p - 100}" for p in (107, 108, 113, 114, 119, 120, 125, 126, 131, 132, 137, 138, 144, 173, 174, 179, 180, 185, 186, 191, 192, 197, 198)]

    nets = {
        "GND": [
            "J1.A1", "J1.A12", "J1.B1", "J1.B12", "J1.S1",
            "U1.11",
            "U2.8", "U2.9", "U2.17", "U2.18", "U2.25",
            "U3.5",
            "U4.3", "U4.11", "U4.15", "U4.17",
            "U6.3", "U6.11", "U6.15", "U6.17",
            "U5.3", "U5.9", "U5.10", "U5.11", "U5.12", "U5.16", "U5.19",
            "J2.S", "J3.1", "J4.1", "J5.2", "J6.4",
            *cm5_j1_gnd,
            *cm5_j2_gnd,
            "R1.2", "R2.2", "R3.2", "R5.2", "R8.2", "R9.2", "R11.2", "R17.2",
            "C1.2", "C2.2", "C3.2", "C4.2", "C6.2", "C8.2", "C9.2", "C11.2", "C12.2", "C13.2", "C14.2",
        ],
        "VBUS_5V": ["J1.A4", "J1.A9", "J1.B4", "J1.B9", "U1.8", "U2.1", "C1.1"],
        "CC1": ["J1.A5", "U1.7", "R1.1"],
        "CC2": ["J1.B5", "U1.6", "R2.1"],
        # Split USB 2.0 buses: USB-C OTG -> CM5 J2 USB_P/N (105/103); RP2040 Gamepad -> CM5 J2 USB3-0-DP/DM (134/136)
        "USB_OTG_DP": ["J1.A6", "J1.B6", "U1.4", "U2.2", "J10.5"],
        "USB_OTG_DM": ["J1.A7", "J1.B7", "U1.5", "U2.3", "J10.3"],
        "USB_GAMEPAD_DP": ["J6.2", "J10.34"],
        "USB_GAMEPAD_DM": ["J6.3", "J10.36"],
        # BQ25895 charger & TPS61089 boost power path
        "BQ_PMID": ["U2.23", "C3.1"],
        "BQ_REGN": ["U2.22", "C4.1", "R4.1"],
        "BQ_TS": ["U2.11", "R4.2", "R5.1"],
        "BQ_ILIM": ["U2.10", "R3.1"],
        "BQ_BTST": ["U2.21", "C5.1"],
        "CHG_SW": ["U2.19", "U2.20", "C5.2", "L1.1"],
        "VBAT": ["U2.13", "U2.14", "J5.1"],
        "VSYS_UNREG": ["U2.15", "U2.16", "L1.2", "C6.1", "U3.9", "U3.7", "L2.1"],
        "BOOST_SW": ["U3.11", "L2.2", "C7.2"],
        "BOOST_BOOT": ["U3.10", "C7.1"],
        "BOOST_VCC": ["U3.2", "C8.1"],
        "BOOST_FSW": ["U3.1", "R8.1"],
        "BOOST_ILIM": ["U3.8", "R9.1"],
        "BOOST_FB": ["U3.3", "R10.2", "R11.1"],
        "BOOST_COMP": ["U3.4", "R12.1"],
        "BOOST_COMP_C": ["R12.2", "C9.1"],
        # All 6 CM5 5V input pins (77, 79, 81, 83, 85, 87)
        "V5_SYS": [
            "U3.6", "R10.1", "C2.1",
            "U4.7", "U4.8", "C13.1",
            "U6.7", "U6.8", "C14.1",
            "J3.3", "J4.3", "J6.1",
            "J9.77", "J9.79", "J9.81", "J9.83", "J9.85", "J9.87",
        ],
        # CM5_3.3V outputs (84, 86) tied to GPIO_VREF (78) per RP-008180-DS-7 Table 4
        "VDD_3V3": [
            "J9.78", "J9.84", "J9.86",
            "U1.1", "U4.2", "U6.2",
            "U5.1", "U5.8", "U5.17", "U5.20",
            "R6.1", "R7.1", "R15.1", "R16.1",
            "J3.2", "J4.2",
        ],
        # Stereo MAX98357A channel selection: Left > 1.4V, Right ~1.03V (0.77-1.40V window)
        "SPK_L_SD": ["R15.2", "U4.4"],
        "SPK_R_SD": ["R16.2", "R17.1", "U6.4"],
        # I2C1 (GPIO2=J9.58, GPIO3=J9.56) & clean shutdown interrupt (GPIO4=J9.54)
        "I2C_SDA": ["U2.6", "R6.2", "J9.58", "J3.4", "J4.4"],
        "I2C_SCL": ["U2.5", "R7.2", "J9.56", "J3.5", "J4.5"],
        "SYS_SHDN_INT": ["U2.7", "J9.54"],
        # CM5 I2S0 (GPIO18=J9.49 BCLK, GPIO19=J9.26 LRCLK, GPIO21=J9.25 DOUT)
        "I2S_BCLK": ["J9.49", "U4.16", "U6.16", "U5.13"],
        "I2S_LRCLK": ["J9.26", "U4.14", "U6.14", "U5.15"],
        "I2S_DIN": ["J9.25", "U4.1", "U6.1", "U5.14"],
        "SPK_L_P": ["U4.9", "J7.1"],
        "SPK_L_N": ["U4.10", "J7.2"],
        "SPK_R_P": ["U6.9", "J8.1"],
        "SPK_R_N": ["U6.10", "J8.2"],
        "PCM_CAPP": ["U5.2", "C10.1"],
        "PCM_CAPM": ["U5.4", "C10.2"],
        "PCM_VNEG": ["U5.5", "C11.1"],
        "PCM_LDOO": ["U5.18", "C12.1"],
        "HP_L_RAW": ["U5.6", "R13.1"],
        "HP_L": ["R13.2", "J2.T"],
        "HP_R_RAW": ["U5.7", "R14.1"],
        "HP_R": ["R14.2", "J2.R"],
        # CM5 J2 MIPI0 (115/117, 121/123, 127/129) -> Bottom DSI0 (J3)
        "DSI0_D0_N": ["J10.15", "J3.11"],
        "DSI0_D0_P": ["J10.17", "J3.10"],
        "DSI0_D1_N": ["J10.21", "J3.13"],
        "DSI0_D1_P": ["J10.23", "J3.12"],
        "DSI0_CK_N": ["J10.27", "J3.9"],
        "DSI0_CK_P": ["J10.29", "J3.8"],
        # CM5 J2 MIPI1 (175/177, 181/183, 187/189) -> Top Hinge DSI1 (J4)
        "DSI1_D0_N": ["J10.75", "J4.11"],
        "DSI1_D0_P": ["J10.77", "J4.10"],
        "DSI1_D1_N": ["J10.81", "J4.13"],
        "DSI1_D1_P": ["J10.83", "J4.12"],
        "DSI1_CK_N": ["J10.87", "J4.9"],
        "DSI1_CK_P": ["J10.89", "J4.8"],
    }

    used_pins = {ep for eps in nets.values() for ep in eps}
    unused = [
        "U1.2", "U1.3", "U1.9", "U1.10",
        "U2.4", "U2.12", "U2.24",
        "U4.5", "U4.6", "U4.12", "U4.13",
        "U6.5", "U6.6", "U6.12", "U6.13",
        *[f"J3.{k}" for k in (6, 7, *range(14, 23))],
        *[f"J4.{k}" for k in (6, 7, *range(14, 23))],
        *[f"J9.{k}" for k in range(1, 101) if f"J9.{k}" not in used_pins],
        *[f"J10.{k}" for k in range(1, 101) if f"J10.{k}" not in used_pins],
    ]

    spec = {
        "name": "main_carrier",
        "title": "FieldDeck Fold CM5 Main Carrier (DF40C-100DS + BQ25895 + TPS61089 + Stereo Audio + Dual DSI)",
        "paper": "A2",
        "revision": "2",
        "symbol_libs": {"HS_FieldDeck": str(sym_path.relative_to(REPO))},
        "footprint_libs": {"HS_FieldDeck": str(fp_dir.relative_to(REPO))},
        "parts": parts,
        "nets": nets,
        "unused": unused,
        "power_flag_nets": ["GND", "VBUS_5V", "VDD_3V3", "VSYS_UNREG"],
        "board": {
            "outline_mm": [100.0, 100.0, 226.0, 166.0],
            "gnd_net": "GND",
            "rules": {
                "clearance": 0.10,
                "track": 0.15,
                "min_track": 0.10,
                "via_d": 0.45,
                "via_drill": 0.20,
                "edge_clearance": 0.30,
                "hole_clearance": 0.15,
            },
            "netclasses": [
                {
                    "name": "Power_FinePitch",
                    "patterns": ["*V5_SYS", "*VBUS_5V", "*VBAT", "*VSYS_UNREG"],
                    "track": 0.25,
                    "clearance": 0.10,
                    "via_d": 0.50,
                    "via_drill": 0.25,
                },
            ],
            "net_currents_a": {
                "VBUS_5V": 2.5,
                "V5_SYS": 2.0,
                "VBAT": 3.0,
            },
            "pours": [
                {"net": "V5_SYS", "layer": "F.Cu", "rect": [138.0, 110.0, 185.0, 118.0]},
                {"net": "VBAT", "layer": "F.Cu", "rect": [114.0, 128.0, 128.0, 160.0]},
            ],
            "placement_hints": {
                "R1": ["J1", "U1"], "R2": ["J1", "U1"], "C1": ["U1", "U2"],
                "C3": ["U2"], "C4": ["U2"], "C5": ["U2"], "C6": ["U2"],
                "R3": ["U2"], "R4": ["U2"], "R5": ["U2"], "R6": ["U2"], "R7": ["U2"],
                "C2": ["U3"], "C7": ["U3"], "C8": ["U3"], "C9": ["U3"],
                "R8": ["U3"], "R9": ["U3"], "R10": ["U3"], "R11": ["U3"], "R12": ["U3"],
            },
        },
    }

    (mc_dir / "design.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    print("Wrote main_carrier/design.json:", len(parts), "parts,", len(nets), "nets")

    design = cbp.design_from_json(spec)
    sch = cbp.schematic_stage(design, mc_dir)
    print("SCHEMATIC:", sch["ok"], "erc=", sch.get("erc"), "problems=", sch.get("problems"))
    assert sch["ok"], sch
    readback = sch.pop("readback")

    pcb = cbp.pcb_stage(design, readback, mc_dir, spec["board"], route_timeout_s=90, route_attempts=2)
    print(
        "PCB:", pcb["ok"],
        "router=", pcb.get("router") or (pcb.get("routing") or {}).get("engine"),
        "format=", pcb.get("kicad_format", "KiCad 9"),
        "drc=", pcb.get("drc"),
        "attempts=", pcb.get("route_attempts"),
    )
    for prob in (pcb.get("problems") or [])[:12]:
        print("  PROB:", prob)

    fab = None
    if pcb["ok"]:
        if pcb.get("kicad_format") == "KiCad 10":
            from hardware_splicer.copper_route import kicad10_cli
            board = Path(pcb["pcb"]).resolve()
            fab = cbp.fab_stage(design, mc_dir, pcb=board, pcb_cli=kicad10_cli(mc_dir, board.parent))
        else:
            fab = cbp.fab_stage(design, mc_dir)
        print("FAB:", fab["ok"], "files=", len(fab.get("files", [])))

    Path("/tmp/mc_pipeline.json").write_text(json.dumps({"schematic": sch, "pcb": pcb, "fab": fab}, indent=2, default=str))


if __name__ == "__main__":
    main()
