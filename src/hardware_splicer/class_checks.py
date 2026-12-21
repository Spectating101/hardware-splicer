"""Rules every generated function check outside heating shares (``tank_checks``, ``actuator_checks``, ``energy_checks``).

A figure the client gave binds the design: a tank asked for at 30-80 % is not met by firmware that works well at 5-15 %.
A figure HS had to fill in binds nobody. A fault the client asked about is either run or listed as not checked.
"""
from __future__ import annotations

import re
from typing import Any

ACTIVE_LOW = ("Inputs read HIGH when active. For one wired the other way (a switch to ground with a pull-up) add its name to "
              "`{at}.active_low`, a list; HS then drives that pin as you wired it.")


def asked(figure: dict[str, Any] | None) -> float | None:
    """The client's own figure, or None when HS or the designer had to choose it."""
    return float(figure["value"]) if figure and figure.get("source") == "request" and figure.get("value") is not None else None


def match_request(declared: float | None, figure: dict[str, Any] | None, at: str, unit: str, tolerance: float) -> list[str]:
    want = asked(figure)
    if want is None or declared is None or abs(declared - want) <= tolerance:
        return []
    return [f"{at}: {declared:g} {unit}, but the client asked for {want:g} {unit} (\"{figure.get('quote')}\")"]


def split_faults(faults: list[dict[str, Any]], runnable: dict[str, set[str]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The faults HS can stage and judge, and the rest as not-checked rows (a fault may give both: a reaction HS cannot
    judge is listed even when the fault itself runs)."""
    run, left = [], []
    for f in faults:
        can = runnable.get(f["trigger"])
        judged = [r for r in f["reactions"] if can and r in can]
        if judged:
            run.append({**f, "reactions": judged})
        for r in f["reactions"]:
            if r not in judged:
                left.append({"kind": "fault", "quote": f["quote"], "why": f"HS does not run or judge this: {f['trigger']} -> {r}"})
    return run, left


def active_low(declared: Any, inputs: dict[str, Any], at: str, fails: list[str]) -> frozenset[str]:
    names = (declared or {}).get("active_low") if isinstance(declared, dict) else None
    if names is None:
        return frozenset()
    if not isinstance(names, list) or any(n not in inputs for n in names):
        fails.append(f"{at}.active_low: a list of input names from {sorted(inputs)}")
        return frozenset()
    return frozenset(names)


def levels(states: dict[str, bool], low: frozenset[str]) -> dict[str, bool]:
    """Each input's pin level from its state, as the design wired it."""
    return {name: (not on if name in low else on) for name, on in states.items()}


def near(request: str, number: str, words: str, gap: int = 24) -> re.Match[str] | None:
    """``number`` (a pattern with the figure in a group named ``v``) next to one of ``words``, in either order and in one
    clause: the first length in a request is often the size of the box, not the stroke."""
    between = r"[^.;,\d]{0," + str(gap) + "}"
    return (re.search(number + between + r"\b(?:" + words + r")\b", request, re.I)
            or re.search(r"\b(?:" + words + r")\b" + between + number, request, re.I))
