"""From the request to the parts of a device: which module of each old device is used, stays, is left out, or is "not said", with the words it rests on.

    PYTHONPATH=src python -m hardware_splicer.request_parts "run the phone without its battery" --have "Xiaomi 11 Lite 5G" --have "12 V 3 A adapter"

A screen that shows the splice needs this seconds after the request is typed, not after the design. Rules read it first, from the names of the map's own
modules and from what is said around them, in English and in Chinese. A word counts only where it is tied to the device ("its battery", "the motor out of
the drill", "手機的螢幕"): "shows the volts on a small screen" says nothing about the screen of a phone. What the rules leave open is asked in the reading of
the request HS makes anyway (``question``), and an answer counts only where it names a module of that map and quotes the person's own words (``held``).

The states are those of ``splice_record``: ``used``; ``stays`` (nobody named it, and a used part works only with it, as the map says); ``out``; ``replaced``;
``open`` (the person says it is broken, and nobody has said what becomes of it). No row means that nothing is said of the module. Nothing here is a guess
at what would be best, and none of it says that a part works.
"""
from __future__ import annotations

import argparse
import contextvars
import json
import re
import sys
from typing import Any

from . import device_names, splice_ask, splice_facts

BY = "HS, from the words of the request"
STATES = ("used", "stays", "out", "replaced", "open")
# Only the names of things: "powered", "runs apps" and the like say what is wanted, not which part of a device is meant.
_NOUNS = {
    "screen": r"(?:touch[- ]?)?screens?|displays?|lcds?|oleds?|觸控螢幕|螢幕|屏幕|萤幕|面板", "battery": r"batter(?:y|ies)|電池|电池", "camera": r"cameras?|webcams?|相機|鏡頭|攝像頭|摄像头|镜头",
    "speaker": r"(?:loud)?speakers?|喇叭|揚聲器", "microphone": r"micro?phones?|mics?|麥克風", "computer": r"(?:main|mother|logic) ?boards?|主機?板|主板", "motor": r"motors?|馬達|电机|電機|电动机|電動機",
    "motor driver": r"motor (?:drivers?|controllers?)", "battery charger": r"chargers?|充電器|充电器", "power supply": r"power (?:supply|supplies|bricks?|adapt[eo]rs?)|adapt[eo]rs?|psu|電源供應器|電源板|變壓器|变压器",
    "keyboard": r"keyboards?|鍵盤|键盘", "pointer": r"touch ?pads?|track ?pads?|觸控板|触控板", "storage": r"ssds?|hard (?:drives?|disks?)|硬碟|硬盘|固態硬碟", "fan": r"fans?|風扇|风扇", "hinge": r"hinges?|轉軸|鉸鏈|铰链",
    "gearbox": r"gear ?box(?:es)?|gears?|齒輪(?:箱|組)?|齿轮(?:箱|组)?", "straight-line motion": r"(?:slide |linear )?rails?|carriages?|belts?|linear axis|滑軌|滑轨|導軌|皮帶|皮带", "chuck": r"chucks?|夾頭|夹头",
    "case": r"cases?|housings?|shells?|外殼|外壳|機殼", "antenna": r"antennas?|aerials?|天線|天线", "wifi": r"wi-?fi|無線網路|无线网络", "bluetooth": r"bluetooth|藍牙|蓝牙", "mobile network": r"sim cards?|行動網路",
    "light sensor": r"light (?:sensors?|barriers?)", "paper feed": r"paper feeds?|(?:feed )?rollers?|滾輪|滚轮|進紙(?:器|輪)?", "pump": r"pumps?|幫浦|泵", "buttons": r"buttons?|按鈕|按鍵|按钮", "wired network": r"ethernet|lan ports?|network (?:ports?|sockets?)|網路孔",
    "position sensor": r"encoders?|編碼器|编码器", "vibration": r"vibration motors?|震動馬達|振動馬達", "usb ports": r"usb (?:ports?|sockets?)|usb ?孔", "motion sensor": r"(?:motion sensors?|gyro(?:scope)?s?|accelerometers?)|陀螺儀", "heat sink": r"heat ?sinks?|散熱片"}
# What one module is called where another gives the same: "front camera" is not the rear one.
_OWN_NAMES = {"front_camera": r"(?:front(?:[- ]facing)?|selfie) cameras?|前(?:置)?(?:鏡頭|相機|攝像頭)|自拍鏡頭", "rear_cameras": r"(?:rear|back|main) cameras?|後(?:置)?(?:鏡頭|相機)|主鏡頭", "scanner_axis": r"scanner (?:motor|drive|slide|axis|rail)s?|掃描(?:馬達|滑軌)",
              "scanner_glass": r"(?:scanner |flatbed )?glass(?: plate)?|玻璃", "carriage_axis": r"(?:print[- ]?head )?carriage(?: (?:motor|axis|rail|belt))?s?|(?:噴頭|字車)(?:滑軌|皮帶|馬達)?", "paper_feed": r"(?:paper )?feed (?:motor|roller)s?|paper motor|進紙(?:馬達|滾輪)",
              "scan_bar": r"scan(?:ner)? ?bars?|scanner light|掃描(?:頭|條)", "ink_pump": r"ink pumps?", "print_head": r"print ?heads?|噴頭|墨水匣", "control_panel": r"(?:control|button) panels?|操作面板", "trigger": r"triggers?|扳機|板機",
              "webcam": r"webcams?|視訊鏡頭", "earpiece_motor": r"earpieces?|聽筒", "charger": r"chargers?|充電器|充电器|充電座|變壓器", "sim_board": r"sim (?:board|tray|slot)s?|卡槽", "charging_board": r"charging (?:board|port|socket)s?|usb-?c (?:port|socket)s?|充電孔|充電板|尾插", "memory": r"ram|memory(?: modules?)?|記憶體", "cooler": r"cooling fans?|coolers?|散熱(?:器|風扇)",
              "gpio_lines": r"gpio(?: (?:lines?|pins?))?", "serial_console": r"serial (?:console|port)s?|uart", "clutch": r"clutch(?:es)?|離合器", "pack": r"(?:battery )?packs?|電池組|電池包", "battery_foot": r"battery foot"}
_ADJ = r"(?:(?:own|old|good|big|small|bright|working|whole|bare|built-?in|internal|still|two|both|dead|broken|smashed|cracked|faulty|swollen|bad|舊|老|壞掉?的?|破掉?的?|原本的|原來的)\s*)*"
_DET = r"(?:(?:my|the|an?|this|that|these|those|our|his|her|your|some|one|of|old|dead|broken|used|second-hand|scrap(?:ped)?|cheap|two|both|cracked|spare|unused|我的|這[支台個]|那[支台個]|舊的?|老|一[支台個]|兩[支台個])\s*)*"
_TIED_AFTER = re.compile(rf"^(?:'s?|’s?|的|之|裡面?的|里面?的|上的|內的)?\s*{_ADJ}$", re.I)
_TIED_BEFORE = re.compile(rf"^\s*(?:(?:right|straight|that comes?|taken|salvaged)\s+)?(?:of|from|out of|off|in|inside)\s+{_DET}$", re.I)
_ITS = re.compile(rf"(?:\b(?:its|their|his)\s+|[它牠其]的?){_ADJ}$", re.I)
_THE = re.compile(rf"\b(?:the)\s+{_ADJ}$", re.I)
_BOTH = re.compile(rf"\b(?:both|all)\s+(?:the\s+)?{_ADJ}$", re.I)
_LIST = re.compile(rf"^\s*(?:,\s*(?:and|or)?|and|or|&|\+|plus|、|和|跟|與|与|及|還有|以及)\s*(?:(?:the|its|their|my)\s+)?{_ADJ}$", re.I)
_SENTENCE = re.compile(r"[.!?;](?=\s|$)|[。！？；\n]")
_CLAUSE = re.compile(r",\s|，|\s-\s|\bbut\b|\bthen\b|\bso that\b|但是?|然後")
_SAID = (  # what is said of a part before it is named; the last one before the name counts
    ("out", re.compile(r"\b(?:without|with no|no longer (?:has|uses)|has no|have no|no|minus|not (?:using|use|need|needing|want|have)|(?:don'?t|doesn'?t|do not|does not|won'?t|never) (?:use|need|want|keep|have)|remov(?:e|es|ing)|leav(?:e|es|ing) out|leav(?:e|es|ing) off|throw(?:s|ing)? (?:away|out)|get(?:s|ting)? rid of|ditch|skip|instead of)\b|不要(?:使用|用|留)?|別(?:使用|用)|不用|不使用|不需要|不靠|不裝|不留|沒有|没有|無需|拆掉|拿掉|去掉|移除|丟掉|扔掉|省略", re.I)),
    ("replaced", re.compile(r"\b(?:replac(?:e|es|ing)|swap(?:s|ping)?)\b|換掉|更換|替換|取代", re.I)),
    ("not it", re.compile(r"\b(?:for|tests?|testing|protects?|cleans?|cleaning|fix(?:es|ing)?|repairs?|repairing|charges?|charging|holds?|covers?|checks?|checking|measures?|measuring|like|than|behind|under|over|near|beside|next to|fits?)\b|測試|測量|修理?|清潔|充電|保護|固定", re.I)),
    ("used", re.compile(r"\b(?:us(?:e|es|ing)|reus(?:e|es|ing)|keep(?:s|ing)?|with|tak(?:e|es|ing)|salvag(?:e|es|ing)|pull(?:s|ing)?|show(?:s|n|ing)?|drives?|driving|need|needs|want|only|just|put(?:s|ting)?|turn(?:s|ing)?|mak(?:e|es|ing)|build(?:s|ing)?|via|through|by|on|let)\b|(?<![不沒没])用|使用|利用|拿|把|將|留|保留|取|靠|以|透過|拆|只要|改|借", re.I)))
_NOT_THE_PART = re.compile(r"^\s*(?:noise|sound|life|percentage|level|saver|protector|time|test(?:er|ing)?|size|shop|store|stand|holder|噪音|聲音|支架|保護貼|百分比|壽命)", re.I)
_GOES = re.compile(r"\b(?:run|power|work|boot|start|plug)\w*|開機|運作|供電|插電|開著", re.I)
_FOR_POWER = re.compile(r"^\s*(?:for|as)\s+(?:the\s+|its\s+)?(?:power|supply|source)|^\s*(?:供電|當電源)", re.I)
_GONE_AFTER = re.compile(r"^\s*(?:(?:is|are|was|were|comes?|gets?|goes?|should be|can be|has been)\s+)?(?:already\s+)?(?:removed|left out|left off|taken out|taken away|gone|missing|not (?:used|needed|there)|out(?!\s+of)\b)|^\s*(?:就|也|都|全部?|先|會|要|已經?)*(?:拆掉|拿掉|去掉|移除|丟掉|不要|不用|不需要|不見|拔掉|拆除|省略)", re.I)
_KEPT_AFTER = re.compile(r"^\s*(?:(?:is|are|can|should|must|will)\s+)?(?:kept|stays?|remains?|be (?:kept|used))\b|^\s*(?:就|也|都|要|還是)*(?:留著|留下|保留|留用|繼續用|要用|會用)", re.I)
_REST = re.compile(r"\b(?:the rest|everything else|all the rest|the other parts|nothing else)\b[^.;]{0,30}\b(?:go|goes|out|away|not needed|stays?|kept|bin|trash|is used)\b|(?:其他|其它|其餘)[^，。；]{0,6}(?:不要|不用|丟|拆掉|不需要)", re.I)
_FEEDS = re.compile(rf"\b(?:runs?|running|powered|fed|works?|supplied)\s+(?:from|off|on|by)\s+{_DET}$|(?:用|靠|以)\s*{_DET}$", re.I)
_OUT_WORD = re.compile(r"^\s*(?:out|off)\b(?:\s+(?:of|from)\b)?", re.I)
_TAKES = re.compile(r"\b(?:tak(?:e|es|ing)|pull(?:s|ing)?|rip(?:s|ping)?|get(?:s|ting)?)\b[^,;]*$", re.I)
_BROKEN = r"dead|broken|smashed|cracked|bad|faulty|swollen|bloated|burnt|damaged|ruined|worn[- ]out|clogged"
_BROKEN_BEFORE = re.compile(rf"(?:\b(?:{_BROKEN})|壞掉?的?|破掉?的?|裂掉?的?|故障的?|膨脹的?)\s*$", re.I)
_BROKEN_AFTER = re.compile(rf"^\s*(?:(?:is|are|'s|was|were|has|have|got)\s+)?(?:(?:totally|completely|all|also|just|been)\s+)*(?:(?:{_BROKEN})\b|(?:does not|doesn'?t|won'?t|no longer|not) (?:work|hold|charge|turn|light)\w*)|^\s*(?:已經?|都|也|全|有點)*(?:壞|破|裂|不亮|故障|膨脹|鼓|不能用)", re.I)
_RUN_BEFORE = re.compile(rf"\b(?:runs?|running|powers?|powering|starts?|starting|boots?|booting|feeds?|feeding|supplies|supplying|gives?|giving)\s+(?:up\s+)?{_DET}$|(?:供電給|給|讓|使|啟動|驅動|帶動)\s*{_DET}$", re.I)
_RUN_AFTER = re.compile(r"^\s*(?:(?:still|always|that|which|then)\s+)*(?:runs?|running|works|working|boots?|starts?|stays on|stay on|is always on)\b|^\s*(?:可以|能|能夠|在[^，。]{0,12}|沒有電池[^，。]{0,3}|不用電池[^，。]{0,3}|也|還是|就|一直)*(?:運作|運行|運轉|開機|供電|開著|跑)", re.I)
_NO_SCREEN = re.compile(r"\b(?:server|headless|nas|no screen|without (?:a |its |the )?(?:screen|display))\b|伺服器|不用螢幕|沒有螢幕", re.I)
_AS = re.compile(r"^(?:'s)?\s*(?:(?:in)?to|as|be|becomes?|(?:to )?serves? as|works? as|acts? as|which becomes?|當作|當成|當|做成|做|變成|改成|改造成|改裝成|作為|變為|改做|来做|來做|來當)\s*(?P<role>[^.,;:，。；!?]{2,60})", re.I)
_MADE_OF = re.compile(rf"\b(?:mak(?:e|es|ing)|build(?:s|ing)?|want|need|creat(?:e|ing))\b(?P<role>[^.,;:]{{2,60}}?)\b(?:out of|from|with|using)\s+{_DET}$", re.I)
_ROLES = (("camera", re.compile(r"\b(?:security |web|baby |door|dash|wildlife |ip |pet )?(?:cam(?:era)?s?|eyes?)\b|\bbaby monitors?|監視器|攝影機|監控|行車記錄器|網路攝影機|相機|眼睛", re.I)),
          ("computer", re.compile(r"\b(?:home |web |media |file |small |mini |linux )*(?:servers?|computers?|nas|pi-?hole|controllers?|brains?)\b|伺服器|小電腦|主機|電腦|大腦", re.I)),
          ("screen", re.compile(r"\b(?:second |extra |external |touch ?|small |wall )*(?:monitors?|screens?|displays?|dashboards?|clocks?|(?:photo|picture) frames?|signs?)\b|第二螢幕|副螢幕|外接螢幕|螢幕|時鐘|相框|看板|儀表板", re.I)),
          ("wifi", re.compile(r"\b(?:hot ?spots?|wi-?fi (?:bridge|repeater|extender)s?|access points?)\b|熱點|無線橋接", re.I)),
          ("speaker", re.compile(r"\b(?:speakers?|music players?|radios?)\b|音響|喇叭", re.I)))
_ALL_OF_THEM = re.compile(r"\b(?P<n>both|each|all|every|two|three)\b[^.,;]{0,24}$|(?P<zh>兩|两|三|都|每)[支台隻個]?[^，。]{0,6}$", re.I)
_HOW_MANY = {"both": 2, "two": 2, "兩": 2, "两": 2, "three": 3, "三": 3}
_ANOTHER = re.compile(r"(?:\b(?:an?|new|another|small|little|separate|external|bought|extra|its own)\s+|一[個塊片顆支]|新的?|小|外接的?|另外?的?|買的?|自己的?)$", re.I)


def _short(name: str) -> str:
    return re.split(r"[:,(]| with ", name)[0].strip()


def _names_of(m: dict[str, Any]) -> list[tuple[re.Pattern[str], list[str], str]]:
    """The words for each module of a map: (pattern, module ids, the word's function or the module itself)."""
    out = []
    for x in m["modules"]:
        own = [re.escape(x["id"].replace("_", " ")), re.escape(_short(x["name"]).lower())] + ([_OWN_NAMES[x["id"]]] if x["id"] in _OWN_NAMES else [])
        out.append((re.compile(rf"(?<![a-z0-9])(?:{'|'.join(own)})(?![a-z0-9])", re.I), [x["id"]], x["id"]))
    for tag, words in _NOUNS.items():
        # a board that charges its battery or holds the memory is not what "the charger" or "the disk" means
        if ids := [x["id"] for x in m["modules"] if tag in x["gives"] and not ("computer" in x["gives"] and tag in ("battery charger", "storage", "heat sink", "motion sensor"))]:
            out.append((re.compile(rf"(?<![a-z0-9])(?:{words})(?![a-z0-9])", re.I), ids, tag))
    return out


def _named(m: dict[str, Any], text: str) -> list[tuple[int, int, list[str], str]]:
    """(start, end, modules, word) of every module a text names, a longer name before a shorter one inside it."""
    hits = [(h.start(), h.end(), ids, what) for rx, ids, what in _names_of(m) for h in rx.finditer(text)]
    hits.sort(key=lambda h: (h[0] - h[1], len(h[2])))
    kept: list[tuple[int, int, list[str], str]] = []
    for h in hits:
        if not any(h[0] < k[1] and k[0] < h[1] for k in kept):
            kept.append(h)
    return sorted(kept)


def _meant(m: dict[str, Any], ids: list[str], what: str, state: str) -> tuple[list[str], str]:
    """Which of the modules that share a name are meant, and what is to be looked at on the thing itself. [] where the name leaves it open."""
    if len(ids) == 1:
        return ids, ""
    if state in ("out", "open"):
        return ids, ""  # "without the cameras" is all of them
    if what == "camera" and "rear_cameras" in ids:
        return ["rear_cameras"], ""
    if what in ids:  # a drill's "motor": the map has the brushed one under that very name
        other = next(_short(x["name"]) for x in m["modules"] if x["id"] in ids and x["id"] != what)
        return [what], f"The map also knows one with a {other.lower()}; look which one yours has."
    whole = [x["id"] for x in m["modules"] if x["id"] in ids and x["alone"] == "yes"]
    return (whole, "") if len(whole) == 1 else ([], "")


def _things(owned: dict[str, Any]) -> list[dict[str, Any]]:
    """The devices with a map: {thing, map, kind, name}."""
    out = []
    for t in owned.get("things") or []:
        if m := splice_ask.for_donor(t.get("donor")):
            out.append({"thing": t, "map": m, "kind": device_names.recognise(str(t["name"]), t.get("kind") or None)["kind"] or next((k for k, row in device_names.names()["kinds"].items() if row.get("donor") == t["donor"]), None)})
    return out


def _spoken_of(devices: list[dict[str, Any]], text: str) -> list[tuple[int, int, list[int]]]:
    """(start, end, which devices) of every place a text names a device. Two devices of one kind are both meant only where it says so."""
    sure, loose, _ = device_names._hits(text)
    hits = [(s, e, k) for s, e, k, _ in sure if k not in device_names.PARTS or k in ("laptop battery", "tool battery") or any(d["kind"] == k for d in devices)]
    hits += [(s, e, d["kind"]) for s, e, ks in loose for d in devices if d["kind"] in ks and not any(h[0] < e and s < h[1] for h in hits)]  # "my printer"
    out = []
    for n, (s, e, kind) in enumerate(hits):  # "the laptop battery" is a part of the laptop that is here, unless such a battery is a thing of its own
        whole = {"laptop battery": "laptop", "tool battery": "cordless drill"}.get(kind)
        if whole and not any(d["kind"] == kind for d in devices) and any(d["kind"] == whole for d in devices) and (h := re.search(r"(?:'s)?\s*(?:batter|packs?\b|電池)", text[s:e])) and h.start():
            hits[n] = (s, s + h.start(), whole)
    for s, e, kind in hits:
        before = re.search(r"(?:[a-z][a-z-]*\s+|[㐀-鿿]+\s*)$", text[:s])  # "Xiaomi 11 Lite 5G": the maker's name belongs to it
        s0 = before.start() if before and any(rx.fullmatch(before.group(0).strip()) for rx, _, _ in device_names._patterns()["makers"].values()) else s
        same = [i for i, d in enumerate(devices) if d["kind"] == kind]
        if len(same) > 1:
            named = [i for i in same if device_names.flat(devices[i]["thing"]["name"]) == device_names.flat(text[s0:e])]
            many = _ALL_OF_THEM.search(text[max(0, s0 - 40):s0])
            number = _HOW_MANY.get((many["n"] or many["zh"]).lower(), len(same)) if many else 2 if re.search(r"s$|們$", text[s:e]) else 0
            same = named if len(named) == 1 else same if number == len(same) else []  # "two phones" of the three there are: which two is not said
        out.append((s0, e, same))
    for i, d in enumerate(devices):  # its name as the person wrote it, whatever HS makes of it
        name = str(d["thing"]["name"]).lower()
        if len(name) > 3 and sum(str(o["thing"]["name"]).lower() == name for o in devices) == 1:
            out += [(h.start(), h.end(), [i]) for h in re.finditer(re.escape(name), text) if not any(o[0] < h.end() and h.start() < o[1] and o[2] for o in out)]
    return sorted(out)


def _sentences(text: str) -> list[tuple[int, int]]:
    cuts = [0, *(h.end() for h in _SENTENCE.finditer(text)), len(text)]
    return [(a, b) for a, b in zip(cuts, cuts[1:]) if text[a:b].strip()]


def _words(text: str, start: int, end: int) -> str:
    """The clause around a place in a text, as the person wrote it."""
    a = max([h.end() for h in _SENTENCE.finditer(text) if h.end() <= start] + [h.end() for h in _CLAUSE.finditer(text) if h.end() <= start] + [0])
    b = min([h.start() for h in _SENTENCE.finditer(text) if h.start() >= end] + [h.start() for h in _CLAUSE.finditer(text) if h.start() >= end] + [len(text)])
    said = " ".join(text[a:b].split())
    return said if len(said) <= 160 else " ".join(text[max(a, start - 60):min(b, end + 60)].split())


class _Read:
    """What was read of one device, module by module."""

    def __init__(self, device: dict[str, Any]):
        self.map, self.rows = device["map"], {}
        self.told: dict[str, list[dict[str, Any]]] = {}

    def say(self, module: str, state: str, says: str, quote: str = "", source: str = "the request", by: str = "rule", **more: Any) -> None:
        self.told.setdefault(module, []).append({"module": module, "state": state, "says": says, "from": source, **({"quote": quote} if quote else {}), "by": by, **more})

    def settled(self) -> list[dict[str, Any]]:
        """One row a module, in the order of the map."""
        out = []
        for x in self.map["modules"]:
            told = self.told.get(x["id"]) or []
            strong = [r for r in told if r["state"] in ("used", "out", "replaced")]
            if len({r["state"] for r in strong}) > 1:
                out.append({**strong[0], "state": "open", "says": "The request says two things of it: " + " and ".join(f"\"{r['quote']}\"" for r in strong[:2] if r.get("quote"))})
                continue
            row = (strong or [r for r in told if r["state"] == "open"] or told or [None])[0]
            if row is None:
                continue
            broken = next((r for r in told if r.get("broken")), None)
            if broken and row is not broken:
                row = {**row, "broken": True, **({"says": f"{row['says']} You also say it is broken: \"{broken['quote']}\"."} if row["state"] == "used" else {})}
            out.append(row)
        return out


def _of_parts(devices: list[dict[str, Any]], reads: list[_Read], text: str) -> None:
    """Parts named in the request and tied to a device."""
    low = text.lower() if len(text.lower()) == len(text) else text
    spoken = _spoken_of(devices, low)
    for a, b in _sentences(low):
        here = [s for s in spoken if a <= s[0] < b]
        for i, d in enumerate(devices):
            alone = len(devices) == 1 or all(o["map"] is d["map"] for o in devices) and any(len(o[2]) == len(devices) for o in spoken)  # one device, or some of a kind that are spoken of together
            last: tuple[int, str, bool] | None = None  # (where the part before ended, what was said of it, tied)
            for s, e, ids, what in _named(d["map"], low[a:b]):
                s, e = s + a, e + a
                if any(o[0] <= s and e <= o[1] and (o[2] or o[1] - o[0] > e - s) for o in here) or _NOT_THE_PART.match(low[e:]):
                    continue  # "battery" inside the name of a device, "the fan noise"
                cut = max([h.end() for h in _CLAUSE.finditer(low, a, s)] + [a])
                pre, post = low[cut:s], low[e:min([h.start() for h in _CLAUSE.finditer(low, e, b)] + [b])]
                before = [o for o in spoken if o[1] <= s]
                goes_on = last is not None and _LIST.match(low[last[0]:s])
                tied = bool(goes_on and last and last[2]) \
                    or any(i in o[2] and _TIED_AFTER.match(low[o[1]:s]) for o in here if o[1] <= s) \
                    or any(i in o[2] and (_TIED_BEFORE.match(low[e:o[0]]) or _OUT_WORD.match(low[e:o[0]]) and _TIED_BEFORE.match(re.sub(r"^\s*(?:out|off)\s+(?=of|from)", " ", low[e:o[0]]))) for o in here if o[0] >= e) \
                    or bool(_ITS.search(low[a:s])) and (i in before[-1][2] if before else alone) \
                    or alone and not _ANOTHER.search(low[a:s]) and (bool(_THE.search(low[a:s]) or _BOTH.search(low[a:s])) or bool(re.search(r"[㐀-鿿]", low[s:e])) and any(i in o[2] for o in spoken))
                if not tied:
                    last = None
                    continue
                state = last[1] if goes_on and last else ""
                if not state:
                    found = [(h.end(), -h.start(), k) for k, rx in _SAID for h in rx.finditer(pre)]
                    state = max(found)[2] if found else ""
                    if _TAKES.search(pre) and (h := _OUT_WORD.match(post)):
                        # "take the battery out and run it from a plug", "take the motor out of the drill to turn a table"
                        state = "out" if "battery" in ids and not re.search(r"\b(?:us(?:e|ing) it|to power|to run|as an?|for an?)\b", post[h.end():]) else "used" if re.search(r"\b(?:to|and|for|as|into|so)\b", post[h.end():]) else ""
                    elif _GONE_AFTER.match(post):
                        state = "out"
                    elif _KEPT_AFTER.match(post):
                        state = "used"
                broken = _BROKEN_BEFORE.search(low[a:s]) or _BROKEN_AFTER.match(post)
                if broken and state not in ("used", "out", "replaced") or broken and state == "used" and re.search(r"\bwith\s+(?:an?\s+|the\s+|its\s+)?\S*\s*$", low[a:s]):
                    state = "open"
                if not state:  # "the battery and the charger are gone": what is said at the end of a list holds for all of it
                    ahead = e
                    for s2, e2, *_ in _named(d["map"], low[a:b]):
                        if s2 + a >= ahead and _LIST.match(low[ahead:s2 + a]):
                            ahead = e2 + a
                    state = "out" if ahead > e and _GONE_AFTER.match(low[ahead:b]) else ""
                last = (e, state, True)
                meant, look = _meant(d["map"], ids, what, state)
                quote = _words(text, s, e)
                if state == "used" and any(r["state"] == "used" for module in ids for r in reads[i].told.get(module) or []):
                    continue  # "the carriage rail and its motor": the one already named
                if state == "used" and not meant and len(ids) <= 4:
                    for module in ids:
                        reads[i].say(module, "open", f"The request names \"{text[s:e]}\", and this device has {len(ids)} that could be meant. Which one is not said.", quote)
                if state not in ("used", "out", "replaced", "open") or not meant:
                    continue
                for module in meant:
                    x = next(x for x in d["map"]["modules"] if x["id"] == module)
                    if state in ("out", "replaced") and "computer" in x["gives"] and what != "computer" and what != module:
                        continue  # Wi-Fi is on the main board: it can be switched off, not taken out
                    says = {"used": "The request uses it.", "out": "The request leaves it out.", "replaced": "The request puts something else in its place.",
                            "open": "You say it is broken. Whether it is mended, replaced or left out is not said."}[state]
                    reads[i].say(module, state, f"{says} {look}".strip(), quote, **({"broken": True} if broken else {}))


def _of_wholes(devices: list[dict[str, Any]], reads: list[_Read], text: str) -> None:
    """A device used as a whole: one that is kept running, and one that becomes something."""
    low = text.lower() if len(text.lower()) == len(text) else text
    for s, e, which in _spoken_of(devices, low):
        a, b = next(((a, b) for a, b in _sentences(low) if a <= s < b), (0, len(low)))
        for i in which:
            m, quote = devices[i]["map"], _words(text, s, e)
            hub = next((x for x in m["modules"] if "computer" in x["gives"] and x["alone"] == "yes"), None)
            role = _AS.match(low[e:b]) or _MADE_OF.search(low[a:s])
            tags = [t for t, rx in _ROLES if rx.search(re.split(r"\b(?:that|which|with|for|on|beside|to|so|who)\b", role["role"])[0])] if role else []
            if tags:
                if not re.search(r"\band\b|和|兼", role["role"]):  # "a baby monitor" is one thing, "its eyes and brain" two
                    tags = tags[:1]
                for tag in tags:
                    for module in _meant(m, [x["id"] for x in m["modules"] if tag in x["gives"]], tag, "used")[0]:
                        reads[i].say(module, "used", f"The request makes {'a ' + tag if tag != 'wifi' else 'a wireless link'} of it.", quote)
            elif (pack := next((x for x in m["modules"] if {"battery", "power supply"} <= set(x["gives"])), None)) and (_FEEDS.search(low[a:s]) or _FOR_POWER.match(low[e:b])):
                reads[i].say(pack["id"], "used", "The request is fed from it.", quote)
            elif hub and (_RUN_BEFORE.search(low[a:s]) or _RUN_AFTER.match(low[e:b])):
                reads[i].say(hub["id"], "used", "The request keeps the device running, and this is what runs.", quote)
                shows = next((x for x in m["modules"] if "screen" in x["gives"] and hub["id"] in x["joined"]["to"]), None)
                if shows and not _NO_SCREEN.search(low):
                    reads[i].say(shows["id"], "used", "The request keeps the device running, and this is where it is seen and touched.", quote)


def _still_goes(devices: list[dict[str, Any]], reads: list[_Read], text: str) -> None:
    """"Take the battery out of the phone and power it from a plug": what is left is what runs."""
    for d, got in zip(devices, reads):
        lost = next((r for x in d["map"]["modules"] if "battery" in x["gives"] for r in got.told.get(x["id"]) or [] if r["state"] in ("out", "replaced")), None)
        hub = next((x for x in d["map"]["modules"] if "computer" in x["gives"] and x["alone"] == "yes"), None)
        goes = _GOES.search(text)
        if not lost or not hub or not goes or any(r["state"] == "used" for v in got.told.values() for r in v):
            continue
        got.say(hub["id"], "used", "The request keeps the device running without its battery, and this is what runs.", _words(text, goes.start(), goes.end()))
        shows = next((x for x in d["map"]["modules"] if "screen" in x["gives"] and hub["id"] in x["joined"]["to"]), None)
        if shows and not _NO_SCREEN.search(text) and shows["id"] not in got.told:
            got.say(shows["id"], "used", "The request keeps the device running, and this is where it is seen and touched.", _words(text, goes.start(), goes.end()))


def _own_words(d: dict[str, Any], read: _Read) -> None:
    """What the person says of the device itself, in its name and its condition: "with a dead battery", "screen gone"."""
    for text in (str(d["thing"].get("condition") or ""), str(d["thing"]["name"])):
        for s, e, ids, what in _named(d["map"], text.lower()):
            low = text.lower()
            broken = _BROKEN_BEFORE.search(low[:s]) or _BROKEN_AFTER.match(low[e:])
            gone = re.search(r"\b(?:without|no|missing|minus)\s+(?:an?\s+|its\s+|the\s+)?$|(?:沒有?|無|少了?|缺)$", low[:s]) or _GONE_AFTER.match(low[e:])
            if not broken and not gone:
                continue
            for module in _meant(d["map"], ids, what, "open")[0]:
                if gone:
                    read.say(module, "out", "You say it is not there.", _words(text, s, e), "what you said of the device")
                else:
                    read.say(module, "open", "You say it is broken. Whether it is mended, replaced or left out is not said.", _words(text, s, e), "what you said of the device", broken=True)


def _with_them(read: _Read) -> None:
    """What stays because a used part works only with it: the camera of a phone needs the phone's main board. By the map."""
    m = read.map
    by_id = {x["id"]: x for x in m["modules"]}
    for x in m["modules"]:
        if not any(r["state"] == "used" for r in read.told.get(x["id"]) or []) or x["alone"] not in ("with its own board", "no") or "battery" in x["gives"]:
            continue
        for board in x["joined"]["to"]:
            if board in by_id and {"computer", "motor driver"} & set(by_id[board]["gives"]) and board not in read.told and by_id[board]["alone"] in ("yes", "no"):
                read.say(board, "stays", f"Nobody named it. Without it there is no use for this: {_short(x['name']).lower()} (HS's map).", "", "HS's map", needed_by=x["id"])


def said(goal: str, idea: dict[str, Any] | None) -> str:
    """The request, and what the person wrote when a line was changed or a question answered."""
    more = [str(r.get("says") or "") for r in (idea or {}).get("lines") or [] if r.get("from") == "said" and (r.get("was") or r.get("asked"))]
    return "\n".join([goal.strip(), *more])


def read(owned: dict[str, Any], goal: str, idea: dict[str, Any] | None = None, answered: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The ``devices`` of a splice record. ``owned`` is ``builds.owned_things``; ``answered`` are rows that passed ``held``."""
    devices, text = _things(owned), said(goal, idea)
    reads = [_Read(d) for d in devices]
    _of_parts(devices, reads, text)
    _of_wholes(devices, reads, text)
    _still_goes(devices, reads, text)
    for d, got in zip(devices, reads):
        _own_words(d, got)
        for module in (d["thing"].get("inside") or {}).get("leaves_out") or []:  # what the brief and the tests hold the design to, so both say the same
            if not any(r["state"] == "out" for r in got.told.get(module) or []):
                word = next((h for h in splice_facts._LESS.finditer(text)), None)
                got.say(module, "out", "The request leaves it out.", _words(text, word.start(), word.end()) if word else "")
        rules = {k for k, v in got.told.items() if any(r["state"] in ("used", "out", "replaced") for r in v)}
        for r in answered or []:
            if r["id"] == d["thing"]["id"] and r["module"] not in rules:
                got.say(r["module"], r["state"], {"used": "The request uses it.", "out": "The request leaves it out."}[r["state"]], r["quote"], "HS's reading of the request", "reading")
        _with_them(got)
        rest = _REST.search(text)
        if rest and len(devices) == 1 and any(r["state"] == "used" for v in got.told.values() for r in v):
            for x in d["map"]["modules"]:
                if not any(r["state"] in ("used", "stays") for r in got.told.get(x["id"]) or []):
                    got.say(x["id"], "out", "The request leaves out everything it does not name.", _words(text, rest.start(), rest.end()))
    rows = {d["thing"]["id"]: got.settled() for d, got in zip(devices, reads)}
    maps = {d["thing"]["id"]: d["map"]["id"] for d in devices}
    return [{"name": str(t.get("label") or t["name"]), "id": t["id"], "map": maps.get(t["id"]), "modules": rows.get(t["id"], []), **({"says": "The request names it; it is not in the list of what you have."} if t.get("assumed_owned") else {})}
            for t in owned.get("things") or []]


# ------------------------------------------------------------------------------------------------ what the rules leave open

FORM = """,
 "inside": [{"id": "<own-1>", "module": "<an id from the list of parts>", "state": "used" | "out", "quote": "<their own words that say so, copied exactly>"}]"""
ASKED: contextvars.ContextVar[str] = contextvars.ContextVar("hs_request_parts_asked", default="")  # what the reading of this request is asked besides
ASK = """
=== THE PARTS OF THOSE THINGS ===
For "inside": which of these parts does the request use, and which does it leave out? One row for each part their words decide, with those words. A part
their words do not decide gets no row; that is the usual case and is right. Never decide by what would be sensible.
"""


def question(owned: dict[str, Any], goal: str, idea: dict[str, Any] | None = None) -> str:
    """The parts the rules did not settle, for the reading that is made anyway. "" where there is nothing to ask."""
    out = []
    for d, row in zip(_things(owned), [r for r in read(owned, goal, idea) if r["map"]]):
        known = {x["module"] for x in row["modules"] if x["state"] != "open"}
        left = [x for x in d["map"]["modules"] if x["id"] not in known]
        if left:
            out.append(f"{d['thing']['id']}, {row['name']}: " + "; ".join(f"{x['id']} ({_short(x['name'])})" for x in left)
                       + (f". Already read, so leave out: {', '.join(sorted(known))}" if known else ""))
    return ASK + "\n".join(out) + "\n" if out else ""


def held(rows: Any, owned: dict[str, Any], said: str) -> list[dict[str, Any]]:
    """Of a model's rows those that name a module of that very map and quote words the person wrote."""
    from .request_reader import _flat

    known = {d["thing"]["id"]: {x["id"] for x in d["map"]["modules"]} for d in _things(owned)}
    words, out = _flat(said), {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or r.get("state") not in ("used", "out") or r.get("module") not in known.get(str(r.get("id")), set()):
            continue
        quote = " ".join(str(r.get("quote") or "").split())[:200]
        if len(_flat(quote)) < 2 or _flat(quote) not in words:
            continue
        out.setdefault((r["id"], r["module"]), {"id": r["id"], "module": r["module"], "state": r["state"], "quote": quote})
    return list(out.values())


def main(argv: list[str] | None = None) -> int:
    from . import builds

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("goal")
    ap.add_argument("--have", action="append", default=[])
    ns = ap.parse_args(argv)
    print(json.dumps(read(builds.owned_things([{"name": h, "condition": ""} for h in ns.have], ns.goal), ns.goal), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
