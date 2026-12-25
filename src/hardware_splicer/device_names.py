"""What kind of thing a name means: "小米 11 Lite 5G" is a phone, "Makita DTD153" an impact driver, "Xiaomi" alone could be fifteen things.

    PYTHONPATH=src python -m hardware_splicer.device_names "Xiaomi 11 Lite 5G" "old Dyson"

HS used to count the words a name shares with an entry of its donor catalogue. One entry has the word Xiaomi in it, so on 24 December 2026 every
Xiaomi phone was a robot vacuum, and its designer was told about suction fans. Here nothing is counted. A kind is read from the word for it
("projector", "投影機"), from a family name (ThinkPad, Redmi Note) or from a model number of the maker named beside it. A maker by itself never
decides: it only says which kinds to ask about. Where two kinds are left, or none, the answer is ``sure: false`` with ``choices``; the person
picks one in the form, an agent is told that it is not sure, and nobody gets a guess. The names are in ``data/device_names.json``.

Knowing the kind is not knowing the inside: a map or a catalogue entry that does not hold for this maker's version is not handed on (an iPhone is
a phone, and HS's phone map says itself that it does not hold for iPhones).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent / "data" / "device_names.json"
MOST_CHOICES = 8
# Kinds that are also a part of something bigger: "iPhone 11 camera broken" is a phone, "iPhone 11 camera" may be the camera alone.
PARTS = {"usb charger", "camera", "speaker", "monitor", "fan", "tool battery", "laptop battery", "power bank", "computer keyboard", "musical keyboard", "power supply", "pump", "optical drive", "scanner"}
_PART = re.compile(r"(?:batter(?:y|ies)|chargers?|adapt(?:e|o)rs?|cases?|covers?|cables?|cartridges?|inks?|toners?|remotes?(?: controls?)?|keyboards?|screens?|displays?|panels?|mother ?boards?|main ?boards?|lamps?|bulbs?|hoses?|filters?|straps?|holders?|stands?|docks?|"
                   r"cameras?|speakers?|fans?|power suppl(?:y|ies)|motors?|heads?|lens(?:es)?|box|lids?|hinges?|(?:repair )?tools?(?: ?kits?)?|repair kits?|"
                   r"變壓器|充電器|電池|保護殼|手機殼|遙控器|墨水匣?|碳粉匣?|螢幕|主機板|鍵盤|燈泡|濾網|錶帶|支架|鏡頭|喇叭|空盒|充電線)$")
_BAD = r"dead|broken|cracked|bad|weak|worn|no|swollen|smashed|faulty|missing|flat|loose|damaged|burnt|dim|good|new|working|old|壞|破|裂|沒|無|舊|新"
_CUT = re.compile(r"\s*(?:[,;:(（，。；：、]|\b(?:with|without|that|which|but|no|not|won'?t|doesn'?t|for|from|at the)\b|\s-\s)")
_CODE = re.compile(r"^(?!ps ?\d)[a-z]{1,2}[- ]?\d")  # two letters and a number: too little without the maker
_RISKY = re.compile(r"^(?:pixel|latitude|nova|mate|hero|echo|phantom|spectre|expression|conga|phaser|ps ?\d|moto|razr|boom|nook|yoga|da ?vinci|tab)\b")


class KindError(ValueError):
    """A kind HS does not have, with the ones it has."""


@lru_cache(maxsize=1)
def names() -> dict[str, Any]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def kinds() -> list[dict[str, str]]:
    """Every kind with the words for it, for a list to pick from."""
    return [{"kind": k, "say": row["say"]} for k, row in names()["kinds"].items()]


def _whole(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])")


@lru_cache(maxsize=1)
def _patterns() -> dict[str, Any]:
    d = names()
    return {"words": [(k, _whole(p)) for k, p in d["words"].items()], "families": [(k, _whole(p)) for k, p in d["families"].items()],
            "generic": [(tuple(ks), _whole(p)) for p, ks in d["generic"]],
            "makers": {m: (_whole(row["names"]), tuple(row["makes"]), [(k, _whole(p)) for k, p in (row.get("models") or {}).items()]) for m, row in d["makers"].items()}}


@lru_cache(maxsize=1)
def _stems() -> frozenset[str]:
    """Names that may stand glued to a number or carry a typing mistake: only those no ordinary word is one letter away from."""
    return frozenset(names()["mistyped"])


def _one_slip(a: str, b: str) -> bool:
    """One letter wrong, missing, too many, or two swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[i + 1:] == b[i:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i + 1:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


def _word(w: str) -> str:
    if w in _stems():
        return w
    for s in sorted(_stems(), key=len, reverse=True):  # "thinkpadx230", "iphone11"
        if w.startswith(s) and re.match(r"[a-z]{0,2}\d", w[len(s):]):
            return f"{s} {w[len(s):]}"
    if len(w) >= 6 and w.isalpha():
        near = [s for s in _stems() if s[0] == w[0] and _one_slip(w, s)]
        if len(near) == 1:
            return near[0]
    return w


@lru_cache(maxsize=1)
def _latin() -> list[tuple[str, str]]:
    """Makers' Chinese names with their Latin ones, longest first. Xiaomi's stay: its families are written with them."""
    return sorted(((zh, m) for m, row in names()["makers"].items() if m != "xiaomi" for zh in row["names"].split("|") if re.fullmatch(r"[\u3400-\u9fff]+", zh)), key=lambda r: -len(r[0]))


def flat(name: str) -> str:
    """Lower case, one width, makers by their Latin names, a space between Chinese and Latin, glued and mistyped family names mended."""
    text = unicodedata.normalize("NFKC", str(name)).lower().replace("_", " ").replace("–", "-").replace("‐", "-").replace("’", "'")
    for zh, maker in _latin():
        text = text.replace(zh, f" {maker} ")
    text = re.sub(r"(?<=[\u3400-\u9fff])(?=[a-z0-9])|(?<=[a-z0-9])(?=[\u3400-\u9fff])", " ", text)
    return " ".join(re.sub(r"[a-z0-9]+", lambda m: _word(m.group(0)), text).split())


def _hits(text: str) -> tuple[list[tuple[int, int, str, str]], list[tuple[int, int, tuple[str, ...]]], list[str]]:
    """(start, end, kind, how) of what decides a kind; (start, end, kinds) of words that leave it open; the makers named."""
    p = _patterns()
    found: list[tuple[int, int, str, str]] = [(m.start(), m.end(), k, "word") for k, rx in p["words"] for m in rx.finditer(text)]
    makers = [m for m, (rx, _, _) in p["makers"].items() if rx.search(text)]
    makes = {k for m in makers for k in p["makers"][m][1]}
    models = [(m.start(), m.end(), k, "model") for name in makers for k, rx in p["makers"][name][2] for m in rx.finditer(text)]
    over = lambda a, b: a[0] < b[1] and b[0] < a[1]  # noqa: E731
    for k, rx in p["families"]:
        for m in rx.finditer(text):
            row = (m.start(), m.end(), k, "family")
            code = bool(re.match(r"^[a-z]{1,4}[- ]?\d", m.group(0)))
            if any(over(row, x) and x[2] != k and (code or x[1] - x[0] > m.end() - m.start()) for x in models) or code and makers and k not in makes:
                continue
            found.append((*row[:3], "code") if _CODE.match(m.group(0)) and not makers else row)
    found += models
    loose = [(m.start(), m.end(), ks) for ks, rx in p["generic"] for m in rx.finditer(text)]
    inside = lambda a, rows: any(b is not a and b[0] <= a[0] and a[1] <= b[1] and b[1] - b[0] > a[1] - a[0] for b in rows)  # noqa: E731
    kept = [f for f in found if not inside(f, found)]
    return kept, [g for g in loose if not inside(g, found) and not any(f[0] <= g[0] and g[1] <= f[1] for f in found)], makers


def _head(text: str) -> str:
    """The thing itself, before what is said of it: "laptop" of "laptop with a dead keyboard"."""
    cut = _CUT.search(text)
    return text[:cut.start()].strip() if cut and cut.start() > 0 else text


def _only_a_part(head: str) -> str | None:
    """The part a name ends in ("MacBook charger"), unless a word before or after makes it a complaint ("dead battery", "螢幕破")."""
    end = _PART.search(head)
    if end is None or end.start() == 0 or re.search(rf"(?:{_BAD})\s*$", head[:end.start()].strip()):
        return None
    return end.group(0)


@lru_cache(maxsize=1)
def _entries() -> frozenset[str]:
    from .junk_catalogue import catalogue

    return frozenset(str(d["id"]) for d in catalogue().get("devices") or [])


def _donor(kind: str, text: str) -> str | None:
    """The catalogue entry for a kind; one that is named here before the catalogue has it does not count yet."""
    device = next((device for pattern, device in names()["variants"].get(kind, []) if re.search(pattern, text)), names()["kinds"][kind].get("donor"))
    return device if device in _entries() else None


def map_id(donor: Any) -> str | None:
    """The map that holds for a catalogue entry: mostly its own, for some their family's. None where there is no map."""
    from .splice_map import maps

    have = maps()
    return next((str(i) for i in (donor, names()["map_of"].get(str(donor))) if i in have), None)


def _known(name: str, text: str, kind: str, why: str) -> dict[str, Any]:
    d = names()
    donor = _donor(kind, text)
    # [kind, name, why the map of the kind does not hold, the entry that does hold where the catalogue has one]
    row = next((r for r in d["no_map"] if r[0] == kind and re.search(r[1], text)), None)
    if row and len(row) > 3 and row[3] in _entries():
        donor, row = row[3], None
    note = row[2] if row else None
    caution = next((say for k, pattern, say in d["caution"] if k == kind and re.search(pattern, text)), None)
    return {"name": name, "kind": kind, "say": d["kinds"][kind]["say"], "sure": True, "choices": [], "why": why, "donor": None if note else donor,
            **({"note": note, "map_does_not_hold": True} if note else {"note": caution} if caution else {"note": d["facts"][kind]} if d["facts"].get(kind) else {})}


def _open(name: str, choices: list[str], why: str, donor: str | None = None, ask: bool = True) -> dict[str, Any]:
    d = names()["kinds"]
    asked = [c for c in dict.fromkeys(choices) if c in d][:MOST_CHOICES]
    return {"name": name, "kind": None, "say": "", "sure": False, "choices": asked, "why": why, "donor": donor,
            **({"ask": f"Is it {', '.join(d[c]['say'] for c in asked[:-1])}{' or ' if len(asked) > 1 else ''}{d[asked[-1]]['say'] if asked else ''}?"} if asked and ask else {})}


def recognise(name: str, kind: str | None = None) -> dict[str, Any]:
    """The kind a name means: ``kind`` and ``sure``, or ``choices`` to ask about, or neither. ``kind`` given: the person said what it is."""
    text = flat(name)
    if kind:
        kind = " ".join(str(kind).lower().split())
        if kind not in names()["kinds"]:
            raise KindError(f"HS has no kind {kind!r}. One of: {', '.join(names()['kinds'])}")
        if kind == "other":
            return {**_open(name, [], "The person said it is none of the kinds HS knows."), "sure": True, "kind": "other", "say": "something else"}
        return {**_known(name, text, kind, "The person said so."), "said": True}
    if not text:
        return _open(name, [], "Nothing is named.")
    head = _head(text)
    found, loose, makers = _hits(head)
    if not found and not loose and head != text:
        head = text
        found, loose, makers = _hits(text)
    seen = lambda f: head[f[0]:f[1]]  # noqa: E731
    part = _only_a_part(head)
    hosts = [f for f in found if f[2] not in PARTS and not (f[2] == "other" and f[3] == "word")]
    if part and hosts and hosts[0][2] != "other" and max(h[1] for h in hosts) <= len(head) - len(part):
        host = hosts[0][2]
        if re.search(r"batter|電池", part):
            if host == "laptop":
                return _known(name, text, "laptop battery", "The battery of a laptop, named by itself.")
            if host in ("cordless drill", "other power tool"):
                return _known(name, text, "tool battery", "The battery of a tool, named by itself.")
        return _open(name, [host, "other"], f"This reads as a part ({part}) of {names()['kinds'][host]['say']}, not the whole of it.")
    if any(set(g[2]) & {"inkjet printer"} for g in loose):  # a printer with a scanner on it is a printer
        found = [f for f in found if f[2] != "scanner"]
    if hosts:  # a camera or a battery named beside a phone is a part of it, and a scanner on a printer too
        found = hosts
        loose = [g for g in loose if not set(g[2]) & PARTS]
    kinds_ = list(dict.fromkeys(f[2] for f in found))
    if len(kinds_) > 1 and "other" in kinds_:
        named = [f for f in found if f[2] != "other" and f[3] != "word"]
        kinds_ = [k for k in kinds_ if k != "other"] if named else kinds_
    if len(kinds_) == 1:
        only, by = kinds_[0], found[0]
        clash = [g for g in loose if only not in g[2]]
        if by[3] == "code" and not any(only in g[2] for g in loose) and not any(f[3] != "code" for f in found):
            return _open(name, [only, "other"], f"{seen(by)!r} is a number of {names()['kinds'][only]['say']}, but no maker is named, and others use such numbers too.")
        if clash:
            return _open(name, [only, *clash[0][2]], f"{seen(by)!r} says one kind and {head[clash[0][0]:clash[0][1]]!r} another.")
        if only == "other":
            return {**_open(name, [], f"{seen(by)!r} is a thing HS has nothing about."), "kind": "other", "say": "something else", "sure": True}
        return _known(name, text, only, f"{seen(by)!r} " + {"word": "is the word for it", "family": "is a name used for this kind only", "model": "is a number this maker gives to this kind", "code": "with the word beside it says so"}[by[3]] + ".")
    if len(kinds_) > 1:
        return _open(name, kinds_, "The name holds signs of more than one kind.")
    made = [k for m in makers for k in _patterns()["makers"][m][1]]
    if loose:
        asked = [k for k in loose[0][2] if not made or k in made] or list(loose[0][2])
        word = head[loose[0][0]:loose[0][1]]
        if len(asked) == 1:
            return _known(name, text, asked[0], f"{word!r}" + (" from this maker is this kind." if made and len(loose[0][2]) > 1 else " is the word for it."))
        # nobody's name on it: the everyday meaning helps already, and the question stays open. With a maker who makes several, it is only asked.
        return _open(name, asked, f"{word!r} can be more than one kind" + (f", and {makers[0].title()} makes {len(asked)} of them." if made else "."), donor=None if made else _donor(asked[0], text))
    if made:
        return _open(name, made, f"{makers[0].title()} makes many kinds of thing, and nothing else in the name says which this is.")
    return _open(name, [], "HS does not know this name.")


def start_from(m: dict[str, Any]) -> dict[str, str]:
    """A device with a map as a row of what a person has, so that a design can start from it: {name, kind}."""
    if m.get("for_name"):  # a map HS made of one model
        return {"name": m["for_name"], **({"kind": m["kind"]} if m.get("kind") in names()["kinds"] else {})}
    kind = next((k for k, row in names()["kinds"].items() if row.get("donor") == m["id"]), None)
    plain_ = names()["kinds"][kind]["plain"] if kind else m["name"]
    name = re.sub(r"^wifi\b", "Wi-Fi", plain_[0].upper() + plain_[1:], flags=re.I)
    return {"name": name, **({"kind": kind} if kind and recognise(name)["kind"] != kind else {})}


def named_in(sentence: str) -> list[dict[str, Any]]:
    """The devices a sentence names by family or model ("a box that runs a Xiaomi 11 Lite 5G without its battery"), as ``recognise`` gives them. Plain words such as
    "phone" are not looked for: in a wish they are mostly what is to be made or served."""
    out: dict[str, dict[str, Any]] = {}
    text = flat(sentence)
    found, _, makers = _hits(text)
    p = _patterns()["makers"]
    for start, end, kind, how in sorted(f for f in found if f[3] in ("family", "model")):
        before = next((m for name in makers for m in p[name][0].finditer(text) if m.end() <= start and not text[m.end():start].strip()), None)
        said = text[before.start() if before else start:end]
        if kind == "other" or _RISKY.match(said) or how == "model" and before is None and not any(p[m][0].match(said) for m in makers):
            continue
        got = recognise(said)
        if got["sure"] and got["kind"] == kind and not any(said in s or s in said for s in out):
            written = re.search(re.escape(said).replace(r"\ ", r"\s*"), sentence, re.I)
            out[said] = {**got, "written": written.group(0) if written else said}
    return list(out.values())


def plain(sentence: str) -> str:
    """The sentence with each device it names by family or model called by its kind, so that "11 Lite 5G" is a phone and not a mobile network."""
    text, had = flat(sentence), named_in(sentence)
    for row in sorted(had, key=lambda r: -len(r["name"])):
        word = names()["kinds"][row["kind"]].get("plain")
        if word and not row.get("map_does_not_hold"):
            text = text.replace(row["name"], word)
    return text if had else sentence


def main(argv: list[str] | None = None) -> int:
    for name in argv if argv is not None else sys.argv[1:]:
        got = recognise(name)
        print(f"{name}: {got['say'] or 'not sure' if got['sure'] or got['choices'] else 'unknown'}. {got['why']}" + (f" {got['ask']}" if got.get("ask") else "") + (f" {got['note']}" if got.get("note") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
