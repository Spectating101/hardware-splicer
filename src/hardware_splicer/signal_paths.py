"""Which contact a signal of the simulation is on: from which pin of the controller to which contact of which part, and what else hangs on that wire.

Two things the design writes are put together. The function table says which pin a signal is on and which part it belongs to; the wiring (``connections``,
wiring.csv or the From/To tables of the guide, read by ``board_wiring``) says where the wire from that pin goes. Where the wiring does not name a contact of
that part, ``wire`` is None: then only the pin and the part are known. What the part then switches further on is not followed: HS does not simulate that.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import board_facts as bf, board_wiring as bw, design_papers


def _plain(words: str) -> str:
    return " ".join(re.sub(r"[_\-]+", " ", str(words)).lower().split())


class Paths:
    def __init__(self, design: Path, mj: dict[str, Any], bodies: list[dict[str, Any]]):
        self.bom = [b for b in mj.get("bom") or mj.get("bom_lines") or [] if isinstance(b, dict)]
        self.bodies = [(str(b.get("name")), b.get("bom")) for b in bodies]
        papers = design_papers.load(design)
        self.rows = [r for r in bw.connections_of(mj, papers.texts, papers.wiring) if r.get("from") and r.get("to")]
        self.wiring = bw.Wiring(self.bom, self.rows)
        self.several = isinstance(mj.get("controllers"), dict) and len(mj["controllers"]) > 1

    def _of(self, part: Any) -> list[str]:
        return [n for n, bom in self.bodies if part and bom == part]

    def contact(self, words: str) -> dict[str, Any]:
        """One end of a written wire: the part and pin where HS knows its board, else the body of the model that is called so."""
        said = bw._clean(words)
        out: dict[str, Any] = {"says": said, "part": None, "pin": None, "bodies": []}
        if hit := self.wiring._match(said):
            _, line, entry, rest = hit
            got = bf.pin(entry, rest)
            return {**out, "part": line.get("part_number"), "pin": got[1] if got else None, "bodies": self._of(line.get("part_number"))}
        plain = _plain(said)
        named = [(len(p), n, bom) for n, bom in self.bodies if (p := _plain(n)) and re.match(rf"{re.escape(p)}(?![a-z0-9])", plain)]
        if named:
            _, name, bom = max(named, key=lambda x: x[0])
            return {**out, "part": bom, "bodies": [name]}
        return out

    def _controller(self, pins: list[Any]) -> tuple[Any, dict[str, Any]] | None:
        """The one line of the parts list that has all the pins the signals are bound to."""
        lines = [(line, entry) for line, entry in bw.known(self.bom) if entry.get("form") == "board" and pins and all(self._pin(entry, p) for p in pins)]
        return lines[0] if len(lines) == 1 else None

    @staticmethod
    def _pin(entry: dict[str, Any], pin: Any) -> str | None:
        ways = [f"D{pin}", f"GPIO{pin}", f"IO{pin}"] if isinstance(pin, int) or str(pin).isdigit() else [str(pin)]
        return next((got[1] for w in ways if (got := bf.pin(entry, w, bare=False))), None)

    def of_signals(self, bound: dict[str, Any], kinds: dict[str, str]) -> dict[str, dict[str, Any]]:
        """{signal: {"paths": [...]} or {"paths": [], "no_path": why}}."""
        rows = {n: [{**row, **s} for s in row["sensors"] if isinstance(s, dict)] if isinstance(row.get("sensors"), list) else [row] for n, row in bound.items() if isinstance(row, dict)}
        pins = [r["pin"] for some in rows.values() for r in some if r.get("pin") is not None]
        board = None if self.several else self._controller(pins)
        out: dict[str, dict[str, Any]] = {}
        for name, kind in kinds.items():
            # a sensor of another part than the signal's own is only held at a level there, and says nothing about this signal
            mine = [r for r in rows.get(name, []) if r.get("pin") is not None and r.get("part_number") == bound[name].get("part_number")]
            if self.several:
                out[name] = {"paths": [], "no_path": "the design has several controllers, and HS does not tell their wires apart yet"}
            elif not mine:
                out[name] = {"paths": [], "no_path": "it is bound to no pin of its own"}
            else:
                out[name] = {"paths": [self._path(r, kind, board) for r in mine]}
        return out

    def _path(self, row: dict[str, Any], kind: str, board: tuple[Any, dict[str, Any]] | None) -> dict[str, Any]:
        part = row.get("part_number")
        far = {"says": str(part or ""), "part": part, "pin": None, "bodies": self._of(part)}
        if board is None:
            near, touches, net, written = {"says": f"pin {row['pin']}", "part": None, "pin": str(row["pin"]), "bodies": []}, [], None, False
        else:
            number = board[0].get("part_number")
            pin = self._pin(board[1], row["pin"])
            near = {"says": f"{number} {pin}", "part": number, "pin": pin, "bodies": self._of(number)}
            ends = [(r, self.contact(r["from"]), self.contact(r["to"])) for r in self.rows]
            is_near = lambda e: e["part"] == number and e["pin"] == pin  # noqa: E731
            on = [r for r, a, b in ends if is_near(a) or is_near(b)]
            nets = {r["net"] for r in on if r.get("net")}
            net = next(iter(nets)) if len(nets) == 1 else None
            touches = []
            for r, a, b in ends:
                if r in on or net and r.get("net") == net:
                    touches += [e for e in (a, b) if not is_near(e) and e["part"] != number and not bw._GROUND.match(e["says"]) and bw._rail(e["says"]) is None and e not in touches]
            # the contact that stands for the signal: the one at its own part. A single thing on the wire that HS cannot place is taken for it, and said to be
            own = [e for e in touches if part and e["part"] == part]
            hit = own[0] if own else touches[0] if len(touches) == 1 and touches[0]["part"] is None else None
            written = "named" if own else "the only thing on the wire" if hit else False
            if hit is not None:
                far = {**hit, "part": part, "bodies": hit["bodies"] or far["bodies"]}
                touches = [e for e in touches if e is not hit]
        ends_ = (near, far) if kind in ("output", "report") else (far, near)
        return {"from": ends_[0], "to": ends_[1], "wire": written or None, "low_is_on": bool(row.get("active_low")), **({"net": net} if net else {}), **({"touches": touches} if touches else {})}
