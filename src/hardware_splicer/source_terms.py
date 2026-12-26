"""One setting for paid work: HS then leaves the web sources alone whose own terms bar it.

    HARDWARE_SPLICER_PAID_WORK=1        set it before HS is used to earn money, for a customer or on a page of a business
    PYTHONPATH=src python -m hardware_splicer.source_terms        which sources these are, and where their terms stand

HS's own readers of web pages ask here first, and so do the line and the reading room of an agent at work. A source left alone is said to be left alone,
never that it had nothing. This is a reading of the pages named below on the day given. It is no legal advice, it does not cover a source
that is not listed, and Ruten's and PChome's rules do not speak of money: they hold for a hobby too.
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

SETTING = "HARDWARE_SPLICER_PAID_WORK"
READ_ON = "2026-12-26"
SOURCES: tuple[dict[str, object], ...] = (
    {"name": "iFixit", "hosts": ("ifixit.com",), "says": "free use is for non-commercial purposes only; paid work needs one of its paid plans",
     "terms": "https://www.ifixit.com/Info/Terms_of_Use"},
    {"name": "Ruten", "hosts": ("ruten.com.tw", "rimg.com.tw"), "says": "its member contract allows no use or copying of what stands there without its written consent",
     "terms": "https://www.ruten.com.tw/help/member/4401/"},
    {"name": "PChome's product interface", "hosts": ("ecapi.pchome.com.tw",), "says": "its robots.txt closes it to every program",
     "terms": "https://ecapi.pchome.com.tw/robots.txt"},
)


def paid_work() -> bool:
    return os.environ.get(SETTING, "").strip().lower() in ("1", "on", "yes", "true")


def barred(where: str) -> str | None:
    """Why HS leaves this address (or host name) alone now, in words for a person; None where it may ask."""
    if not paid_work():
        return None
    host = ((urlsplit(where).hostname if "://" in where else where) or "").lower().strip("[].")
    for s in SOURCES:
        if any(host == h or host.endswith("." + h) for h in s["hosts"]):  # type: ignore[attr-defined]
            return f"HS is set to paid work and leaves {s['name']} alone: {s['says']} ({s['terms']})"
    return None


def main() -> int:
    print(f"{SETTING} is {'on: these are left alone' if paid_work() else 'off: these are asked'}. Terms read on {READ_ON}.")
    for s in SOURCES:
        print(f"- {s['name']} ({', '.join(s['hosts'])}): {s['says']}. {s['terms']}")  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
