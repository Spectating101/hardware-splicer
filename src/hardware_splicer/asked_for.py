"""What a request asks for, apart from what the person has, lacks and works with; and whether it is an object or only a board or a program.

A split keyboard with "slim halves, the cut edges covered" was read as a circuit board only, because no word of a list (enclosure, case, shell...) was in it;
"I have no 3D printer" made HS look for a donor with a 24 V supply; and "multimeter", one of the person's tools, set the keyboard beside multimeters
(23 Dec 2026). So the words about tools and belongings are put aside first, and a thing is an object unless what is asked for is itself a board,
a drawing or a program: nearly everything people ask HS for is something to hold, stand or hang somewhere.
"""
from __future__ import annotations

import re

_HAVE = re.compile(r"(?is)\b(?:i|we)\s+(?:already\s+)?(?:have|own)\s*:.*?(?:\n\s*\n|\Z)")
_WORKSHOP = r"(?:3[- ]?d[- ]?printers?|printers?|cnc(?:\s+(?:mill|router|machine))?|laser\s+cutters?|lathes?|mill|multimeters?|oscilloscopes?|soldering\s+(?:iron|station)s?|hot[- ]air(?:\s+(?:station|gun))?|tools?|workshop)"
_TOOLS = re.compile(
    # "I have no 3D printer", "without a laser cutter", "we don't own a CNC"
    r"\b(?:(?:have|has|own|got|with)\s+no|(?:do(?:es)?\s+not|don'?t|doesn'?t|can(?:no|')t)\s+(?:have|own|use)(?:\s+(?:a|an|any))?|without(?:\s+(?:a|an|any|my))?|lack(?:ing)?(?:\s+a)?|no\s+access\s+to(?:\s+a)?)"
    r"\s+(?:[\w-]+\s+){0,2}?" + _WORKSHOP + r"\b"
    # "my 3D printer", "I can use a laser cutter", "print it on the printer at work"; a broken one is a donor, not a tool
    r"|\b(?:(?:my|our)|(?:using|(?:can|could)\s+use|access\s+to|own|have)|(?:on|with)\s+(?:my|our))\s+(?:(?:a|an|the|my|our|only|basic|some)\s+)*(?!(?:[\w-]+\s+){0,2}(?:broken|dead|old|scrapped|retired|faulty|junk|spare)\b)"
    r"(?:(?!no\b)[\w-]+\s+){0,2}?(?!printer\b)" + _WORKSHOP + r"\b(?!\s+(?:into|needs?|that|which|is|has)\b)(?:\s*:[^.\n]*)?"
    r"|\bonly\s+(?:[\w-]+\s+){0,3}tools?\b(?:\s*:[^.\n]*)?", re.I)

_BOARD = r"(?:(?:rp2\d+|esp32\S*|esp8266|stm32\S*|atmega\S*|arduino)\s+boards?|pcbs?|circuit\s+boards?|printed\s+circuits?|(?:[\w-]+\s+)?(?:carrier|breakout|adapt[eo]r|expansion|driver|dev(?:elopment)?|controller|sensor|main|daughter|power)\s+boards?|(?:cm[45]|compute\s+module(?:\s+\d)?|pi|pico|arduino|uno|esp32\S*|stm32\S*)\s+(?:carrier|shield|hat)|breakouts?|schematics?|gerbers?|board\s+layouts?|(?:kicad|altium)\s+(?:boards?|projects?|files?|schematics?|layouts?))"
_PROGRAM = r"(?:firmware|sketch|program(?:me)?s?|ladder\s+logic|structured\s+text|source\s+code|code|software|library|script|device\s+driver)"
# the board or the program is the thing itself, not the first half of one: "a PCB holder", "a code lock", "a library shelf"
_END = r"\b(?=\s*(?:$|[^\w\s])|\s+(?:for|that|to|which|so|of|in|on|and|or|with|from|only|using|running|based|between|at|as|driving|where|when|without|around|per|by|because|if|is|must|should|needs?)\b)"
_ASK = re.compile(r"\b(?:design|make|build|draw|create|lay\s?out|route|write|develop|program|need|want|order|review|fix|update|port|redesign|looking\s+for)\b(?:\s+(?:me|us|up|out|to\s+(?:make|build|have|design|write)))*\s+"
                  r"(?P<thing>(?:[\w/.+-]+\s+){0,9}?)(?P<kind>" + _BOARD + "|" + _PROGRAM + ")" + _END, re.I)
# between the verb and the board there is another thing the board belongs to: "a lamp with a driver board"
_OTHER = re.compile(r"\b(?:with|that|which|using|from|out\s+of|and|for|has|have|having|including|whose|where|on|in|into|to|around)\b", re.I)
_BARE = re.compile(r"\b(?:just|only|merely)\s+(?:the\s+|a\s+)?(?:bare\s+)?" + "(?:" + _BOARD + "|" + _PROGRAM + r"|board)\b|\b(?:pcb|board|firmware|code)[- ]only\b|\bbare\s+(?:board|pcb)\b"
                   r"|\b(?:no|without(?:\s+an?)?|not\s+need\s+(?:an?|any))\s+(?:enclosure|case|housing|mechanical\s+(?:parts?|design))\b", re.I)
_BODY = re.compile(r"\b(?:enclosures?|housings?|cases?(?<!in case)|shells?|chassis|3[- ]?d[- ]?print(?:ed|able)?|clam\s?shell|hand[- ]?held|wearable|pocket[- ]?sized?|box(?:es)?\s+(?:for|to|around)|in\s+an?\s+(?:[\w-]+\s+){0,2}(?:box|case))\b", re.I)


def wanted(text: str) -> str:
    """The request without the person's belongings and tools: what is left is about the thing itself."""
    return _TOOLS.sub(" ", _HAVE.sub(" ", text))


def only(text: str) -> str | None:
    """``board`` or ``program`` where that is all the request asks for, None where it asks for an object."""
    asked = wanted(text)
    bare = _BARE.search(asked)
    if _BODY.search(_BARE.sub(" ", asked)):
        return None
    first = _ASK.search(asked)
    if first is not None and re.search(r"\b(?:make|build|design|create|want|need)\b(?!\s+(?:you|someone|somebody|help)\b)", asked[:first.start()], re.I):
        return None  # something else is asked for before the board or the program
    if first is None or _OTHER.search(first["thing"]):
        # no verb: "RP2040 carrier board with USB-C", "Firmware for my clock"
        first = re.match(r"\s*(?:(?:an?|the|my|our)\s+)?(?P<thing>(?:[\w/.+-]+\s+){0,7}?)(?P<kind>" + _BOARD + "|" + _PROGRAM + ")" + _END, asked, re.I)
        if first is None or _OTHER.search(first["thing"]) or re.search(r"\b(?:design|make|build|draw|create|write|need|want)\b", first["thing"], re.I):
            return ("program" if re.search(_PROGRAM, bare[0], re.I) else "board") if bare and re.search(_BOARD + "|" + _PROGRAM + r"|\bboard\b", bare[0], re.I) else None
    return "program" if re.fullmatch(_PROGRAM, first["kind"], re.I) else "board"
