"""The common parts of KiCad's 3D library as small files a browser can put on a board by itself, for the page that opens a board without a server.

KiCad draws them (``kicad-cli``), so each stands as KiCad puts it: in metres, y up, on its footprint's own zero. The library is CC-BY-SA 4.0 with KiCad's
exception for use in designs (https://www.kicad.org/libraries/license/); as files of their own these stay under it, and CREDITS.txt goes with them.

    PYTHONPATH=src python -m hardware_splicer.shape_files [OUT] [--common]        without OUT: where HS's own pages take them from
"""
from __future__ import annotations

import copy
import gzip
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

from . import part_shapes

CREDITS = f"""These shapes are made from the 3D models of the KiCad libraries, release {part_shapes.RELEASE},
https://gitlab.com/kicad/libraries/kicad-packages3D, by the KiCad library contributors.
Licence: CC-BY-SA 4.0 with KiCad's design exception, https://www.kicad.org/libraries/license/
Changed: turned from STEP into glTF binary, one file for each shape, compressed.
"""
GAP, ROW = 120.0, 16  # mm between two shapes on the sheet KiCad draws them on
LIFT = 1.53  # mm: how high KiCad 9 sets a part on that sheet's 1.6 mm plate, whose copper and lacquer it takes off


def kept() -> Path:
    """Where they lie for HS's own pages: beside the models they are made from."""
    return part_shapes.folder().parent / "board-shapes"


def common() -> list[str]:
    """Names of what stands on most boards; a name the library does not have is left out."""
    chip = {"0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012", "1206": "3216", "1210": "3225", "1812": "4532", "2010": "5025", "2512": "6332"}
    out = [f"{lib}/{k}_{a}_{m}Metric" for lib, k in (("Resistor_SMD", "R"), ("Capacitor_SMD", "C"), ("Inductor_SMD", "L"), ("LED_SMD", "LED")) for a, m in chip.items()]
    out += [f"Diode_SMD/D_{n}" for n in ("SOD-123", "SOD-123F", "SOD-323", "SOD-523", "SOD-882", "SOD-923", "SMA", "SMB", "SMC", "MiniMELF")]
    out += [f"Package_TO_SOT_SMD/{n}" for n in ("SOT-23", "SOT-23-3", "SOT-23-5", "SOT-23-6", "SOT-23-8", "SOT-223-3_TabPin2", "SOT-223", "SOT-89-3", "SOT-143", "SOT-323_SC-70", "SOT-353_SC-70-5", "SOT-363_SC-70-6", "SOT-553", "SOT-563", "TSOT-23-5", "TSOT-23-6", "TO-252-2", "TO-263-2")]
    out += [f"Package_SO/{n}" for n in ("SOIC-8_3.9x4.9mm_P1.27mm", "SOIC-14_3.9x8.7mm_P1.27mm", "SOIC-16_3.9x9.9mm_P1.27mm", "SOIC-16W_7.5x10.3mm_P1.27mm", "SOIC-18W_7.5x11.6mm_P1.27mm", "SOIC-20W_7.5x12.8mm_P1.27mm", "SOIC-28W_7.5x17.9mm_P1.27mm",
            "SOIC-8_5.23x5.23mm_P1.27mm", "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm", "TSSOP-8_4.4x3mm_P0.65mm", "TSSOP-14_4.4x5mm_P0.65mm", "TSSOP-16_4.4x5mm_P0.65mm", "TSSOP-20_4.4x6.5mm_P0.65mm", "TSSOP-24_4.4x7.8mm_P0.65mm", "TSSOP-28_4.4x9.7mm_P0.65mm",
            "SSOP-20_5.3x7.2mm_P0.65mm", "SSOP-28_5.3x10.2mm_P0.65mm", "SSOP-16_5.3x6.2mm_P0.65mm", "MSOP-8_3x3mm_P0.65mm", "MSOP-10_3x3mm_P0.5mm", "VSSOP-8_3x3mm_P0.65mm", "VSSOP-10_3x3mm_P0.5mm")]
    out += [f"Package_QFP/{n}" for n in ("LQFP-32_7x7mm_P0.8mm", "LQFP-44_10x10mm_P0.8mm", "LQFP-48_7x7mm_P0.5mm", "LQFP-64_10x10mm_P0.5mm", "LQFP-80_12x12mm_P0.5mm", "LQFP-100_14x14mm_P0.5mm", "LQFP-144_20x20mm_P0.5mm", "TQFP-32_7x7mm_P0.8mm", "TQFP-44_10x10mm_P0.8mm", "TQFP-64_10x10mm_P0.5mm", "TQFP-100_14x14mm_P0.5mm")]
    out += [f"Package_DFN_QFN/{n}" for n in ("QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm", "QFN-16-1EP_4x4mm_P0.65mm_EP2.1x2.1mm", "QFN-20-1EP_4x4mm_P0.5mm_EP2.5x2.5mm", "QFN-24-1EP_4x4mm_P0.5mm_EP2.6x2.6mm", "QFN-28-1EP_5x5mm_P0.5mm_EP3.35x3.35mm", "QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm",
            "QFN-48-1EP_7x7mm_P0.5mm_EP5.6x5.6mm", "QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm", "QFN-64-1EP_9x9mm_P0.5mm_EP7.15x7.15mm", "DFN-8-1EP_3x3mm_P0.65mm_EP1.55x2.4mm", "DFN-6-1EP_2x2mm_P0.65mm_EP1x1.6mm", "WSON-8-1EP_6x5mm_P1.27mm_EP3.4x4.3mm")]
    out += [f"Package_DIP/DIP-{n}_W7.62mm{s}" for n in (4, 6, 8, 14, 16, 18, 20, 28) for s in ("", "_Socket")] + [f"Package_DIP/DIP-{n}_W15.24mm" for n in (24, 28, 40)]
    out += [f"Connector_Pin{k}_2.54mm/Pin{k}_{r}x{n:02d}_P2.54mm_{v}" for k in ("Header", "Socket") for r in (1, 2) for n in (*range(1, 11), 12, 13, 15, 16, 19, 20) for v in ("Vertical", "Horizontal")]
    out += [f"Connector_JST/JST_{n}" for c in (2, 3, 4, 5, 6) for n in (f"PH_B{c}B-PH-K_1x{c:02d}_P2.00mm_Vertical", f"PH_S{c}B-PH-K_1x{c:02d}_P2.00mm_Horizontal", f"PH_S{c}B-PH-SM4-TB_1x{c:02d}-1MP_P2.00mm_Horizontal", f"XH_B{c}B-XH-A_1x{c:02d}_P2.50mm_Vertical", f"SH_SM{c:02d}B-SRSS-TB_1x{c:02d}-1MP_P1.00mm_Horizontal", f"SH_BM{c:02d}B-SRSS-TB_1x{c:02d}-1MP_P1.00mm_Vertical")]
    out += [f"Connector_USB/{n}" for n in ("USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", "USB_C_Receptacle_HRO_TYPE-C-31-M-12", "USB_C_Receptacle_Palconn_UTC16-G", "USB_Micro-B_Molex-105017-0001", "USB_Mini-B_Lumberg_2486_01_Horizontal", "USB_B_OST_USB-B1HSxx_Horizontal", "USB_A_Molex_105057_Vertical")]
    out += [f"Capacitor_SMD/CP_Elec_{n}" for n in ("4x5.4", "5x5.4", "6.3x5.4", "6.3x7.7", "8x10", "10x10")] + [f"Crystal/{n}" for n in ("Crystal_SMD_3225-4Pin_3.2x2.5mm", "Crystal_SMD_2016-4Pin_2.0x1.6mm", "Crystal_SMD_5032-2Pin_5.0x3.2mm", "Crystal_HC49-4H_Vertical", "Crystal_HC49-U_Vertical")]
    out += [f"Capacitor_THT/{n}" for n in ("CP_Radial_D5.0mm_P2.50mm", "CP_Radial_D6.3mm_P2.50mm", "CP_Radial_D8.0mm_P3.50mm", "CP_Radial_D10.0mm_P5.00mm", "C_Disc_D5.0mm_W2.5mm_P5.00mm", "C_Disc_D3.0mm_W1.6mm_P2.50mm")]
    out += ["Resistor_THT/R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal", "Resistor_THT/R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal", "Diode_THT/D_DO-35_SOD27_P7.62mm_Horizontal", "Diode_THT/D_DO-41_SOD81_P10.16mm_Horizontal", "LED_THT/LED_D3.0mm", "LED_THT/LED_D5.0mm",
            "Package_TO_SOT_THT/TO-92_Inline", "Package_TO_SOT_THT/TO-220-3_Vertical", "Package_TO_SOT_THT/TO-220-3_Horizontal_TabDown", "Button_Switch_THT/SW_PUSH_6mm", "Button_Switch_SMD/SW_SPST_PTS645", "RF_Module/ESP32-WROOM-32", "RF_Module/ESP32-S3-WROOM-1", "RF_Module/ESP32-C3-WROOM-02", "RF_Module/ESP-12E",
            "LED_SMD/LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm", "TerminalBlock_Phoenix/TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal", "TerminalBlock_Phoenix/TerminalBlock_Phoenix_MKDS-1,5-3_1x03_P5.00mm_Horizontal"]
    return list(dict.fromkeys(out))


def _sheet(names: list[str]) -> str:
    """A board that carries each shape once, unmoved and unturned."""
    side = GAP * ROW
    parts = [f'(footprint "x:S{i}" (layer "F.Cu") (at {GAP * (i % ROW + 0.5):.1f} {GAP * (i // ROW + 0.5):.1f}) (property "Reference" "S{i}" (at 0 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.1)))) '
             f'(model "${{KICAD9_3DMODEL_DIR}}/{n.replace("/", ".3dshapes/")}.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0))))' for i, n in enumerate(names)]
    return ('(kicad_pcb (version 20241229) (generator "hs") (general (thickness 1.6)) (paper "A0") (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (5 "F.SilkS" user) (25 "Edge.Cuts" user)) '
            f'(gr_rect (start 0 0) (end {side} {GAP * (len(names) // ROW + 1)}) (stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts")) ' + " ".join(parts) + ")")


def cut(glb: bytes, node: int, move: tuple[float, float, float]) -> bytes:
    """One body of a GLB, with all that is drawn of it, as a GLB of its own, moved by ``move``."""
    size = struct.unpack_from("<I", glb, 12)[0]
    doc, blob = json.loads(glb[20:20 + size]), glb[28 + size:]
    up = {c: i for i, n in enumerate(doc["nodes"]) for c in n.get("children", [])}
    out: dict[str, Any] = {"asset": {"version": "2.0", "generator": "hardware_splicer"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"translation": list(move), "children": [1]}], "meshes": [], "materials": [], "accessors": [], "bufferViews": []}
    data, seen = bytearray(), {"accessors": {}, "materials": {}, "meshes": {}}

    def accessor(i: int) -> int:
        if i not in seen["accessors"]:
            a = copy.deepcopy(doc["accessors"][i])
            v = doc["bufferViews"][a["bufferView"]]
            wide = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}[a["componentType"]] * {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
            step, start = v.get("byteStride") or wide, v.get("byteOffset", 0) + a.get("byteOffset", 0)
            data.extend(b"\0" * (-len(data) % 4))
            at = len(data)
            for k in range(a["count"]) if step != wide else (None,):
                data.extend(blob[start:start + wide * a["count"]] if k is None else blob[start + k * step:start + k * step + wide])
            out["bufferViews"].append({"buffer": 0, "byteOffset": at, "byteLength": len(data) - at})
            a.update(bufferView=len(out["bufferViews"]) - 1)
            a.pop("byteOffset", None)
            out["accessors"].append(a)
            seen["accessors"][i] = len(out["accessors"]) - 1
        return seen["accessors"][i]

    def mesh(i: int) -> int:
        if i not in seen["meshes"]:
            rows = []
            for p in doc["meshes"][i]["primitives"]:
                if p.get("mode", 4) != 4:
                    continue
                new = {"attributes": {k: accessor(v) for k, v in p["attributes"].items() if k in ("POSITION", "NORMAL")}, **({"indices": accessor(p["indices"])} if "indices" in p else {})}
                if "material" in p:
                    if p["material"] not in seen["materials"]:
                        m = doc["materials"][p["material"]]
                        out["materials"].append({k: v for k, v in m.items() if k in ("pbrMetallicRoughness", "alphaMode", "doubleSided")})
                        seen["materials"][p["material"]] = len(out["materials"]) - 1
                    new["material"] = seen["materials"][p["material"]]
                rows.append(new)
            out["meshes"].append({"primitives": rows})
            seen["meshes"][i] = len(out["meshes"]) - 1
        return seen["meshes"][i]

    def walk(i: int) -> int:
        n = doc["nodes"][i]
        here = len(out["nodes"])
        out["nodes"].append({k: n[k] for k in ("matrix", "translation", "rotation", "scale") if k in n})
        if "mesh" in n:
            out["nodes"][here]["mesh"] = mesh(n["mesh"])
        kids = [walk(c) for c in n.get("children", [])]
        if kids:
            out["nodes"][here]["children"] = kids
        return here

    chain, at = [], up.get(node)
    while at is not None:  # what stands over it turns and scales it too
        chain.append({k: doc["nodes"][at][k] for k in ("matrix", "translation", "rotation", "scale") if k in doc["nodes"][at]})
        at = up.get(at)
    for over in reversed(chain):
        out["nodes"].append({**over, "children": [len(out["nodes"]) + 1]})
    walk(node)
    out["buffers"] = [{"byteLength": len(data)}]
    said = json.dumps({k: v for k, v in out.items() if v}, separators=(",", ":")).encode()
    said += b" " * (-len(said) % 4)
    data.extend(b"\0" * (-len(data) % 4))
    return b"glTF" + struct.pack("<II", 2, 28 + len(said) + len(data)) + struct.pack("<I", len(said)) + b"JSON" + said + struct.pack("<I", len(data)) + b"BIN\0" + bytes(data)


def make(out: Path, names: list[str], most: int = 90_000) -> dict[str, int]:
    """Write ``LIB/NAME.glb.gz`` for each shape that is here, an ``index.json`` {name: bytes}, and the credits. One larger than ``most`` bytes is left out: a page has to load it."""
    from . import model3d

    folder = part_shapes.folder()
    names = [n for n in names if (folder / f"{n.replace('/', '.3dshapes/')}.step").is_file()]
    index: dict[str, int] = {}
    for at in range(0, len(names), 64):
        some = names[at:at + 64]
        glb = model3d.generate_glb(_sheet(some), timeout_s=600, max_bytes=400_000_000, flags=("--force", "--subst-models"), variables={"KICAD9_3DMODEL_DIR": str(folder)})
        size = struct.unpack_from("<I", glb, 12)[0]
        nodes = json.loads(glb[20:20 + size])["nodes"]
        for i, node in enumerate(nodes):
            if m := re.fullmatch(r"S(\d+)", str(node.get("name") or "")):
                k = int(m[1])
                data = gzip.compress(cut(glb, i, (-GAP * (k % ROW + 0.5) / 1000, -LIFT / 1000, -GAP * (k // ROW + 0.5) / 1000)), 9, mtime=0)
                if len(data) <= most:
                    to = out / f"{some[k]}.glb.gz"
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(data)
                    index[some[k]] = len(data)
    (out / "index.json").write_text(json.dumps(dict(sorted(index.items()))), encoding="utf-8")
    (out / "CREDITS.txt").write_text(CREDITS, encoding="utf-8")
    return index


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    folder = part_shapes.folder()
    names = [f"{p.parent.name.removesuffix('.3dshapes')}/{p.stem}" for p in sorted(folder.glob("*.3dshapes/*.step"))]
    if "--common" in args:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=4) as pool:
            got = list(pool.map(lambda n: part_shapes._fetch(f"{n.replace('/', '.3dshapes/')}.step", folder / f"{n.replace('/', '.3dshapes/')}.step"), common()))
        print(f"{sum(got)} of {len(got)} common shapes are here")
        names = list(dict.fromkeys([*names, *(n for n, ok in zip(common(), got) if ok)]))
    index = make(next((Path(a) for a in args if not a.startswith("--")), kept()), names)
    print(f"{len(index)} shapes, {sum(index.values()) / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
