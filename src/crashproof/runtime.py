"""A small agent loop that saves what the model said before acting on it, and acts through a guard.

With the answer saved first, a restart never asks the model twice for a turn it has already acted
on, so call ids stay the same and the guard only has to look them up.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

from .guard import Guard, Service

Call = tuple[str, str, dict]  # id, tool, arguments


def run(
    path: Path,
    name: str,
    model: Callable[[list], tuple[str, list[Call]]],
    tools: dict[str, Callable[..., str]],
    service: Service,
) -> str:
    """Start the run called `name`, or go on with it. `model(history)` gives (text, calls)."""
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA synchronous = FULL")
    db.execute(
        "CREATE TABLE IF NOT EXISTS turns (run TEXT, n INTEGER, said TEXT, PRIMARY KEY (run, n))"
    )
    guard = Guard(path, name, service)
    history: list[dict] = []
    known: list[str] = []  # every call id saved so far
    for n in range(10_000):
        row = db.execute("SELECT said FROM turns WHERE run = ? AND n = ?", [name, n]).fetchone()
        if row:
            text, calls = json.loads(row[0])
        else:
            text, calls = model(history)
            db.execute("INSERT INTO turns VALUES (?, ?, ?)", [name, n, json.dumps([text, calls])])
        if not calls:
            return text
        known += [i for i, _, _ in calls]
        results = {
            i: guard.once(i, tool, args, lambda key, t=tool, a=args: tools[t](a, key), known)
            for i, tool, args in calls
        }
        history.append({"text": text, "calls": calls, "results": results})
    raise RuntimeError("the model never finished")
