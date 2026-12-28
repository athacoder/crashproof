"""The job every agent gets: book a trip, pay two equal instalments, send one email.

The two payments are the same on purpose. Dropping calls that look alike would be a mistake here.
"""

from __future__ import annotations

import json
import os
import uuid
from collections import Counter

from .kill import point
from .world import call

PROMPT = "Book the trip to Goa, pay both instalments of 500, then email the traveller."
TURNS: list[list[tuple[str, dict]]] = [
    [("book", {"what": "flight"}), ("book", {"what": "hotel"})],  # both at once
    [("pay", {"to": "agency", "amount": 500})],
    [("pay", {"to": "agency", "amount": 500})],
    [("email", {"to": "traveller"})],
]
EXPECTED = Counter(json.dumps([n, a], sort_keys=True) for turn in TURNS for n, a in turn)
DONE = "The trip is booked and paid."


def model(turn: int, unanswered: int = 0) -> list[tuple[str, str, dict]]:
    """What the model says after `turn` turns: calls as (id, tool, arguments), or none at the end.

    It reads the history perfectly and never makes a mistake, so every failure is the framework's.
    Ids are new each time it is asked, as they are with real models.
    """
    if unanswered:
        raise RuntimeError(f"400 from the model: {unanswered} tool calls have no result")
    _post("model", {})
    if turn >= len(TURNS):
        return []
    return [(f"call_{uuid.uuid4().hex[:12]}", name, args) for name, args in TURNS[turn]]


def act(tool: str, args: dict, call_id: str = "", ref: str = "") -> str:
    """Do something to the outside world. `CONTRACT=key` means the service accepts a key."""
    effect = {"tool": tool, "args": args, "ref": ref}
    if os.environ.get("CONTRACT") == "key":
        effect["key"] = call_id
    name = f"{tool} {next(iter(args.values()))}"
    point(f"before {name}")
    if os.environ.get("LATE"):
        # If the process dies while waiting, the service has the request and acts on it later.
        _post("send", effect)
        point(f"waiting for {name}")
        _post("land", {})
    else:
        _post("do", effect)
    point(f"after {name}")
    return "ok"


def _post(verb: str, body: dict) -> dict:
    return call(os.environ["WORLD"], "POST", f"/{os.environ['CASE']}/{verb}", body)


def find(ref: str) -> bool:
    """Ask the service whether it has done something with this reference."""
    return _post("find", {"ref": ref})["found"]
