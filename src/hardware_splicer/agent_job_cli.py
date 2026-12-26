"""hs-job: a strong agent's workshop. From a sentence to a design that was tested, disputed and read by somebody else.

  hs-job new FOLDER "what is wanted" [--have "a dead router: adapter works"] [--budget 1500] [--rules rules.json | --reader]
  hs-job tools find WORDS | show TOOL      hs-job help [TOPIC]      hs-job use TOOL '{"json": "arguments"}'
  hs-job map-device "Casio XJ-A142" [--look]   have a device HS has no map of looked up (Claude on the owner's plan, ten to forty minutes)
  hs-job price "MOSFET 模組" "蜂鳴器 5V" [--shop ruten|pchome|lcsc]     products with price and page
  hs-job worth [DESIGN FOLDER] [--fields worth.json]      what one costs, what a finished one fetches, who wants it, and a verdict; a wish too
  hs-job before-buying [DESIGN FOLDER] [--read]                             the last look before money is spent; any folder
  hs-job photo MODEL.step PICTURE.jpg BODY [BODY ...] [--box 0.1,0.2,0.9,0.8] your model of a real part beside its photograph, same angle
  hs-job check [files parts power wiring firmware fit model rules r1 ...]     seconds; where, how far off, what would pass
  hs-job run                               the whole suite; repeats only what the changed files touch
  hs-job dispute r3 "why the test is wrong"      hs-job ruling D1 answer.json --by "who read it" | --ask
  hs-job change "new words" | --replace OLD NEW | --budget N | --rules FILE
  hs-job set ring.bore=155                 one figure of the design: model, drawings, cutting files, list, guide and checks follow; hs-job sizes
  hs-job playback                          what HS's simulation did, moment by moment, with the bodies of the model it concerns; any folder with rules and a design
  hs-job review      hs-job reading answer.md --by "who read it"    hs-job answer R1-2 mended|no-fault|left-open "why"
  hs-job picture     hs-job status     hs-job keep --summary "what it is and does"

Run it in the job folder, or give --job FOLDER. --json prints the whole answer. Start: docs/AGENT_WORKSHOP.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import agent_job as aj, agent_job_rulings as rl


def _json_arg(text: str) -> Any:
    raw = Path(text[1:]).read_text(encoding="utf-8") if text.startswith("@") else text
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise aj.JobError(f"not JSON: {exc}") from None


def _file(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise aj.JobError(f"cannot read {path}: {exc.strerror}") from None


def _rules(path: str | None) -> dict[str, Any] | None:
    if path is None:
        return None
    from .agent_job_rulings import answer_json

    got = answer_json(_file(path))
    if not isinstance(got.get("rules"), list):
        raise aj.JobError(f"{path} has no \"rules\" list; hs-job help rules has the form")
    return got


def _have(rows: list[str]) -> list[dict[str, str]]:
    """"Xiaomi 4C = wifi router: adapter works": the thing, what kind it is where its name does not say, and its state."""
    out = []
    for name, _, rest in (r.partition(":") for r in rows):
        name, _, kind = name.partition("=")
        out.append({"name": name.strip(), "condition": rest.strip(), **({"kind": kind.strip()} if kind.strip() else {})})
    return out


def _reader(wanted: bool) -> Any:
    from . import builds

    return builds.read_rules if wanted else None


# ------------------------------------------------------------------------------------------------------- as text

def _wrong(rows: list[dict[str, Any]]) -> list[str]:
    out = []
    for r in rows:
        out.append(f"WRONG [{r['check']}] {r['wrong']}")
        out += [f"    {k}: {r[f]}" for k, f in (("where", "where"), ("off by", "off_by"), ("passes when", "passes_when"), ("the request says", "quote")) if r.get(f) and r[f] not in r["wrong"]]
    return out


def say_new(o: dict[str, Any]) -> list[str]:
    out = [f"{o['title']}: {o['job']}", f"brief.md ({o['brief_words']} words) is the place to start.", ""]
    out += [(f"{h['name']}: HS has nothing about a thing of this kind." if h["kind"] == "other" else f"{h['name']}: {h['say']}. {h['note'] if h.get('note') else ''}".strip()) if h["sure"] else f"{h['name']}: HS is not sure what this is. {h['ask']} Say it: --have \"{h['name']} = {h['choices'][0]}: ...\"" if h["choices"] else f"{h['name']}: HS does not know this; its parts and ratings are unknown."
            for h in o.get("have") or []] + ([""] if o.get("have") else [])
    out += ["HS will test:"] + [f"  {r['id']}: {r['says']}" for r in o["rules"]] if o["rules"] else [f"NO RULES, so nothing the machine does is tested: {o['rules_missing']}.", "Write them (hs-job help rules), then: hs-job change --rules rules.json"]
    out += [f"  not tested: \"{n.get('quote', '')}\" ({n.get('why', '')})" for n in o["not_tested"]]
    out += ["Held to:"] + [f"  {r['says']}" + (f"  [{r['from']}]" if r["from"].startswith("HS") else "") for r in o["limits"]]
    return out + ([o["self_check"]] if o.get("self_check") else [])


def say_check(o: dict[str, Any]) -> list[str]:
    out = _wrong(o["wrong"])
    for name, r in (o.get("rules") or {}).items():
        out += [*([""] if out else []), f"{name}: {r['result']}. {r['says']}" + (f" ({r['why']})" if r.get("why") and r["result"] != "failed" else ""), *(r.get("moments") or [])]
    out += [""] if out else []
    if o.get("parts"):
        p = o["parts"]["prices"]
        out.append(f"parts: NT${o['parts']['total_ntd'] or 0:,} in {o['parts']['lines']} lines; {p['found at a shop']} prices seen at a shop, {p['estimates']} estimates" + (f", {len(p['link not opened yet'])} links not opened yet (hs-job run opens them)" if p["link not opened yet"] else ""))
    out += [f"rail {r['rail']}: draws {r['draws_a']:g} A" + (f" of {r['feeds_a']:g} A" if r["feeds_a"] is not None else "") + f", most of it {r['most']}" for r in o.get("rails") or []]
    if sim := (o.get("power") or {}).get("power_sim"):
        out.append(f"supply: {sim['vout_min']} to {sim['vout_max']} V, allowed {sim['bounds_v'][0]} to {sim['bounds_v'][1]} V")
    out += [f"memory {k}: " + ", ".join(f"{a} {b:.0%}" if a.endswith("share") else f"{a} {b}" for a, b in v.items()) for k, v in (o.get("memory") or {}).items()]
    if o["fine"]:
        out.append("fine: " + ", ".join(o["fine"]))
    out += [f"cannot tell: {u}" for u in o["not_told"]]
    return [*out, f"{len(o['wrong'])} wrong, in {o['seconds']:g} s. {o['note']}."]


def say_bought(o: dict[str, Any]) -> list[str]:
    """The answer of a check that was read (``buy_check``)."""
    out = [f"Checked {o['at']}, read by {o['read_by']}." if o["read_by"] else f"ONLY HS'S RULES LOOKED AT THIS, and most errors are found by reading. {o['why_not_read']}", f"\nWRONG: {len(o['wrong'])}" if o["wrong"] else "\nNothing found, which is not a pass."]
    for i, f in enumerate(o["wrong"], 1):
        out += [f"{i}. {f['title']}" + ("" if f["sure"] == "certain" else "  (likely, look yourself)"), *([f"   {f['what']}"] if f["what"] else []), f"   seen: {f['where']['says']}{' ' + f['where']['link'] if f['where'].get('link') else ''}" + (f": {f['words']}" if f["words"] else "") + ("" if f["found_again"] else "  (HS did not find these words again)"),
                *([f"   instead: {f['instead']}"] if f["instead"] else []), *([f"   costs: {f['costs']}"] if f["costs"] else []), *(f"   HS's rules say of this part too: {a}" for a in f.get("also", [])), *([f"   found by a rule; Claude held the part as right: {f['claude_thinks']}"] if f.get("claude_thinks") else [])]
    out += ["\nNOT CHECKED:", *(f"- {u['what']}: {u['why']}" for u in o["not_checked"])] if o["not_checked"] else []
    out += ["\nMOST LIKELY TO MAKE IT FAIL:", *(f"{i}. {m['what']}" + (f" {m['why']}" if m.get("why") else "") + (f"\n   test: {m['test']}" if m.get("test") else "") + (f" ({m['costs']})" if m.get("costs") else "") for i, m in enumerate(o["may_fail"], 1))] if o["may_fail"] else []
    out += [f"\nREAD {name}: {at}" for name, at in o["reading"].items()] if not o["read_by"] else []
    return [*out, f"\n({o['seconds']} s" + (f"; Claude read {o['took']['read']:,} tokens and wrote {o['took']['written']:,}" if o["took"] else "") + f") {o['claim_boundary']}"]


def say_before(o: dict[str, Any]) -> list[str]:
    if o.get("schema") == "hs.buy_check.v1":
        return say_bought(o)
    if o.get("why"):
        return [o["why"]]
    out = ["What will most likely make it fail, by the guide itself:", *(f"  {i}. {r}" for i, r in enumerate(o["risks"], 1))] if o["risks"] else []
    out += _wrong(o["wrong"]) + [f"look  {s}" for s in o["look"]] + [f"not read: {s}" for s in o["not_read"]]
    out += [f"\nREAD {name}: {at}" for name, at in o["reading"].items()]
    return [*out, "\nMost errors are found by reading these three, not by rule: each bought part beside its page and pictures, the joints, the order. Do it, or give each to a fresh sub-agent.", f"({o['seconds']} s) {o['claim_boundary']}"]


def say_run(o: dict[str, Any]) -> list[str]:
    if o.get("running"):
        return [f"running for {o.get('seconds_so_far', 0):g} s; {o['note']}"]
    if "standing" not in o:
        return ["; ".join(o.get("failures") or ["no result"])]
    out = [("PASSES" if o["ok"] else f"DOES NOT PASS: {len(o['failures'])} failure(s)") + f", in {o['seconds']:g} s ({o['where']}" + (")" if o["new_steps"] is None else f"; {o['new_steps']} slow steps were new, the rest had not changed)"), *(f"- {f}" for f in o["failures"])]
    out[:0] = ["No test of HS covers these; try them first:", *(f"  {i}. {r}" for i, r in enumerate(o["risks"], 1))] if o.get("risks") else []
    out += [o["prices_put_in"]] if o.get("prices_put_in") else []
    out += [f"  {r['id']} {r['result']}: {r['says']}" + (f" ({r['why']})" if r.get("why") else "") for r in o["rules"]]
    out += [f"  set aside, so not tested: {s['said'][:160]} ({s['case']}, {s['by']})" for s in o["set_aside"]]
    out += [f"  not tested: \"{n.get('quote', '')}\" ({n.get('why', '')})" for n in o["not_tested"]]
    return [*out, *say_status(o["standing"])]


def say_status(o: dict[str, Any]) -> list[str]:
    return [f"Standing: {o['says']}. {o['why'][0].upper() + o['why'][1:]}."]


def say_change(o: dict[str, Any]) -> list[str]:
    r = o["rules"]
    out = [f"NEW {x['id']}: {x['says']}" for x in r["new"]] + [f"CHANGED {x['id']}: {x['was']}  ->  {x['now']}" for x in r["changed"]] + [f"GONE {x['id']}: {x['says']}" + (f"  (NOT CARRIED OVER: {x['not_carried_over']})" if x.get("not_carried_over") else "") for x in r["gone"]]
    out += [f"LIMIT {x['what']}: {x['was'] or 'none'}  ->  {x['now'] or 'none'}" for x in o["limits"]["changed"]]
    out += ["the same: " + ", ".join(r["same"])] if r["same"] else []
    out += ["files that speak of it: " + ", ".join(o["files"])] if o["files"] else []
    out += ["signals to bind in machine.json: " + ", ".join(o["signals_to_bind"])] if o["signals_to_bind"] else []
    out += [f"NOT COVERED by any rule: \"{q}\"" for q in o["not_covered"]] + ([f"rulings that no longer count: {', '.join(o['rulings_dropped'])}"] if o["rulings_dropped"] else [])
    return [*(out or ["nothing the tests look at has changed"]), f"next: {o['next']}"]


def say_reading(o: dict[str, Any]) -> list[str]:
    return [f"{o['review']} by {o['by']}: {o['blocking']} blocking of {len(o['findings'])}. {o['summary']}", *(line for f in o["findings"] for line in (f"{f['id']}{' BLOCKING' if f['blocking'] else ''} {f['where']}: {f['claim']}", *([f"    would mend it: {f['would_mend']}"] if f["would_mend"] else []))), o["next"]]


def _plain(o: Any) -> list[str]:
    if isinstance(o, dict):
        return [f"{k.replace('_', ' ')}: {v if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False)}" for k, v in o.items()]
    return [str(o)]


MOST_CHARS = 9000


def outline(value: Any, depth: int = 0) -> list[str]:
    """Data as an indented list: what a row holds on one line where it fits, nothing for what is empty."""
    pad = "  " * depth
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if v in (None, "", [], {}) or k in ("schema", "schema_version", "claim_boundary"):
                continue
            flat = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
            out += [f"{pad}{k}: {flat}"] if not isinstance(v, (dict, list)) or len(flat) < 150 else [f"{pad}{k}:", *outline(v, depth + 1)]
        return out
    if isinstance(value, list):
        return [line for v in value for line in ([f"{pad}- " + json.dumps(v, ensure_ascii=False)] if len(json.dumps(v, ensure_ascii=False)) < 150 or not isinstance(v, (dict, list)) else [f"{pad}-", *outline(v, depth + 1)])]
    return [f"{pad}{value}"]


def offer(r: Any) -> str | None:
    """A shop's product on one line: price, delivery, name, page; where the price goes by variant, the cheapest of them on a second line."""
    if not isinstance(r, dict) or not isinstance(r.get("ntd"), list) or not r.get("page"):
        return None
    low, high = min(r["ntd"]), max(r["ntd"])
    brings = f" + {float(r['delivery_ntd']):g} delivery" if r.get("delivery_ntd") else ""
    kinds = sorted((v for v in r.get("variants") or [] if v.get("ntd")), key=lambda v: v["ntd"])[:6] if high > low else []
    return (f"NT${low:g}{f' to {high:g}' if high > low else ''}{brings}  {r.get('name')}  {r['page']}" + ("  SOLD OUT" if r.get("stock") == 0 else "")
            + ("\n    by variant: " + "; ".join(f"{v['name']} NT${v['ntd']:g}" for v in kinds) if kinds else ""))


def say_price(o: dict[str, Any]) -> list[str]:
    out = []
    for words, got in o["asked"].items():
        rows = got.get("result") if isinstance(got.get("result"), list) else (got.get("result") or {}).get("lines") if isinstance(got.get("result"), dict) else None
        out += [f"{words}:" + ("" if rows else f" {got.get('error') or got.get('summary') or 'nothing found'}"), *(f"  {offer(r) or json.dumps(r, ensure_ascii=False)[:260]}" for r in rows or [])]
    return [*out, "Copy a page into the line's `source` and its price into `unit_price_ntd`; a range is by variant. hs-job run opens the pages again."]


def say_use(o: dict[str, Any]) -> list[str]:
    if o.get("error"):
        return [f"REFUSED: {o['error']}"]
    unknown = isinstance(o.get("result"), dict) and o["result"].get("found") is False
    out = [("ok: " if o.get("ok") else "" if unknown else "NOT OK: ") + str(o.get("summary") or ""), *(f"  problem: {p}" for p in o.get("problems") or [])]
    out += ["wrote: " + ", ".join(o["files_written"])] if o.get("files_written") else []
    body = "\n".join(outline(o.get("result")))
    out += [body if len(body) <= MOST_CHARS else body[:MOST_CHARS].rsplit("\n", 1)[0] + "\n... cut here; --json has all of it"] if body else []
    return [*out, *([f"({o['claim_boundary']})"] if o.get("claim_boundary") else [])]


def say_worth(o: dict[str, Any]) -> list[str]:
    from . import worth_case

    return worth_case.say(o)


def say_map(o: dict[str, Any]) -> list[str]:
    from . import map_maker

    return map_maker.say(o)



def say_set(o: dict[str, Any]) -> list[str]:
    from . import design_sizes as ds

    return ds.say(o)


def say_sizes(o: dict[str, Any]) -> list[str]:
    from . import design_sizes as ds

    return ds.say_look(o)


def say_photo(o: dict[str, Any]) -> list[str]:
    if o.get("error"):
        return [f"NOT DRAWN: {o['error']}", *([f"the model's bodies: {', '.join(o['bodies'])}"] if o.get("bodies") else [])]
    return [o["sheet"], f"{len(o['outline'])} angle(s); the outlines agree {', '.join(f'{round(v * 100)}' for v in o['outline'])} of 100", o["look"]]


SAY = {"photo": say_photo, "worth": say_worth, "set": say_set, "sizes": say_sizes, "price": say_price, "use": say_use, "new": say_new, "check": say_check, "before-buying": say_before, "map-device": say_map, "run": say_run, "status": say_status, "change": say_change, "reading": say_reading}


# -------------------------------------------------------------------------------------------------------- the command

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="hs-job", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True, metavar="COMMAND")

    def add(name: str, says: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=says, description=says)
        p.add_argument("--job", default=".", help="the job folder (default: where you are)")
        p.add_argument("--json", action="store_true", help="print the whole answer as JSON")
        return p

    p = add("new", "make a job folder: a short brief, HS's tests, a machine.json to fill in")
    p.add_argument("folder")
    p.add_argument("goal", help="what is wanted, in plain words, or @file")
    p.add_argument("--have", action="append", default=[], metavar="NAME[= KIND][: CONDITION]", help="a thing the person owns, as it is named on it; repeat it. = KIND where HS asks what it is")
    p.add_argument("--budget", type=float, help="NT$ for parts")
    p.add_argument("--title", default="")
    p.add_argument("--rules", metavar="FILE", help="what the machine must do, as hs-job help rules says ('-' reads it from the pipe)")
    p.add_argument("--rules-by", default="the designing agent", help="who wrote the rules")
    p.add_argument("--reader", action="store_true", help="have a model write the rules (Gemini, in the owner's browser; minutes)")
    p.add_argument("--no-self-check", action="store_true", help="do not prove first that HS's tests catch planted faults (saves about a minute)")
    p = add("tools", "find WORDS: which tool or page fits; show TOOL: its inputs")
    p.add_argument("what", choices=("find", "show"))
    p.add_argument("words", nargs="+")
    p = add("help", "a how-to page")
    p.add_argument("topic", nargs="?")
    p = add("use", "run one of HS's tools on this job")
    p.add_argument("tool")
    p.add_argument("args", nargs="?", default="{}", help="JSON, or @file.json")
    p = add("map-device", "have a device HS has no map of looked up: what is inside, what each part needs, what it runs without, what it can become. A fresh Claude reads the maker's papers, teardowns and forums on the owner's plan, where he turned that on")
    p.add_argument("name", help="the name and number on the device")
    p.add_argument("--kind", default="", help="what it is, where its name does not say (projector, phone ...)")
    p.add_argument("--look", action="store_true", help="only say how far it is")
    p = add("price", "real products with price and page, for several things at once")
    p.add_argument("words", nargs="+", help="each in quotes; Chinese words find more")
    p.add_argument("--shop", default="ruten", choices=("ruten", "pchome", "lcsc"))
    p.add_argument("--limit", type=int, default=4)
    p = add("worth", "what it is worth: costs, what a finished one fetches, who wants it, what is left, and a verdict by rule; any folder, or a wish; hs-job help worth has the form")
    p.add_argument("folder", nargs="?", default="", help="a design's folder (default: where you are)")
    p.add_argument("--fields", metavar="FILE", help="what you found, in fields ('-' reads the pipe): put into the folder's worth.json; without a folder it is answered as a wish")
    p.add_argument("--offline", action="store_true", help="read only what is written down, open no page")
    p = add("check", "quick answers about the design; never a verdict")
    p.add_argument("what", nargs="*", help="files parts power heat wiring firmware fit model guide form board buying, rules, or r1 r2 ...")
    p = add("photo", "your 3D model of a bought or real part drawn beside a photograph of it, from the photograph's own angle; open the sheet and look")
    p.add_argument("model", help="STEP or GLB")
    p.add_argument("picture", help="the part whole, on a plain ground")
    p.add_argument("bodies", nargs="+", help="names of the bodies that are this part")
    p.add_argument("--box", default="", help="where in the picture: left,top,right,bottom, each 0 to 1")
    p.add_argument("--out", default="", help="where the sheet goes; else beside the picture")
    p = add("before-buying", "the last look at a finished design, any folder, no job needed: what nobody has tried, each bought part beside its shop page, screws, glue, steps")
    p.add_argument("folder", nargs="?", default="", help="the folder with the parts list and the steps (default: this job's design)")
    p.add_argument("--offline", action="store_true", help="read only the shop pages that are kept")
    p.add_argument("--read", action="store_true", help="have a fresh Claude read it all (the owner's plan, where he turned that on; minutes)")
    p = add("run", "the whole suite")
    p.add_argument("--colab", action="store_true", help="on a Colab machine (python scripts/colab_suite.py start first)")
    p = add("dispute", "say that one of HS's tests is wrong; somebody else decides")
    p.add_argument("what")
    p.add_argument("why")
    p = add("ruling", "hand in what the reader of a disputed test decided")
    p.add_argument("case")
    p.add_argument("answer", nargs="?", help="a file with the reader's JSON ('-' reads the pipe)")
    p.add_argument("--by", default="", help="who read it")
    p.add_argument("--ask", metavar="WHO", nargs="?", const=rl.BEST, help="have HS ask: the best it can reach, or claude, opus, neon, helium")
    p = add("change", "the request changes; shows what that touches")
    p.add_argument("words", nargs="?", default="", help="a sentence to add")
    p.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"))
    p.add_argument("--budget", type=float)
    p.add_argument("--title", default="")
    p.add_argument("--have", action="append", metavar="NAME[= KIND][: CONDITION]", help="what the person owns, the whole list anew")
    p.add_argument("--rules", metavar="FILE", help="rules for the whole new request, or for the new words only")
    p.add_argument("--rules-by", default="")
    p.add_argument("--reader", action="store_true", help="have a model read the new request")
    p = add("set", "change a figure of the design (sizes.json) and make all that hangs on it again; any folder, no job needed")
    p.add_argument("figures", nargs="*", metavar="NAME=FIGURE", help="none: make everything again as the file has it")
    add("holes", "write the guide's table of holes from design/drilling.json, so that the two cannot differ")
    add("playback", "write playback.json: each rule's run in HS's simulation as times, values and faults, for the 3D view")
    add("sizes", "the figures of the design, what follows from them, and which pieces are not in the file yet")
    p = add("review", "write the pack for a reader who did not design this")
    p.add_argument("--ask", metavar="WHO", nargs="?", const=rl.BEST, help="have HS ask instead: the best it can reach, or claude, opus, neon, helium")
    p.add_argument("--anyway", action="store_true", help="although the design fails its suite")
    p = add("reading", "hand in the reader's answer")
    p.add_argument("answer", help="a file ('-' reads the pipe)")
    p.add_argument("--by", required=True, help="who read it")
    p = add("answer", "your answer to one finding")
    p.add_argument("finding")
    p.add_argument("how", choices=("mended", "no-fault", "left-open"))
    p.add_argument("why")
    add("findings", "the findings of the last reading and your answers")
    add("picture", "a picture of the 3D model, to look at and for the app")
    add("status", "where the design stands")
    add("refresh", "write HS's tests again as HS writes them today")
    p = add("keep", "turn the folder into a project in the app")
    p.add_argument("--summary", default="", help="what it is and does, one or two plain sentences")
    p.add_argument("--title", default="")
    p.add_argument("--only-write", action="store_true", help="write project.json and do not bring it into the app")
    return ap


def do(ns: argparse.Namespace) -> Any:
    from . import agent_job_checks as checks, agent_job_help as hlp, agent_job_keep as kp

    if ns.do == "new":
        goal = _file(ns.goal[1:]) if ns.goal.startswith("@") else ns.goal
        checks.use_cache()
        return aj.new(ns.folder, goal, have=_have(ns.have), budget_ntd=ns.budget, title=ns.title, rules=_rules(ns.rules), rules_by=ns.rules_by if ns.rules else "", reader=_reader(ns.reader), self_check=not ns.no_self_check)
    if ns.do == "tools":
        if ns.what == "show":
            return "\n".join(hlp.show(w) for w in ns.words)
        return hlp.find(" ".join(ns.words))
    if ns.do == "help":
        try:
            job = aj.folder(ns.job)
        except aj.JobError:
            job = None
        return hlp.topic(ns.topic, job) if ns.topic else "\n".join(f"{n:<9} {says}" for n, (says, _) in hlp.TOPICS.items())
    if ns.do == "use":
        return hlp.use(ns.job, ns.tool, _json_arg(ns.args))
    if ns.do == "price":
        return {"asked": {w: hlp.use(ns.job, "hs_price_parts", {"query": w, "limit": ns.limit, **({"shop": ns.shop} if ns.shop != "lcsc" else {})}) for w in ns.words}}
    if ns.do == "worth":
        from . import worth_case as wc

        try:
            fields = _json_arg(_file(ns.fields)) if ns.fields else None
            if fields is not None and not ns.folder:
                return wc.of_fields(fields, None, not ns.offline)
            if fields is not None:
                wc.hand_in(ns.folder, fields)
            return wc.of_folder(ns.folder or ns.job) if ns.offline else wc.look_up_folder(ns.folder or ns.job)
        except wc.BadWorth as exc:
            raise aj.JobError(str(exc)) from None
    if ns.do == "map-device":
        from . import map_maker

        if ns.look:
            return map_maker.look(ns.name)
        try:
            # it stays until it is done: the reading lives in this program
            return map_maker.start(ns.name, ns.kind or None, wait_s=3 * map_maker.TIMEOUT_S)
        except ValueError as exc:
            raise aj.JobError(str(exc)) from None
    if ns.do == "check":
        return checks.check(ns.job, ns.what)
    if ns.do == "photo":
        from . import photo_match

        return photo_match.of_file(ns.model, ns.bodies, ns.picture, ns.box.split(",") if ns.box else None, ns.out or None)
    if ns.do == "before-buying":
        from . import before_buying

        checks.use_cache()
        folder = Path(ns.folder).expanduser() if ns.folder else aj.folder(ns.job) / "design"
        if ns.read:
            from . import buy_check

            try:
                return buy_check.check(folder, buy_check.beside(folder), ask=not ns.offline)
            except ValueError as exc:
                raise aj.JobError(str(exc)) from exc
        return before_buying.write(folder, ask=not ns.offline)
    if ns.do == "run":
        return checks.run(ns.job, colab=ns.colab)
    if ns.do == "dispute":
        return rl.dispute(ns.job, ns.what, ns.why)
    if ns.do == "ruling":
        if ns.ask:
            job = aj.folder(ns.job)
            text, who = rl.ask((job / "disputes" / ns.case.upper() / "case.md").read_text(encoding="utf-8"), ns.ask)
            return rl.ruling(job, ns.case, text, who, asked_by_hs=True)
        return rl.ruling(ns.job, ns.case, _file(ns.answer or "-"), ns.by)
    if ns.do == "change":
        return aj.change(ns.job, add=ns.words, replace=tuple(ns.replace) if ns.replace else None, budget_ntd=ns.budget, have=_have(ns.have) if ns.have else None, rules=_rules(ns.rules), rules_by=ns.rules_by, reader=_reader(ns.reader), title=ns.title)
    if ns.do == "holes":
        from . import drilling

        try:
            return drilling.write_table(aj.folder(ns.job) / "design")
        except drilling.BadSheet as exc:
            raise aj.JobError(str(exc)) from None
    if ns.do == "playback":
        from . import playback

        try:
            return playback.say(playback.write(Path(ns.job or ".")))
        except ValueError as exc:
            raise aj.JobError(str(exc)) from None
    if ns.do in ("set", "sizes"):
        from . import design_sizes as ds

        try:
            if ns.do == "sizes":
                return ds.look(ns.job)
            if odd := [f for f in ns.figures if "=" not in f]:
                raise ds.SizesError(f"'{odd[0]}': write it as ring.bore=155")
            return ds.change(ns.job, dict(f.split("=", 1) for f in ns.figures))
        except (ds.SizesError, RuntimeError, TimeoutError) as exc:
            raise aj.JobError(str(exc)) from None
    if ns.do == "review":
        out = rl.review(ns.job, ns.anyway)
        if ns.ask:
            home = Path(out["pack"])
            more = "".join(f"\n\n=== {n} ===\n{(home / n).read_text(encoding='utf-8')}" for n in ("tested.md", "claims.md") if (home / n).is_file())
            text, who = rl.ask(Path(out["prompt"]).read_text(encoding="utf-8") + more, ns.ask, files=home)
            return rl.reading(ns.job, text, who, asked_by_hs=True)
        return out
    if ns.do == "reading":
        return rl.reading(ns.job, _file(ns.answer), ns.by)
    if ns.do == "answer":
        return rl.answer(ns.job, ns.finding, ns.how, ns.why)
    if ns.do == "findings":
        read = [r for r in rl.rounds(aj.folder(ns.job)) if r.get("read")]
        return read[-1]["findings"] if read else []
    if ns.do == "picture":
        return kp.picture(ns.job)
    if ns.do == "status":
        job = aj.folder(ns.job)
        return {**aj.standing(job), **({"running": now} if (now := checks.running(job)) else {})}
    if ns.do == "refresh":
        from .prompt_to_job import refresh_suite

        job = aj.folder(ns.job)
        done = refresh_suite(job)
        if not (job / aj.META).is_file():  # a folder some other part of HS made
            spec = aj.load(job / "job_spec.json") or {}
            aj.save(job / aj.META, {"schema": aj.SCHEMA, "title": spec.get("title"), "goal": spec.get("prompt"), "have": []})
            if not (job / aj.REQUEST).is_file():
                (job / aj.REQUEST).write_text(str(spec.get("prompt") or "") + "\n", encoding="utf-8")
        aj.save(job / "machine.example.json", aj.example(job))
        aj.write_brief(job)
        aj.seal(job)
        return {"written": done, "job": str(job)}
    return kp.keep(ns.job, ns.summary, ns.title, bring_in=not ns.only_write)


def main(argv: list[str] | None = None) -> int:
    ns = parser().parse_args(argv)
    from .outside_tools_setup import load_tools_env

    load_tools_env()
    try:
        out = do(ns)
    except aj.JobError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False) if ns.json else f"hs-job: {exc}", file=sys.stdout if ns.json else sys.stderr)
        return 2
    if ns.json and not isinstance(out, str):
        print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
    elif isinstance(out, list):
        print("\n".join(f"{r['name']}: {r['does']}" if "does" in r else "\n".join(_plain(r)) + "\n" for r in out) or "nothing")
    else:
        print(out if isinstance(out, str) else "\n".join((say_reading if "findings" in out else SAY.get(ns.do, _plain))(out)))
    if ns.do == "check":
        return 1 if out["wrong"] else 0
    return 0 if not isinstance(out, dict) or out.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
