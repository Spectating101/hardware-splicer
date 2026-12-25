"""Every route an app answers to, with its whole path.

Older FastAPI copied the routes of an included router into ``app.routes``; newer FastAPI keeps the router there as one node without a path. Whoever looks
through ``app.routes`` then sees a handful of routes and takes the rest for missing, so nothing here should walk that list by itself.
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any


def every(app: Any) -> Iterator[Any]:
    """Things with ``path``, ``methods``, ``name`` and ``endpoint``, in the order they are tried; mounts among them."""
    try:
        from fastapi.routing import iter_route_contexts
    except ImportError:
        yield from app.routes
        return
    yield from iter_route_contexts(app.routes)
