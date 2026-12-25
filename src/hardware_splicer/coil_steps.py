"""Where a stepper's shaft stands, counted from the switching of its four coils and from nothing else.

The coils of a four-wire (unipolar) stepper pull its rotor to one of eight places: one coil alone, or two neighbours at once. Each change to a neighbouring place is
half a step forward or back. A jump over more than three places, or a pattern that pulls nowhere (two opposite coils), is a place that nobody can tell: it is counted
as lost and never guessed. With all coils off the rotor is taken to stay where it is.

A place that is held for less than ``FOLLOWS_S`` is not reached: iron and gears do not move in microseconds. Firmware that makes its last step and at once switches the
coils off leaves the shaft short of it, and makes it up with a longer step when it sets off again. ``made_up`` holds the moments of those longer steps: they are how
such a flaw shows, and no look at the pins every hundredth of a second sees it.

What is counted is what the program asks of the motor. That the shaft follows, and how many half steps make one turn of what hangs on it, is the motor's and the
gear's: that needs a figure with its basis.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

FOLLOWS_S = 0.001  # shorter than this no small stepper moves: the quickest are driven at some hundred steps a second
_PLACES = {(1, 0, 0, 0): 0, (1, 1, 0, 0): 1, (0, 1, 0, 0): 2, (0, 1, 1, 0): 3, (0, 0, 1, 0): 4, (0, 0, 1, 1): 5, (0, 0, 0, 1): 6, (1, 0, 0, 1): 7}


def held(coils: list[list[list[float]]]) -> list[tuple[float, tuple[int, ...]]]:
    """What the four coils were, each time they stayed so for long enough. ``coils``: for each its [time, level], a level holding until the next."""
    if len(coils) != 4:
        return []
    now, out = [0, 0, 0, 0], []
    events = sorted((float(t), n, int(v)) for n, states in enumerate(coils) for t, v in states)
    for i, (t, n, v) in enumerate(events):
        now[n] = v
        if i + 1 == len(events) or events[i + 1][0] - t >= FOLLOWS_S:
            out.append((t, tuple(now)))
    return out


def half_steps(coils: list[list[list[float]]]) -> dict[str, Any] | None:
    """{track: [[t, half steps since the first pull]], lost, made_up}. None where the coils never pulled."""
    at, count, lost, rested = None, 0, 0, False
    track: list[list[float]] = []
    starts: list[tuple[float, int]] = []
    sizes: Counter[int] = Counter()
    for t, pattern in held(coils):
        if not any(pattern):
            rested = at is not None
            continue
        place = _PLACES.get(pattern)
        if place is None:
            lost += 1
            continue
        if at is None:
            track.append([t, 0])
        else:
            by = (place - at + 4) % 8 - 4
            if by == -4:
                lost += 1
            elif by:
                count += by
                track.append([t, count])
                if rested:
                    starts.append((t, abs(by)))
                else:
                    sizes[abs(by)] += 1
        at, rested = place, False
    usual = sizes.most_common(1)[0][0] if sizes else 1
    return {"track": track, "lost": lost, "made_up": [t for t, by in starts if by > usual]} if track else None
