"""One run of a rule's test, laid out to be argued about: what HS did to the machine, what the machine did, what was asked by when.

``behaviour_checks`` says a rule failed. A designer who wants to mend it, or who thinks the test is wrong, needs the moments
beside each other. ``runs_of`` plays one rule and gives them, from the same runs the verdict rests on.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import behaviour_checks as bc

SAME_MOMENT_S = 0.03   # a contact that bounces is one press
MOST_CHANGES = 8


def _done(sc: dict[str, Any], signals: dict[str, Any]) -> list[dict[str, Any]]:
    """The script in words, a bouncing contact as one change."""
    moments: list[tuple[float, dict[str, Any]]] = []
    for t, what in sorted(sc.get("script") or [], key=lambda e: e[0]):
        if moments and t - moments[-1][0] <= SAME_MOMENT_S and set(what) == {"events"} == set(moments[-1][1]) and set(what["events"]) == set(moments[-1][1]["events"]):
            moments[-1] = (moments[-1][0], {"events": what["events"]})
            continue
        moments.append((t, {k: dict(v) if isinstance(v, dict) else v for k, v in what.items()}))
    out, down = [], {}
    for t, what in moments:
        said = []
        for name, on in (what.get("events") or {}).items():
            plain = name.replace("_", " ")
            if on == down.get(name, False) and t > 0:
                continue
            if t <= 0 and not on:
                continue
            down[name] = on
            said.append(f"{plain} {'pressed' if on else 'let go'}" if (signals.get(name) or {}).get("momentary") else f"{plain}: {'yes' if on else 'no'}")
        said += [f"{n.replace('_', ' ')} set to {v:.4g}" for n, v in (what.get("set") or {}).items()]
        said += [f"keys {'down' if on else 'up'}: {n}" for n, on in (what.get("keys") or {}).items()]
        said += [f"the {str(what[k]).replace('_', ' ')} {w}" for k, w in (("lose", "sensor cut off"), ("kill", "stops working")) if what.get(k)]
        if said:
            out.append({"t": round(t, 3), "what": ", ".join(said)})
    return out


def _changes(seen: bc.Seen, name: str) -> list[dict[str, Any]]:
    """When an output, a report or an event went on and off, as its load feels it."""
    out, last = [], None
    for i, t in enumerate(seen.t):
        now = seen.true({"signal": name, "op": "on"}, i)
        if now != last and (last is not None or now):
            out.append({"t": round(t, 3), "what": f"{name.replace('_', ' ')} {'on' if now else 'off'}"})
        last = now
    return out[:MOST_CHANGES] + ([{"t": out[MOST_CHANGES]["t"], "what": f"{name.replace('_', ' ')} goes on changing ({len(out)} times in all)"}] if len(out) > MOST_CHANGES else [])


def _asked(sc: dict[str, Any], seen: bc.Seen, signals: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for c in sc.get("checks") or []:
        cond = c.get("cond")
        said = bc._say(cond, signals) if cond else c["do"]
        if c["do"] == "becomes":
            came = seen.first(cond, c["after"], seen.t[-1] if seen.t else c["by"])
            row = {"asked": f"{said} between {c['after']:.2f} s and {c['by']:.2f} s", "seen": "never in this run" if came is None else f"{came:.2f} s"}
            if came is not None and came > c["by"]:
                row["late_s"] = round(came - c["by"], 3)
            row["ok"] = came is not None and came <= c["by"] + 1e-9
        elif c["do"] == "stays":
            row = {"asked": f"{said} goes on for {c['for']:g} s" + (f" from {c['from']:.2f} s" if c.get("from") is not None else " once it is so")}
        elif c["do"] in ("not", "not_yet"):
            came = seen.first(cond, c["from"], c["to"]) if c["to"] > c["from"] else None
            row = {"asked": f"not {said} between {c['from']:.2f} s and {c['to']:.2f} s", "seen": "it was not" if came is None else f"it was, at {came:.2f} s", "ok": came is None}
        elif c["do"] == "is":
            row = {"asked": f"{said} still so at {c['at']:.2f} s"}
        elif c["do"] == "times":
            n = len(seen.spells(cond, c["from"], c["to"], 0.04))
            row = {"asked": f"{said} {c['n']} times between {c['from']:.2f} s and {c['to']:.2f} s", "seen": f"{n} times", "ok": n == c["n"]}
        elif c["do"] == "finally":
            row = {"asked": f"{said} after number {c['n']}"}
        else:
            continue
        if c.get("setup"):
            row["only_to_get_ready"] = True
        out.append(row)
    return out


def _signals(rule: dict[str, Any]) -> list[str]:
    names = [a["signal"] for k in ("when", "then", "cond", "until", "finally") for a in bc.atoms(rule.get(k))]
    names += [str(rule[k]) for k in ("signal", "event", "output") if rule.get(k)] + [str(e) for e in rule.get("events") or []]
    return list(dict.fromkeys(names))


def where(rule: dict[str, Any], mj: dict[str, Any]) -> str:
    """The sketch, and the pins of what the rule asks to change."""
    bound = (((mj.get("function") or {}).get("behaviour") or {}).get("signals") or {}) if isinstance(mj.get("function"), dict) else {}
    pins = [f"{n} on pin {row['pin']}" for n in _signals(rule) if isinstance(row := bound.get(n), dict) and row.get("pin") is not None]
    boards = mj.get("controllers") if isinstance(mj.get("controllers"), dict) else {"": mj.get("controller")}
    sketches = [str(c["sketch"]) for c in boards.values() if isinstance(c, dict) and c.get("sketch")]
    return ", ".join(f"design/{s}" for s in sketches) + (f" ({'; '.join(pins[:4])})" if pins else "")


def runs_of(spec: dict[str, Any], design: Path, mj: dict[str, Any], bom: list, rule_id: str) -> tuple[list[str], dict[str, Any], list[dict[str, Any]]]:
    """(what is wrong, HS's report, each run of the rule as moments, the failing ones first)."""
    runs: list[dict[str, Any]] = []
    rule = next((r for r in spec.get("rules") or [] if r["id"] == rule_id), None)
    resolved, open_, _ = bc.resolve(spec, mj)
    hw = None if open_ else bc.hardware(resolved, mj, bom)[0]

    def watch(sc: dict[str, Any], seen: bc.Seen, found: list[str]) -> None:
        if rule is None or not seen.t or sc.get("rule") != rule_id and rule["type"] != "never":
            return
        names = [n for n in _signals(rule) if n in seen.kinds]
        mine = rule["type"] != "never"  # a "never" is watched in the other rules' runs; what those asked is not its business
        broke = bc.broke_never(resolved, hw, sc, seen, rule) if rule["type"] == "never" else None
        if rule["type"] == "never" and broke is None and runs:
            return
        saw = sorted((e for n in names if seen.kinds[n] in ("output", "report") for e in _changes(seen, n)), key=lambda e: e["t"])
        runs.append({"run": bc.label(sc), "seconds": round(seen.t[-1], 2), "hs_did": _done(sc, spec["signals"]), "machine_did": saw,
                     "asked": _asked(sc, seen, spec["signals"]) if mine else [], "wrong": [*(found if mine else []), *([broke] if broke else [])]})

    fails, report = bc.check(spec, design, mj, bom, only=[rule_id], watch=watch)
    runs.sort(key=lambda r: not r["wrong"])
    return fails, report, runs


def off_by(run: dict[str, Any]) -> str:
    late = [a for a in run["asked"] if not a.get("only_to_get_ready") and not a.get("ok", True)]
    if not late:
        return ""
    a = late[0]
    return f"{a['late_s']:g} s too late" if a.get("late_s") else f"seen: {a['seen']}"


def lines(run: dict[str, Any]) -> list[str]:
    """A run as text, HS's actions and the machine's in one column of time."""
    rows = [(e["t"], "HS", e["what"]) for e in run["hs_did"]] + [(e["t"], "machine", e["what"]) for e in run["machine_did"]]
    out = [f"Run \"{run['run']}\", {run['seconds']:g} s:"]
    out += [f"  {t:8.2f} s  {who:<8} {what}" for t, who, what in sorted(rows, key=lambda r: (r[0], r[1] != "HS"))]
    out += [f"  asked: {a['asked']}" + (f"; seen: {a['seen']}" if a.get("seen") else "") + (f" ({a['late_s']:g} s late)" if a.get("late_s") else "") + (" [getting ready]" if a.get("only_to_get_ready") else "")
            for a in run["asked"]]
    out += [f"  wrong: {w}" for w in run["wrong"]] or ["  nothing wrong in this run"]
    return out
