"""Write six broken copies of the heater-panel design, each with one planted fault a test must catch.

    python projects/make-it-work/heater-panel/independent/mutants.py OUTDIR

A suite that passes the committed design and fails all six can tell a working panel from these faults; the same
copies score any test written for this job (HS's own, or one another model wrote from REQUEST.md).
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

DESIGN = Path(__file__).resolve().parent.parent / "design"
INO = "firmware/heater_load_share/heater_load_share.ino"


def _edit(d: Path, rel: str, pairs: list[tuple[str, str]], regex: bool = False) -> None:
    p = d / rel
    s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        n = len(re.findall(old, s)) if regex else s.count(old)
        if n != 1:
            raise SystemExit(f"{d.name}: expected one match for {old[:60]!r} in {rel}, found {n}")
        s = re.sub(old, new, s) if regex else s.replace(old, new)
    p.write_text(s, encoding="utf-8")


def make(out: Path) -> list[Path]:
    made = []

    def copy(name: str) -> Path:
        d = out / name
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(DESIGN, d)
        made.append(d)
        return d

    # 1. the limit is not enforced: an idle heater may start at the limit, and nothing sheds the extra one
    _edit(copy("m1_limit_not_enforced"), INO,
          [(r"(case ST_IDLE:\n\s+if \(stableSense\[i\]\) \{\n(?:\s+//[^\n]*\n)?\s+if \(countReservedSlots\(\) )<",
            r"\1<="), (r"\n  enforceMaxLimit\(now\);\n  scheduleNextHeater", "\n  scheduleNextHeater")], regex=True)
    # 2. a heater paused for the limit goes to the front of the queue: last paused, first resumed
    _edit(copy("m2_lifo_resume"), INO, [("  setHeaterOutput(idx, false, now);\n  enqueueTail(idx);",
                                         "  setHeaterOutput(idx, false, now);\n  enqueueFront(idx);")])
    # 3. a resumed heater that no longer calls is never released: the queue behind it stalls
    _edit(copy("m3_queue_stalls"), INO, [("(now - stateStartMs[i]) >= cfg.resumeTimeoutMs",
                                          "(now - stateStartMs[i]) >= 0xFFFFFFF0UL")])
    # 4. SET MAX is answered but not applied
    _edit(copy("m4_set_max_ignored"), INO, [("      cfg.maxActive = static_cast<uint8_t>(val);\n      saveConfig();",
                                             "      saveConfig();"),
                                            ("      Serial.print(F(\"MAX \"));\n      Serial.println(cfg.maxActive);\n"
                                             "      return;\n    }\n\n    if (strcmp(tok[1], \"RESUME_MS\")",
                                             "      Serial.print(F(\"MAX \"));\n      Serial.println(val);\n"
                                             "      return;\n    }\n\n    if (strcmp(tok[1], \"RESUME_MS\")")])
    # 5. heaters 1 and 2 have each other's current sensor wired
    _swap_sensors(copy("m5_sensors_swapped"))
    # 6. the quote is over the client's NT$150,000
    d = copy("m6_over_budget")
    mj = json.loads((d / "machine.json").read_text(encoding="utf-8"))
    q = mj["quote"]
    q["items"][-1]["amount_ntd"] += 32000
    q["subtotal_ntd"] += 32000
    q["tax_5pct_ntd"] = round(q["subtotal_ntd"] * 0.05)
    q["total_ntd"] = q["subtotal_ntd"] + q["tax_5pct_ntd"]
    (d / "machine.json").write_text(json.dumps(mj, indent=2, ensure_ascii=False), encoding="utf-8")
    return made


def _swap_sensors(d: Path) -> None:
    p = d / "electrical/panel.cir"
    lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
    hit = {}
    for i, line in enumerate(lines):
        w = line.split()
        if w and w[0].upper() in ("XCT1", "XCT2"):
            hit[w[0].upper()] = (i, w)
    if len(hit) != 2:
        raise SystemExit("m5: XCT1 and XCT2 not found in panel.cir")
    (i1, w1), (i2, w2) = hit["XCT1"], hit["XCT2"]
    w1[4], w2[4] = w2[4], w1[4]
    lines[i1], lines[i2] = " ".join(w1) + "\n", " ".join(w2) + "\n"
    p.write_text("".join(lines), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    for d in make(Path(sys.argv[1])):
        print(d)
