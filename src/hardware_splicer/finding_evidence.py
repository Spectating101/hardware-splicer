"""Settle a schematic finding on evidence HS has checked itself, so the agent and HS can call it done.

A finding from the model read rests on three things: what the schematic connects, what is on the built board, and
how the part behaves. The first is checked against the netlist when the finding is made, the second by
``kicad_board_check``. This module gathers the third. A research agent (web search and fetch, nothing else) finds
the manufacturer's document for each part the claim depends on, and, when the project's repository is known, the
project's own files (BOM, firmware, documentation) that bear on it, and quotes the line that decides it. HS then
fetches every source itself and keeps a quote only if the words are on that page. The agent's opinion counts for
nothing on its own.

Final verdicts, decided by rule:

* ``not on the board``: the board check found a part the finding needs not fitted or absent (no agent is asked).
* ``schematic only``: the board check found the PCB differs from what the finding cites (no agent is asked), or the
  agent says the built board corrects it and a project source it quotes is verified.
* ``confirmed defect``: the board agrees, the agent says it is a defect, and at least one manufacturer quote is verified.
* ``reduced margin``: the agent says the board misses only a recommendation (a recommended operating condition, a
  typical application value), with no absolute maximum rating exceeded and the function intact, a manufacturer quote is
  verified, and the entailment check proves the rule missed is a recommendation. Unproven, it stays a confirmed defect.
  A part's own supply outside its recommended operating range is never a margin: the datasheet guarantees none of the
  part's behaviour there, so the entailment check must also show the supply is inside it.
* ``decide on the bench``: the agent says the wiring claim is right but whether it harms depends on something the files
  cannot settle (power-up timing, a part's real value or tolerance, the load, the device on the other end), and a
  source it rests on is verified.
* ``harmless by design``: the agent says so and a project or manufacturer quote it rests on is verified.
* ``not a defect``: the agent says the claim about the part is wrong and a manufacturer quote showing it is verified.
* ``unconfirmed``: anything else. A source that cannot be fetched, or a quote not found on it, never counts.
* ``probably fine, unproven``: the agent cleared the finding (harmless by design, not a defect, or schematic only) on
  verified quotes, but the entailment check below could not tie every link of that clearance to them.

Clearing is the dangerous direction: a finding wrongly called fine ends the look, and a real defect reaches the built
board. So HS clears a finding only on proof. The board check's own verdicts (a part not fitted, a PCB that differs)
are read from the files and clear it; an agent's clearance clears it only when the entailment check proves it, and
otherwise becomes "probably fine, unproven", which stays open for a person like any defect. On the second blind set
(30 shipped boards) every one of the agent's clearances failed that check, including the one that hid a real defect,
so expect nearly every finding to stay open: "look at it" costs a person a few minutes, a defect wrongly cleared costs
a board. ``holds_open`` says which settled findings keep a project open.

A verified quote proves the words are on the page, not that they prove the claim (a body-diode rating does not show
which way an off-board supply drives a net). So a "confirmed defect" or "harmless by design" verdict also carries an
entailment check: a second, separate model call that sees only the claim, the netlist lines and the verified quotes,
lists every link the conclusion rests on, and names the ones no quote or netlist line establishes ("open_links").
The open links are reported, not used to overturn the verdict: held to that standard on 32 shipped boards, the check
left every finding unproven, including defects two independent judges confirmed (a datasheet never states that a rail
named +3V3 is at 3.3 V). Read a confirmed defect with open links as "the evidence found supports it; these links rest
on the reader".

Margin, not compliance. Parts are not always new and in their recommended conditions: a salvaged capacitor has lost
some of its value, a substitute regulator has a different limit. A checker that flags every departure from a datasheet
recommendation flags almost everything on such a board, so the agent sorts what it finds by which rule is missed:
an absolute limit or a requirement for the function (a defect, which stops the board), or a recommendation (reduced
margin: it can work, with what it costs said), or a question only a measurement answers. What kind of rule a datasheet
figure is shows in the heading of the table it sits in, so a quote can name its heading and HS checks that heading
stands above the quote on the page (``section_found``); the entailment check may then rely on it. Every verdict that keeps a
finding open carries the bench check the agent proposes (what to set up, what to measure, what passes). It is a
proposal; nothing was run. A person who runs it records the result with ``record_bench_result``: a pass clears reduced
margin and bench questions (the measurement is the proof), never a confirmed defect, since a part past its absolute
limit can pass on the bench and fail later; a fail stops the board.
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
from typing import Any, Callable, Iterable

from . import source_terms

SCHEMA = "hardware_splicer.finding_evidence.v1"
AGENT_VERDICTS = ("real defect", "reduced margin", "depends on conditions", "schematic only", "harmless by design",
                  "not a defect", "cannot verify")
FINAL_VERDICTS = ("confirmed defect", "reduced margin", "decide on the bench", "schematic only", "not on the board",
                  "harmless by design", "not a defect", "unconfirmed", "probably fine, unproven", "passed on the bench",
                  "failed on the bench")
# The verdicts that close a finding. Anything else keeps it open for a person.
CLEARING = ("not on the board", "schematic only", "harmless by design", "not a defect", "passed on the bench")
# The verdicts that stop a board, rather than ask a person to look.
STOPPING = ("confirmed defect", "failed on the bench")
# The open verdicts a bench pass may clear: a confirmed defect is not one (a part past its absolute limit can pass on
# the bench and fail later).
BENCH_CLEARABLE = ("reduced margin", "decide on the bench", "unconfirmed", "probably fine, unproven")
MAX_SOURCES = 6
MAX_REDIRECTS = 20
MAX_FETCH_BYTES = 15_000_000
BOUNDARY = ("Every quote counted here was found by HS on the page it cites. A verified quote proves the words are there, "
            "not that they were read correctly; nothing was built or measured.")

SYSTEM = ("You check electronics design findings against manufacturers' datasheets and the project's own files. You quote "
          "exactly, cite the page you quote from, and say when you cannot find something.")

PROMPT = """A schematic reviewer raised the finding below on a real board. Decide whether it holds, using sources you can
quote, not memory.

FINDING
{finding}

WHAT THE SCHEMATIC CONNECTS (the parts the finding names, from the netlist)
{netlist}

WHAT THE PCB FILE SHOWS
{board}

{project}

Do this:
1. For each part the claim depends on, find the manufacturer's datasheet or a standard (search for the part number). Copy
   the exact sentence or table row that decides the claim (a pin function, a rating, a requirement), at most 40 words,
   word for word as it appears on the page you fetched. Give that page's URL. A distributor page that reproduces the
   maker's text is acceptable when the maker's own page will not load; say which it is.
   Prefer the maker's PDF (for TI, https://www.ti.com/lit/ds/symlink/<part>.pdf): your quotes are checked by
   fetching the URL you give, and pages built by script in the browser often come back nearly empty.
   Pin names in the netlist come from the schematic symbol, and designers often reuse a library symbol whose names do
   not match the fitted part (a plug symbol for a receptacle, a 5-pin part's symbol for its 6-pin sibling). Identify
   the part actually fitted from its value, footprint, manufacturer part number or the BOM's supplier number, and
   check the claim against that part's own pinout by pin number before you rely on a pin's name.
   When a quote is a row of a ratings table, or sits in a section that says what kind of figure it is (Absolute
   Maximum Ratings, Recommended Operating Conditions, Electrical Characteristics, Typical Application), also give
   "section": that heading copied word for word from the same page. HS checks the heading is on the page above the
   quote with no other ratings table between them. A "reduced margin" verdict rests on such sources: the value the
   board misses under a recommended or typical heading, and, when the datasheet gives one, the limit the board stays
   inside under Absolute Maximum Ratings.
2. {project_step}
3. Decide one verdict. The board's parts may be salvaged, second-hand or substitutes, so sort a problem by which rule
   it misses rather than flagging every departure from the datasheet:
   - "real defect": the claim is right about the part, and as built the circuit cannot do its job, an absolute maximum
     rating is exceeded, the datasheet requires what is missing (must, required, shall) for the function, or the part's
     own supply voltage is outside its recommended operating range (the datasheet guarantees nothing about the part
     there, even below the absolute maximum).
   - "reduced margin": the claim is right, but what the board misses is a recommendation (a recommended operating
     condition, a typical application value, "should", "recommended"); no absolute maximum rating is exceeded and the
     circuit still does its job, with less margin; the part's own supply stays inside its recommended operating
     range. Quote the recommendation, and the absolute limit if there is one.
   - "depends on conditions": the claim is right about the wiring, but whether it does harm depends on something these
     files cannot settle: power-up or reset timing, a part's real value or tolerance (a used part may have drifted),
     the load, the device on the other end, or firmware.
   - "schematic only": the claim is right about the schematic, but the project's own files show the built board or the
     fitted part is different.
   - "harmless by design": the condition exists but the project's files show it does not matter (the feature is unused,
     the part is not fitted, the firmware never relies on it).
   - "not a defect": the claim about the part is wrong (the datasheet says otherwise).
   - "cannot verify": you could not find a source that settles it.

Label each source by whose it is. "project" means anything from the board's own makers: its repository, BOM, firmware,
documentation, wiki, product page or shop listing, even when the same company also makes chips. "manufacturer" means
the maker of the part in question (its datasheet or application note). "standard" is a published standard;
"distributor" is a third party reproducing a maker's document.

4. Unless the verdict is "not a defect" or "schematic only", propose the bench check that would settle it on a built
   or part-built board: what to set up, what to measure with ordinary tools (multimeter, scope, bench supply, a load),
   and the reading that passes. For "real defect" and "reduced margin" also give the margin: the board's value, the
   recommended value, the absolute limit if the datasheet gives one, and what the shortfall costs (heat, lifetime,
   noise, start-up, accuracy).

Return one JSON object:
{{"verdict": "<one of the seven>", "reason": "<two sentences at most>",
 "sources": [{{"kind": "manufacturer" | "standard" | "distributor" | "project", "url": "<page you fetched>",
              "quote": "<exact words from that page>", "section": "<heading the quote sits under, or null>",
              "supports": "<what the quote shows, one sentence>"}}],
 "margin": {{"board_value": "...", "recommended": "...", "absolute_limit": "<or null>", "cost": "<one sentence>"}} or null,
 "bench_check": {{"setup": "...", "measure": "...", "pass_if": "..."}} or null}}
Give at most {max_sources} sources, the ones the verdict rests on.
"""

PROJECT_STEP = ("Look in the project's repository ({repo} at {ref}) for files that bear on this: the BOM or production "
                "files (which part is fitted, what is not populated), firmware or device tree (whether the feature is "
                "used), the README. Fetch them from raw.githubusercontent.com or the GitHub web page and quote the line.")
NO_PROJECT_STEP = "The project's repository is not known; rely on the manufacturer's documents only."


# ------------------------------------------------------------------------------------------------------ sources


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = re.sub(r"[‐-―−]", "-", text)
    text = re.sub(r"[‘’‚‛]", "'", text)
    text = re.sub(r"[“”„‟]", '"', text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _normalise(text))


def quote_found(quote: str, page_text: str) -> bool:
    """The quote's words are on the page: exactly after whitespace and dash normalisation, or, for text pulled out of a
    PDF table where spacing and punctuation are lost, as the same run of letters and digits. Very short quotes do not
    count: four words can be found almost anywhere."""
    quote = str(quote or "")
    if len(re.findall(r"[A-Za-z0-9]+", quote)) < 4:
        return False
    if _normalise(quote) in _normalise(page_text):
        return True
    needle = _alnum(quote)
    return len(needle) >= 20 and needle in _alnum(page_text)


# Headings that say what kind of figure a datasheet row is. A quote counts as under a heading only when no other of
# these lies between the heading and the quote on the page.
RATING_HEADINGS = ("absolutemaximumratings", "recommendedoperatingconditions", "electricalcharacteristics",
                   "typicalapplication", "thermalinformation", "esdratings", "switchingcharacteristics")


def section_kind(section: str) -> str:
    """"limit" for an absolute-maximum heading, "recommendation" for a recommended or typical one, else "other"."""
    key = _alnum(section)
    if "absolutemaximum" in key:
        return "limit"
    if "recommended" in key or "typical" in key:
        return "recommendation"
    return "other"


def section_found(section: str, quote: str, page_text: str) -> bool:
    """The heading is on the page before the quote, with no other ratings heading between them (letters and digits
    only, so a PDF table's lost spacing does not matter). A heading also listed in a table of contents counts from its
    last appearance before the quote."""
    if not quote_found(quote, page_text) or not 8 <= len(_alnum(section)) <= 80:
        return False
    # The quote's place is looked for as quote_found finds it: in the normalised text, then letters and digits only.
    for norm in (_normalise, _alnum):
        page, needle, head = norm(page_text), norm(quote), norm(section)
        at = page.find(needle) if needle else -1
        if at < 0:
            continue
        start = page.rfind(head, 0, at)
        if start < 0:
            return False
        between = _alnum(page[start + len(head):at])
        return not any(h in between for h in RATING_HEADINGS if h not in _alnum(section))
    return False


def fetch_text(url: str, *, timeout_s: float = 60.0) -> tuple[str | None, str]:
    """Fetch a page or PDF and return (text, note). Text is None when it could not be read. Every redirect is held to the same rule as the first address."""
    import httpx

    from .design_researcher import _public

    if not re.match(r"^https?://", str(url or "")):
        return None, "not an http(s) URL"
    response = None
    for attempt in range(2):  # some vendor sites drop the first connection
        try:
            with httpx.Client(follow_redirects=False, timeout=timeout_s,
                              headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) hardware-splicer-evidence-check"}) as client:
                step = client.build_request("GET", url)
                for _ in range(MAX_REDIRECTS + 1):
                    if why := source_terms.barred(str(step.url)):
                        return None, why
                    if not _public(str(step.url)):
                        return None, "not an address on the open web"
                    response = client.send(step)
                    if response.next_request is None:
                        break
                    step = response.next_request
                else:
                    raise httpx.TooManyRedirects("led on without end", request=step)
            break
        except httpx.HTTPError as exc:
            if attempt:
                return None, f"could not fetch ({type(exc).__name__})"
    if response.status_code >= 400:
        return None, f"HTTP {response.status_code}"
    body = response.content[:MAX_FETCH_BYTES]
    kind = response.headers.get("content-type", "").lower()
    if body[:5] == b"%PDF-" or "pdf" in kind:
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(body))
            return "\n".join((page.extract_text() or "") for page in reader.pages), "PDF"
        except Exception as exc:  # noqa: BLE001 - a broken PDF is a source that cannot be read, nothing more
            return None, f"PDF could not be read ({type(exc).__name__})"
    text = response.text
    if "html" in kind or text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(text, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text(" "), "HTML"
    return text, "text"


def verify_sources(sources: Iterable[dict[str, Any]],
                   fetch: Callable[[str], tuple[str | None, str]] = fetch_text) -> list[dict[str, Any]]:
    """Each source with "verified" (the quote is on the page HS fetched) and "check" (what HS found)."""
    out = []
    cache: dict[str, tuple[str | None, str]] = {}
    for source in list(sources)[:MAX_SOURCES]:
        if not isinstance(source, dict):
            continue
        url = str(source.get("url") or "")
        if url not in cache:
            cache[url] = fetch(url)
        text, note = cache[url]
        if text is None:
            verified, check = False, f"not verified: {note}"
        elif quote_found(str(source.get("quote") or ""), text):
            verified, check = True, f"quote found on the page ({note})"
        else:
            verified, check = False, f"not verified: the quote is not on the page ({note})"
        row = {"kind": str(source.get("kind") or ""), "url": url, "quote": str(source.get("quote") or ""),
               "supports": str(source.get("supports") or ""), "verified": verified, "check": check}
        section = str(source.get("section") or "").strip()
        if section and section.lower() not in ("null", "none"):
            row["section"] = section[:120]
            row["section_verified"] = bool(verified and text is not None and section_found(section, row["quote"], text))
            row["section_kind"] = section_kind(section)
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------------------ verdicts


def _netlist_lines(finding: dict[str, Any], model: dict[str, Any] | None) -> str:
    if not model:
        return "(not given)"
    from .kicad_model_review import digest

    refs = {str(r) for r in finding.get("components") or []} | {str(c.get("ref")) for c in finding.get("connections") or []
                                                                 if isinstance(c, dict) and c.get("ref")}
    lines = digest(model, only=refs).splitlines()
    keep, take, in_nets = [], False, False
    touched = {n for n, nodes in model["nets"].items() if any(node["ref"] in refs for node in nodes)}
    for line in lines:
        if line == "NETS":
            in_nets = True
            keep.append("NETS (every net a named part is on)")
            continue
        if in_nets:
            if line.split(":", 1)[0] in touched:
                keep.append(line)
            continue
        if line and not line.startswith(" "):
            take = line.split(" ", 1)[0] in refs
        if take:
            keep.append(line)
    return "\n".join(keep) or "(the named parts are not in the netlist)"


def _finding_text(finding: dict[str, Any]) -> str:
    keep = {k: finding.get(k) for k in ("title", "message", "why", "components", "connections") if finding.get(k)}
    return json.dumps(keep, indent=1, ensure_ascii=False)


def decide(board_status: str | None, agent_verdict: str | None, sources: list[dict[str, Any]]) -> str:
    """The final verdict from the board check, the agent's verdict and which of its sources HS verified."""
    if board_status == "not on the board":
        return "not on the board"
    if board_status == "board differs":
        return "schematic only"
    maker = any(s["verified"] and s["kind"] in ("manufacturer", "standard", "distributor") for s in sources)
    project = any(s["verified"] and s["kind"] == "project" for s in sources)
    if agent_verdict == "real defect" and maker:
        return "confirmed defect"
    if agent_verdict == "reduced margin" and maker:
        return "reduced margin"
    if agent_verdict == "depends on conditions" and (maker or project):
        return "decide on the bench"
    if agent_verdict == "not a defect" and maker:
        return "not a defect"
    if agent_verdict == "harmless by design" and (project or maker):
        return "harmless by design"
    if agent_verdict == "schematic only" and project:
        return "schematic only"
    return "unconfirmed"


ENTAIL = """Below are a claim about a circuit, the schematic netlist lines for the parts it names, and quotes that have
been checked to appear on the cited pages. Decide whether this evidence, and nothing else, proves the conclusion
"{conclusion}".

Break the argument into the separate facts it needs (what each pin is wired to, what the part does, which way current
or a signal goes, whether the part is fitted, whether a feature is used or covered at the time that matters). For each
fact say which quote number or netlist line establishes it, "given" if it is one of the standing facts below, or
"none". Do not use your own knowledge of parts to fill any other gap.

Standing facts (cite them as "given"):
- The netlist is the whole schematic: a net's members are all listed under NETS, and a pin not listed there is open.
- A part marked NOT FITTED (DNP) is not on the board; every other part is fitted with the value shown.
- A symbol's pin numbers are the part's or connector's own pin numbers as its maker numbers them.
- Arithmetic and plain electrical consequences of quoted figures (a voltage below a quoted minimum input-high level
  does not reliably read high; a quoted formula applied to the board's values).
- A quote marked "under the heading ..., checked" sits in that section of the document: a figure under Recommended
  Operating Conditions or a typical application is a recommendation; one under Absolute Maximum Ratings is a limit.

Unproven unless a quote states it: anything off this board (what a cable, module or supply on the other end does),
firmware or software behaviour, and behaviour at a time the quotes do not cover (reset, power-up, programming).

CLAIM
{claim}

NETLIST
{netlist}

BOARD FILE CHECK
{board}

VERIFIED QUOTES
{quotes}

Return one JSON object: {{"facts": [{{"fact": "<one sentence>", "established_by": "<quote n, netlist line, or none>"}}],
"proven": true or false, "missing": ["<each unproven fact>"]}}
"""

CONCLUSIONS = {"real defect": "as built, this is a defect (the circuit misbehaves or a part is overstressed)",
               "reduced margin": "the board misses a recommendation, not a requirement and not an absolute maximum rating: "
                                 "the rule it misses is stated as recommended or typical, no quoted absolute limit is "
                                 "exceeded, and the part's own supply voltage is inside its recommended operating range",
               "harmless by design": "the condition exists but does no harm on this board, at every time it could matter",
               "not a defect": "the claim is wrong: as built, the circuit does what it should and no part is overstressed",
               "schematic only": "what is built does not have this problem: the built board or the fitted part differs from "
                                 "the schematic"}


def check_entailment(finding: dict[str, Any], agent_verdict: str, sources: list[dict[str, Any]], *,
                     model: dict[str, Any] | None = None, board_check: dict[str, Any] | None = None,
                     ask: Callable[[str], dict[str, Any]] | None = None, model_name: str = "sonnet",
                     timeout_s: int = 300) -> dict[str, Any]:
    """Whether the verified quotes and the netlist prove the agent's verdict: {"proven", "missing", "facts"}."""
    quotes = [s for s in sources if s.get("verified")]
    if agent_verdict not in CONCLUSIONS or not quotes:
        return {"proven": False, "missing": ["no verified quote to rest on"], "facts": []}
    listed = "\n".join(f"{i}. ({q['kind']}) {q['url']}: \"{q['quote']}\""
                       + (f" [under the heading \"{q['section']}\", checked]" if q.get("section_verified") else "")
                       for i, q in enumerate(quotes, 1))
    board = "none" if not board_check else f"{board_check.get('status')}: " + "; ".join(board_check.get("details") or [])
    prompt = ENTAIL.format(conclusion=CONCLUSIONS[agent_verdict], claim=_finding_text(finding),
                           netlist=_netlist_lines(finding, model), board=board, quotes=listed)
    if ask is None:
        from .integrations.llm_text_client import call_llm_chat

        def ask(p: str) -> dict[str, Any]:
            return call_llm_chat(p, model=model_name, stage="finding_entailment", json_mode=True, timeout_s=timeout_s,
                                 system=SYSTEM)
    reply = ask(prompt)
    data = _loads(str(reply.get("content") or "")) if reply.get("ok") else None
    if data is None:
        return {"proven": False, "missing": [f"the entailment check gave no answer ({reply.get('error') or 'unreadable'})"],
                "facts": []}
    facts = [f for f in data.get("facts") or [] if isinstance(f, dict)]
    missing = [str(m) for m in data.get("missing") or []]
    unbacked = [str(f.get("fact")) for f in facts if str(f.get("established_by") or "none").strip().lower() in ("none", "")]
    proven = data.get("proven") is True and not unbacked and not missing
    return {"proven": proven, "missing": missing or unbacked, "facts": facts}


def holds_open(settled: dict[str, Any] | None) -> bool:
    """Whether a settled finding keeps the project open: everything but a verdict that clears it."""
    return bool(settled) and settled.get("verdict") not in CLEARING


def settle_review(review: dict[str, Any], model: dict[str, Any] | None, *, repo: str | None = None,
                  ref: str | None = None, **kwargs: Any) -> dict[str, Any]:
    """Settle every upheld or disputed finding of a model read in place, with the netlist the read was made from."""
    for f in review.get("findings") or []:
        if f.get("standing") in ("upheld", "disputed"):
            f["settled"] = settle(f, model=model, board_check=f.get("board_check"), repo=repo, ref=ref, **kwargs)
    return review


def _loads(text: str) -> dict[str, Any] | None:
    try:
        data = json.loads(text)
    except ValueError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except ValueError:
            return None
    return data if isinstance(data, dict) else None


def settle(finding: dict[str, Any], *, model: dict[str, Any] | None = None, board_check: dict[str, Any] | None = None,
           repo: str | None = None, ref: str | None = None, ask: Callable[[str], dict[str, Any]] | None = None,
           fetch: Callable[[str], tuple[str | None, str]] = fetch_text, model_name: str = "sonnet",
           timeout_s: int = 900, entail: Callable[[str], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Settle one finding. ``ask`` takes the prompt and returns ``{ok, content}``; the default is the research agent."""
    board_check = board_check or finding.get("board_check")
    status = (board_check or {}).get("status")
    base = {"schema_version": SCHEMA, "title": finding.get("title"), "board_check": board_check, "claim_boundary": BOUNDARY}
    if status in ("not on the board", "board differs"):
        return {**base, "verdict": decide(status, None, []), "agent": None, "sources": [],
                "why": "decided by the board check; no sources were needed"}
    if board_check is None:
        board_text = "No PCB file was checked."
    else:
        board_text = f"{status}: " + "; ".join(board_check.get("details") or [])
    project = f"PROJECT\n{repo} at {ref}" if repo else ""
    prompt = PROMPT.format(finding=_finding_text(finding), netlist=_netlist_lines(finding, model), board=board_text,
                           project=project, max_sources=MAX_SOURCES,
                           project_step=PROJECT_STEP.format(repo=repo, ref=ref or "its default branch") if repo
                           else NO_PROJECT_STEP)
    if ask is None:
        from .integrations.claude_cli_text_client import call_claude_cli_research

        def ask(p: str) -> dict[str, Any]:
            return call_claude_cli_research(p, model=model_name, timeout_s=timeout_s, system=SYSTEM)
    reply = ask(prompt)
    data = _loads(str(reply.get("content") or "")) if reply.get("ok") else None
    if data is None:
        return {**base, "verdict": "unconfirmed", "agent": None, "sources": [],
                "why": f"the research agent gave no usable answer ({reply.get('error') or 'unreadable reply'})"}
    agent = str(data.get("verdict") or "").strip().lower()
    if agent not in AGENT_VERDICTS:
        agent = "cannot verify"
    sources = verify_sources(data.get("sources") or [], fetch)
    verdict = decide(status, agent, sources)
    verified = sum(s["verified"] for s in sources)
    why = f"{verified} of {len(sources)} quoted sources verified by HS" if sources else "no sources given"
    entailment = None
    if verdict not in ("unconfirmed", "decide on the bench"):
        entailment = check_entailment(finding, agent, sources, model=model, board_check=board_check, ask=entail,
                                      model_name=model_name)
        if not entailment["proven"]:
            why += "; open links the quotes and netlist do not establish: " + "; ".join(entailment["missing"][:4])
            if verdict in CLEARING:
                why = f"the agent says {verdict}, but HS clears a finding only on proof; " + why
                verdict = "probably fine, unproven"
            elif verdict == "reduced margin":
                # Softening a defect to a margin is the risky direction too: it needs the rule shown to be a recommendation.
                why = ("the agent calls this reduced margin, but HS could not prove the rule missed is only a "
                       "recommendation, so it stays a defect; " + why)
                verdict = "confirmed defect"
    out = {**base, "verdict": verdict, "agent": {"verdict": agent, "reason": str(data.get("reason") or "")[:600]},
           "sources": sources, "entailment": entailment, "why": why}
    margin = _fields(data.get("margin"), ("board_value", "recommended", "absolute_limit", "cost"))
    if margin and agent in ("real defect", "reduced margin"):
        out["margin"] = margin
    check = _fields(data.get("bench_check"), ("setup", "measure", "pass_if"))
    if check and verdict not in CLEARING and check.get("measure") and check.get("pass_if"):
        out["bench_check"] = {**check, "status": "proposed by the agent; not run"}
    return out


def _fields(value: Any, keys: tuple[str, ...]) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    out = {k: str(value[k])[:400] for k in keys if value.get(k) not in (None, "", "null")}
    return out or None


def stops(settled: dict[str, Any] | None) -> bool:
    """Whether a settled finding stops the board (a defect), rather than asking a person to look."""
    return bool(settled) and settled.get("verdict") in STOPPING


def record_bench_result(settled: dict[str, Any], *, passed: bool, measured: str, by: str) -> dict[str, Any]:
    """A settled finding with the result of its bench check, run by a person: the measurement is the proof.

    A pass clears reduced margin, a bench question and an unproven finding; it never clears a confirmed defect (a part
    past its absolute limit can pass on the bench and fail later). A fail stops the board whatever the verdict was."""
    measured, by = str(measured or "").strip(), str(by or "").strip()
    if not measured or not by:
        raise ValueError("a bench result needs what was measured and who measured it")
    before = settled.get("verdict")
    if passed and before not in BENCH_CLEARABLE:
        raise ValueError(f"a bench pass does not clear a finding settled as {before!r}")
    verdict = "passed on the bench" if passed else "failed on the bench"
    bench = {"passed": bool(passed), "measured": measured[:600], "by": by[:120], "check": settled.get("bench_check")}
    return {**settled, "verdict": verdict, "before_bench": before, "bench": bench,
            "why": f"{verdict} ({measured[:200]}, by {by[:60]}); before the bench: {before}"}
