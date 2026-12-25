"""A rough sentence becomes a request a design can start from, with everything that was guessed said and changeable.

People type "make my old printer open the curtains". The readers that follow (``request_reader``, ``behaviour_reader``) only keep what a
request says in so many words, so a rough one gives them nothing to test and the designer everything to invent. Here a model writes down
what the person most likely means, one line at a time. HS keeps the two apart:

1. A line is the person's own only if it quotes their words, every figure in it is in those words and it says little more than they do.
   Every other line is an assumption.
2. A budget, a weight limit or a size limit is never assumed: HS would hold a design to a figure nobody gave.
3. It asks only when a wrong guess could hurt somebody or waste the whole build, at most two questions, each with an answer to accept.
4. Where the thing asked for is too big, dangerous or impossible, it says so and gives the nearest thing that can be made.

The person's words always stand first and unchanged in what the readers and the designer see (``request_text``).

    PYTHONPATH=src python -m hardware_splicer.idea_reader "keep my plants alive while I travel" [--have "old aquarium pump"]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Callable

from .request_reader import _DOLLAR, _figures, _flat, _loads

SCHEMA = "hardware_splicer.idea_reader.v1"
VERDICTS = ("as_asked", "smaller", "safer", "nearest", "no")
MAX_QUESTIONS, MAX_LINES = 2, 14
HEADING = "What HS takes this to mean (written by HS, not by the person; every line can be changed):"
PROMPT = """Below is what a person typed into a workshop program that designs small machines and gadgets from things people already own and cheap
parts. It is rough. The person is not an engineer, may know no figures, and must not be sent away to measure or read up on anything. Write
down what they most likely mean, complete enough that a designer can start and a tester can test it.

Answer with JSON only:
{{"language": "<the language they wrote in, e.g. en, zh-TW>",
 "title": "<what it is, 2 to 6 words, in their language>",
 "understood": "<one plain sentence in their language: what will be made and what it will do for them>",
 "verdict": "as_asked" | "smaller" | "safer" | "nearest" | "no",
 "verdict_why": "<unless as_asked: one or two plain sentences in their language: what will not be done and why, and what is made instead>",
 "lines": [{{"en": "<one sentence in English>", "says": "<the same sentence in their language>", "quote": "<their own words, copied exactly, if they
   say this whole line; null if you added anything>", "why": "<why this is the likely one, a few words, in their language>"}}],
 "questions": [{{"ask": "<short question in their language>", "why": "<what goes wrong if this is guessed wrongly, in their language>",
   "suggest": "<the careful answer, the one that is safe if nobody thinks about it, in their language>", "en": "<that answer as a full sentence in English>",
   "options": ["<other likely answers, in their language>"]}}],
 "later": ["<for smaller: what could follow once this works, in their language>"]{inside_form}}}

The lines, 5 to 12 of them, together make a complete request:
- What starts it: a time of day, a button, a sensor. What it then does, and what ends or stops it. Write the main job first.
- One behaviour in one sentence, in words a test can follow, with the figure in it: "At 07:00 it opens the curtain.", "When the soil is
  drier than 30 % it runs the pump for 10 seconds.", "When the curtain reaches the end switch the motor stops." Give ordinary household
  figures where they gave none: never "at the set time" or "when it is dark" but "At 08:00 and at 20:00", "below 50 lux". Prefer behaviour one small controller can do by itself, with no app, account or cloud.
- One line, one cause, one effect. The cause is something the machine notices: a time of day, a press, a reading above or below a figure, a
  number of minutes since then. Split a chain: "At 08:00 and at 20:00 it beeps and the light flashes." "When the button is pressed the
  beeping and the light stop." "When it has beeped for 10 minutes and nobody has pressed, it beeps louder." Say what it does, not how
  often it may ("at most once every 2 minutes"). Leave out what no one could
  see from outside (what it remembers, records or decides).
- What it does when something ordinary goes wrong: jammed, empty, the power was cut.
- Where it stands and what it acts on, with ordinary sizes ("The curtain is 1.5 m wide and light, on a rail."). Where it gets power, in
  one short line with one answer: "It runs from a bought 5 V USB adapter.", "It runs from a bought 12 V adapter." or, where there is no
  socket or it moves about, "It runs from its own battery for 1 hour." (as long as such a thing usually must) Never both, and say nothing else about mains or batteries: HS makes a
  test of every supply that is named. Never open or switch mains wiring. A thing that itself runs on mains (a kettle, a lamp, a big fan) stays
  whole: "A bought, approved smart plug switches the kettle."
- Which of the things they have is used, and for what. Do not say that any of them works: they are often broken. If they name no owned
  thing, say so plainly in one line: "I have no parts for it yet."
- Never assume a budget, a weight limit or a largest size. Those are only theirs to give.

The verdict:
- "as_asked": it can be made as they said. This is the usual one. Rough is not a reason for another verdict, and neither is a repair:
  then the lines say what the mended thing must do, how the fault is found first, and what is replaced.
- "smaller": far too big for one project. Pick the ONE piece that helps them most, make the lines about it, and put the rest in "later".
- "safer": as they said it, it could badly hurt somebody (mains on something touched, fire, gas, a child, a blade). Keep the purpose, change
  the means, and say what changed. Nothing made here gives anyone, person or animal, a shock however mild, or burns, cuts, traps or poisons:
  use light, sound, air, water or a barrier instead.
- "nearest": it cannot work (it would break physics, or it needs a thing nobody can make at home). Make the nearest thing that does work,
  for the same purpose and with what they have: who wants free power and owns a motor gets a pedal or wind generator that charges a phone, not
  a power meter.
- "no": only for a thing whose purpose is to hurt people or spy on somebody who does not know. No lines then.

A question is rare. Ask only if a wrong guess could hurt somebody or would waste the whole build, and only what the person can answer from
memory, at once, without opening or looking inside anything. Never ask for a measurement, a model number, a voltage, a budget, a place or a preference: assume the ordinary, decent
use and write it as a line. At most two. Nine requests in ten need none. Where the
careful answer is right whatever the truth is ("the crashed battery goes to recycling", "the old kettle is tested before use"), write it as a
line and ask nothing: a question is only for two answers that lead to two different machines.

Use short everyday words. No jargon in "understood", "says", "why" and "ask".

=== WHAT THEY TYPED ===
{goal}
=== WHAT THEY SAY THEY HAVE ===
{have}
=== WHAT HS KNOWS OF THOSE THINGS (true whatever they typed; plan with it, do not quote it) ===
{known}
{inside}=== END ==="""

_LIMIT = re.compile(r"\b(?:budget|cost|costs|spend|price|weigh\w*|no (?:bigger|larger|heavier) than|at most [\d.]+ ?(?:kg|g|mm|cm)\b|NT\$|US\$)", re.I)


def _one_line(value: Any, most: int) -> str:
    return " ".join(str(value or "").replace(_DOLLAR, "$").split())[:most]


def _digits(text: str) -> list[float]:
    """The figures written in digits; "3 AM" and "03:00" are both 3, and "7 pm" is 19 as well."""
    out = [float(m) for m in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(\d):00\b", r"\1", text))]
    return out + [float(m) + 12 for m in re.findall(r"\b(\d{1,2})(?::\d\d)?\s*p\.?m\b|(?:晚上|下午)\s*(\d{1,2})", text, re.I) for m in m if m and float(m) < 12]


_SMALL = {"with", "from", "that", "this", "when", "then", "they", "them", "their", "have", "will", "into", "until", "does", "make", "made", "used"}


def _tokens(text: str) -> set[str]:
    """What a line is about: the stems of its longer words, and for Chinese every two characters that stand together."""
    text = text.lower()
    return {w[:5].rstrip("s") for w in re.findall(r"[^\W\d_\u3400-\u9fff]{4,}", text) if w not in _SMALL} | {
        run[i:i + 2] for run in re.findall(r"[\u3400-\u9fff]+", text) for i in range(max(1, len(run) - 1))}


def _says_no_more(line: str, said: str) -> bool:
    """At least half of what the line is about is in the person's words: "a phone as a camera" does not say that it records motion."""
    about = _tokens(line)
    return not about or 2 * len(about & _tokens(said)) >= len(about)


def verify(said: str, data: dict[str, Any]) -> dict[str, Any]:
    """The model's lines held to the person's words (``said`` is the goal and the list of owned things)."""
    words = _flat(said)
    theirs = {*_figures(said), *_digits(said)}
    lines: list[dict[str, Any]] = []
    left_out: list[str] = []
    for row in (data.get("lines") if isinstance(data.get("lines"), list) else [])[:MAX_LINES * 2]:
        if not isinstance(row, dict) or not (en := _one_line(row.get("en"), 400)):
            continue
        quote = _one_line(row.get("quote"), 400)
        own = bool(quote) and len(_flat(quote)) >= 2 and _flat(quote) in words and all(f in theirs for f in _digits(en)) and _says_no_more(_one_line(row.get("says"), 400) or en, said)
        if not own and _LIMIT.search(en):
            left_out.append(en)
            continue
        lines.append({"id": f"a{len(lines) + 1}", "en": en, "says": _one_line(row.get("says"), 400) or en, "from": "said" if own else "assumed",
                      **({"quote": quote} if own else {"why": _one_line(row.get("why"), 240)})})
    questions = []
    for row in data.get("questions") if isinstance(data.get("questions"), list) else []:
        if isinstance(row, dict) and row.get("ask") and row.get("suggest"):
            questions.append({"id": f"q{len(questions) + 1}", "ask": _one_line(row["ask"], 300), "why": _one_line(row.get("why"), 300),
                              "suggest": _one_line(row["suggest"], 300), "en": _one_line(row.get("en"), 400) or _one_line(row["suggest"], 300),
                              "options": [_one_line(o, 160) for o in row.get("options") or [] if isinstance(o, str)][:4]})
    verdict = data.get("verdict") if data.get("verdict") in VERDICTS else "as_asked"
    if verdict == "no":
        lines, questions = [], []
    return {"language": _one_line(data.get("language"), 12) or "en", "title": _one_line(data.get("title"), 60),
            "understood": _one_line(data.get("understood"), 400), "verdict": verdict, "verdict_why": _one_line(data.get("verdict_why"), 600),
            "lines": lines[:MAX_LINES], "questions": questions[:MAX_QUESTIONS],
            "later": [_one_line(x, 200) for x in data.get("later") or [] if isinstance(x, str)][:5] if isinstance(data.get("later"), list) else [],
            "left_out": left_out}


def read(goal: str, have: str = "", *, known: list[str] | None = None, inside: str = "", ask: Callable[[str], Any] | None = None, model: str = "helium", account: str = "") -> dict[str, Any]:
    """``inside``: the question which parts of their devices the request uses (``request_parts.question``); the answer comes back unread under ``inside``."""
    from .request_parts import FORM

    if not goal.strip():
        raise ValueError("the idea must not be empty")
    if ask is None:
        from .salvage_judge import gemini_ask

        ask = gemini_ask(model, account, thinking="medium", timeout_s=600)
    base = {"schema_version": SCHEMA}
    try:
        reply = ask(PROMPT.format(goal=goal.strip(), have=have.strip() or "(nothing named)", known="\n".join(known or []) or "(nothing)", inside=inside, inside_form=FORM if inside else "").replace("$", _DOLLAR))
    except Exception as exc:  # no reading is a reported state; the request then goes on as it was typed
        return {**base, "ran": False, "why": f"no model answered ({type(exc).__name__}: {str(exc)[:200]})"}
    content = reply.get("text") or reply.get("content") or "" if isinstance(reply, dict) else str(reply or "")
    data = _loads(str(content).replace(_DOLLAR, "$"))
    if data is None or not (isinstance(data.get("lines"), list) and data["lines"] or data.get("verdict") == "no"):
        return {**base, "ran": False, "why": "the model's reply was not the JSON asked for"}
    got = verify(goal + "\n" + have, data)
    if got["verdict"] != "no" and not got["lines"]:
        return {**base, "ran": False, "why": "the model's reply held no usable line"}
    return {**base, "ran": True, **got, **({"inside": data.get("inside")} if inside else {})}


_PLAIN = (("A small controller runs it by itself, with no app, account or cloud.", "由一個小控制器自己運作，不需要 App、帳號或雲端。"),
          ("When the button is pressed it starts, and when it is pressed again it stops.", "按一下按鈕開始，再按一下停止。"),
          ("When the power is cut and comes back, it stays off until the button is pressed.", "停電後再來電時，它會保持關閉，直到有人按下按鈕。"),
          ("It runs from a bought 5 V USB adapter.", "使用買來的 5 V USB 變壓器供電。"),
          ("It stands indoors on a table or shelf.", "放在室內的桌子或架子上。"))


def plain(goal: str, have: list[str] | None = None) -> dict[str, Any]:
    """What can be said without any model, for when none answers in time: the person's own words, their things, and defaults that are plainly marked."""
    zh = bool(re.search(r"[\u3400-\u9fff]", goal))
    said = " ".join(goal.split())[:400]
    rows = [{"en": said, "says": said, "from": "said", "quote": said}]
    rows += [{"en": f"I have {h}.", "says": (f"我有：{h}。" if zh else f"I have {h}."), "from": "said", "quote": h} for h in have or []]
    rows += [{"en": en, "says": tw if zh else en, "from": "assumed", "why": "HS 的一般預設" if zh else "HS's usual default"} for en, tw in _PLAIN]
    return {"schema_version": SCHEMA, "ran": True, "plain": True, "language": "zh-TW" if zh else "en", "title": "", "understood": said, "verdict": "as_asked", "verdict_why": "",
            "lines": [{"id": f"p{i}", **r} for i, r in enumerate(rows, 1)], "questions": [], "later": [], "left_out": []}


def change(idea: dict[str, Any], lines: dict[str, str] | None = None, answers: dict[str, str] | None = None) -> dict[str, Any]:
    """The idea with the person's own changes: a line rewritten (or removed, if empty) and questions answered. What they write is theirs."""
    out = json.loads(json.dumps(idea))
    kept = []
    for row in out.get("lines") or []:
        new = (lines or {}).get(row["id"])
        if new is None or new.strip() == row["says"]:
            kept.append(row)
        elif new.strip():
            kept.append({"id": row["id"], "en": _one_line(new, 400), "says": _one_line(new, 400), "from": "said", "quote": _one_line(new, 400), "was": row["says"]})
    waiting = []
    for q in out.get("questions") or []:
        said = _one_line((answers or {}).get(q["id"]), 400)
        if not said:
            waiting.append(q)
            continue
        same = said == q["suggest"]
        kept.append({"id": q["id"], "en": q["en"] if same else f"{q['ask']} {said}", "says": said, "from": "said", "quote": said, "asked": q["ask"]})
    out["lines"], out["questions"] = kept, waiting
    return out


def request_text(said: str, idea: dict[str, Any] | None) -> str:
    """What the readers and the designer see: the person's words unchanged, then HS's lines under a heading that says whose they are."""
    # what comes from a map is no wish: it goes to the designer and the tests by its own way (``splice_facts``), and its prices are no budget
    if not idea or not idea.get("ran") or not (lines := [row for row in idea.get("lines") or [] if not row.get("inside")]):
        return said
    head = said + ("\n\n" + f"HS makes something else than was typed: {idea['verdict_why']}" if idea.get("verdict") in ("smaller", "safer", "nearest") and idea.get("verdict_why") else "")
    return head + f"\n\n{HEADING}\n" + "\n".join(f"- {row['en']}" for row in lines)


def brief_section(idea: dict[str, Any]) -> str:
    """Whose words are whose, for the designer: what is only assumed may turn out otherwise."""
    guessed = [r for r in idea.get("lines") or [] if r["from"] == "assumed" and not r.get("inside")]
    if not guessed:
        return ""
    return ("\n## What HS assumed\nThe person did not say these; HS did, so that there is something to design and test. Design for them as written, but make each one easy to "
            "change (a figure in one named place, an adjustable mount), and give in `design/assembly.md`, under \"Check these first\", those the person should look at before buying.\n"
            + "".join(f"- {r['en']}\n" for r in guessed))


def assumed(quote: str, idea: dict[str, Any] | None) -> bool:
    """Whether words a rule or a fact rests on are HS's assumption and not the person's."""
    q = _flat(quote)
    rows = [r for r in (idea or {}).get("lines") or [] if q and (q in _flat(r["en"]) or _flat(r["en"]) in q)]
    return bool(rows) and all(r["from"] == "assumed" for r in rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("idea")
    ap.add_argument("--have", default="")
    ap.add_argument("--model", default="helium")
    ap.add_argument("--account", default="")
    ns = ap.parse_args(argv)
    got = read(ns.idea, ns.have, model=ns.model, account=ns.account)
    print(json.dumps({**got, "request": request_text(ns.idea, got)}, indent=1, ensure_ascii=False))
    return 0 if got.get("ran") else 1


if __name__ == "__main__":
    sys.exit(main())
